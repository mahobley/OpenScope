"use strict";

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const JUNK_NAMES = new Set([".ds_store", "thumbs.db", "desktop.ini"]);
const JUNK_DIRECTORIES = new Set(["__pycache__"]);
const JUNK_SUFFIXES = [".pyc", ".pyo", ".orig", ".rej", ".swp", "~"];
const RUNTIME_ROWS = {darwin: "macOS", linux: "Linux", win32: "Windows"};
// Words in a reference file's path that tie it to a platform's build. The same
// rule is in scripts/release_archive.py.
const PLATFORM_WORDS = {mac: ["macos"], win: ["windows", "conda"], linux: ["linux", "conda"]};
const BUILD_PLATFORMS = {darwin: "mac", win32: "win", linux: "linux"};
// A notice shorter than this only points at a licence kept somewhere else.
const POINTER_SIZE = 256;
// The frameworks in the Mac app, and the file that holds each one's notice.
const MAC_FRAMEWORK_NOTICES = {
  "Electron Framework": "licenses/LICENSES.chromium.html",
  Squirrel: "licenses/LICENSES.chromium.html",
  Mantle: "licenses/reference/notices/macos/Mantle-LICENSE.md",
  ReactiveObjC: "licenses/reference/notices/macos/ReactiveObjC-LICENSE.md",
};
// Conda packages whose own licence files leave out notices that their source
// holds: the other projects' code inside Qt, and libuuid's copyright holders.
// Each needs the file recovered from its source.
const EMBEDDED_NOTICES = {
  "qt6-main": {file: /-qt-[\d.]+-third-party-licenses\.txt$/, recover: "scripts/recover_conda_qt_notices.py"},
  "libuuid": {file: /-libuuid-[\d.]+-copyright-lines\.txt$/, recover: "scripts/recover_conda_copyright_lines.py"},
};

function escapePattern(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function isJunk(relative) {
  const parts = relative.split(/[\\/]+/).map(part => part.toLowerCase());
  const name = parts[parts.length - 1];
  return JUNK_NAMES.has(name) || JUNK_SUFFIXES.some(suffix => name.endsWith(suffix)) ||
    parts.some(part => JUNK_DIRECTORIES.has(part));
}

function otherPlatform(relative, platform) {
  const named = [...new Set(Object.values(PLATFORM_WORDS).flat())]
    .filter(word => relative.toLowerCase().includes(word));
  return named.length > 0 && !named.every(word => PLATFORM_WORDS[platform].includes(word));
}

// This machine's checkout and home folder, with either path separator.
function machinePathPatterns(roots) {
  const [checkout, home] = roots || [path.resolve(__dirname, "../.."), os.homedir()];
  return [[checkout, 1], [home, 2]].map(([root, fewest]) => {
    if (!root) return null;
    const flavour = /^[A-Za-z]:[\\/]/.test(root) ? path.win32 : path.posix;
    const anchor = flavour.parse(root).root;
    const parts = root.slice(anchor.length).split(/[\\/]+/).filter(Boolean);
    // A home such as /root is too short to tell apart from ordinary text.
    if (parts.length < fewest) return null;
    return new RegExp(escapePattern(anchor.replace(/[\\/]+$/, "")) + "[\\\\/]+" +
      parts.map(escapePattern).join("[\\\\/]+"), "i");
  }).filter(Boolean);
}

function listFiles(directory) {
  const files = [];
  for (const entry of fs.readdirSync(directory, {withFileTypes: true})) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) files.push(...listFiles(file));
    else if (entry.isFile()) files.push(file);
  }
  return files;
}

// Each platform's copy of third_party keeps only what its own build uses.
function pruneReference(resources, platformName) {
  const platform = BUILD_PLATFORMS[platformName];
  const reference = path.join(resources, "licenses", "reference");
  if (!platform || !fs.existsSync(reference)) return;
  for (const file of listFiles(reference)) {
    const relative = path.relative(reference, file).split(path.sep).join("/");
    if (isJunk(relative) || otherPlatform(relative, platform)) fs.rmSync(file);
  }
  const removeEmpty = directory => {
    for (const entry of fs.readdirSync(directory, {withFileTypes: true})) {
      if (entry.isDirectory()) removeEmpty(path.join(directory, entry.name));
    }
    if (directory !== reference && !fs.readdirSync(directory).length) fs.rmdirSync(directory);
  };
  removeEmpty(reference);
}

// The notice folders are published as they are, inside the app and in the
// notices archive. They must hold notices only and say nothing of the builder.
function verifyPublishable(resources, machineRoots, platformName) {
  const patterns = machinePathPatterns(machineRoots);
  const platform = BUILD_PLATFORMS[platformName];
  for (const folder of ["licenses", path.join("backend", "THIRD_PARTY_LICENSES")]) {
    const directory = path.join(resources, folder);
    if (!fs.existsSync(directory)) continue;
    for (const file of listFiles(directory)) {
      const relative = path.relative(resources, file).split(path.sep).join("/");
      if (isJunk(relative)) {
        throw new Error(`Build by-product among the packaged notices: ${relative}`);
      }
      if (relative.toLowerCase().endsWith(".py")) {
        throw new Error(`Python code among the packaged notices: ${relative}`);
      }
      const reference = relative.match(/(?:^|\/)reference\/(.*)$/);
      if (platform && reference && otherPlatform(reference[1], platform)) {
        throw new Error(`Reference file for another platform among the packaged notices: ${relative}`);
      }
      const content = fs.readFileSync(file).toString("latin1");
      if (patterns.some(pattern => pattern.test(content))) {
        throw new Error(`Packaged notice names a folder on the build machine: ${relative}`);
      }
    }
  }
}

// THIRD_PARTY_NOTICES.md states the bundled FFmpeg and Qt versions per
// platform. Compare its row with what this build actually froze.
function verifyStatedVersions(resources, runtime, native) {
  const label = RUNTIME_ROWS[runtime.platform];
  if (!label) return;
  const text = fs.readFileSync(path.join(resources, "licenses", "THIRD_PARTY_NOTICES.md"), "utf8");
  const row = text.split(/\r?\n/).find(line => new RegExp(`^\\|\\s*${label}\\s*\\|`).test(line));
  if (!row) throw new Error(`THIRD_PARTY_NOTICES.md has no bundled-runtime row for ${label}`);
  const [, ffmpegCell = "", toolkitCell = ""] = row.split("|").slice(1, -1).map(cell => cell.trim());
  const states = (cell, version) => new RegExp(`(^|[^0-9.])${escapePattern(version)}([^0-9.]|$)`).test(cell);
  for (const ffmpeg of runtime.ffmpeg || []) {
    if (ffmpeg.version && !states(ffmpegCell, ffmpeg.version)) {
      throw new Error(`THIRD_PARTY_NOTICES.md states "${ffmpegCell}" for ${label}, but this build bundles FFmpeg ${ffmpeg.version}. Correct the table.`);
    }
  }
  const qtVersions = new Set(native.binaries.map(binary => binary.owner)
    .filter(owner => owner && /^qt\d*-main$/.test(owner.name || "")).map(owner => owner.version));
  for (const version of qtVersions) {
    if (!states(toolkitCell, version)) {
      throw new Error(`THIRD_PARTY_NOTICES.md states "${toolkitCell}" for ${label}, but this build bundles Qt ${version}. Correct the table.`);
    }
  }
}

// A Rust library's THIRDPARTY.yml lists each crate's licence text. Where it
// says "NOT FOUND", the text must be recorded in a file beside it.
function verifyCrateLists(notices) {
  const unquote = value => value.trim().replace(/^['"]|['"]$/g, "");
  for (const file of listFiles(notices).filter(name => name.endsWith("THIRDPARTY.yml"))) {
    const gaps = new Set();
    let name, version;
    for (const line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
      let match;
      if ((match = line.match(/^- package_name: (.*)$/))) name = unquote(match[1]);
      else if ((match = line.match(/^  package_version: (.*)$/))) version = unquote(match[1]);
      else if (/^    text: NOT FOUND\s*$/.test(line)) gaps.add(`=== ${name} ${version} ===`);
    }
    if (!gaps.size) continue;
    const folder = path.dirname(file);
    const recovered = fs.readdirSync(folder).filter(entry => entry.endsWith("crate-licenses.txt"))
      .flatMap(entry => fs.readFileSync(path.join(folder, entry), "utf8").split(/\r?\n/));
    const absent = [...gaps].filter(heading => !recovered.includes(heading));
    if (absent.length) {
      throw new Error(`${path.basename(folder)} lists Rust crates without their licence text: ` +
        `${absent.map(heading => heading.replace(/^=== | ===$/g, "")).join(", ")}. Run scripts/recover_conda_crate_licenses.py.`);
    }
    for (const line of recovered) {
      for (const [mention] of line.matchAll(/\breference\/[\w./-]+\.txt/g)) requireFile(notices, mention);
    }
  }
}

// Qt's LGPL text does not cover the other projects' code inside Qt Base. The
// recovered file must be beside it and must cover every Qt binary shipped.
function verifyEmbeddedNotices(notices, native) {
  for (const binary of native.binaries) {
    const recorded = binary.owner && Object.hasOwn(EMBEDDED_NOTICES, binary.owner.name)
      ? EMBEDDED_NOTICES[binary.owner.name] : null;
    if (!recorded) continue;
    const listed = (binary.license_files || []).find(file => recorded.file.test(file));
    if (!listed) {
      throw new Error(`${binary.path} has no notices recovered from the source of ${binary.owner.name}. ` +
        `Run ${recorded.recover}.`);
    }
    const covered = new Set(fs.readFileSync(requireFile(notices, listed), "utf8").split(/\r?\n/)
      .filter(line => /^(Libraries|Plugins) covered:/.test(line))
      .flatMap(line => line.split(":")[1].trim().split(/\s+/)));
    const name = path.basename(binary.path.replaceAll("\\", "/")).split(".")[0];
    if (!covered.has(name) && !covered.has(name.replace(/^lib/, ""))) {
      throw new Error(`${binary.path} is not covered by ${path.basename(listed)}`);
    }
  }
}

function verifyMacFrameworks(resources) {
  const frameworks = path.join(resources, "..", "Frameworks");
  if (!fs.existsSync(frameworks)) return;
  for (const entry of fs.readdirSync(frameworks)) {
    if (!entry.endsWith(".framework")) continue;
    const name = entry.slice(0, -".framework".length);
    if (!MAC_FRAMEWORK_NOTICES[name]) {
      throw new Error(`The app bundles ${entry} and no licence notice is recorded for it`);
    }
    const notice = requireFile(resources, MAC_FRAMEWORK_NOTICES[name]);
    if (name === "Squirrel" && !fs.readFileSync(notice, "utf8").includes("Squirrel")) {
      throw new Error("Electron's Chromium notices no longer include Squirrel; record its notice");
    }
  }
}

function requireFile(root, relative) {
  const file = path.resolve(root, relative);
  if (!file.startsWith(path.resolve(root) + path.sep)) {
    throw new Error(`Invalid license path: ${relative}`);
  }
  if (!fs.existsSync(file) || !fs.statSync(file).isFile() || fs.statSync(file).size === 0) {
    throw new Error(`Required license/notice file is missing or empty: ${relative}`);
  }
  return file;
}

function verifyLicenseFiles(resources, {strictNative = false, machineRoots} = {}) {
  for (const file of [
    "licenses/OpenScope-LICENSE", "licenses/AUTHORS.md", "licenses/THIRD_PARTY_NOTICES.md",
    "licenses/LICENSING.md", "licenses/Electron-LICENSE", "licenses/LICENSES.chromium.html",
    "licenses/reference/notices/pyserial-3.5-LICENSE.txt",
    ...["GPL-2.0", "GPL-3.0", "LGPL-2.1", "LGPL-3.0", "Apache-2.0", "MPL-2.0"]
      .map(name => `licenses/reference/licenses/${name}.txt`),
  ]) requireFile(resources, file);

  const notices = path.join(resources, "backend", "THIRD_PARTY_LICENSES");
  const inventory = JSON.parse(fs.readFileSync(requireFile(notices, "inventory.json"), "utf8"));
  const runtime = JSON.parse(fs.readFileSync(requireFile(notices, "runtime-build.json"), "utf8"));
  // Compare against source inputs, not metadata copied from an older backend.
  const requirements = fs.readFileSync(path.join(__dirname, "../../backend/requirements.txt"), "utf8");
  for (const line of requirements.split(/\r?\n/)) {
    const pin = line.trim().match(/^([\w.-]+)==([^\s;]+)$/);
    if (!pin) continue;
    const normalize = name => name.toLowerCase().replace(/[-_.]+/g, "-");
    const dependency = inventory.packages.find(item => normalize(item.name) === normalize(pin[1]));
    // Conda's OpenCV 5.0.0 packages use the upstream library version; .93 is
    // the separate PyPI wrapper revision. All other pins remain identical.
    const expected = pin[1] === "opencv-python" && runtime.packaging_profile === "conda" &&
      ["linux", "win32"].includes(runtime.platform) ? "5.0.0" : pin[2];
    if (!dependency || dependency.version !== expected) {
      throw new Error(`Stale or missing backend dependency: expected ${pin[1]}==${pin[2]}, found ${dependency?.version || "missing"}. Rebuild the backend from the current requirements.`);
    }
  }
  for (const dependency of inventory.packages) {
    if (dependency.name.toLowerCase() === "scapy") throw new Error("Scapy must not be included in new builds");
    if (!dependency.license_files.length) throw new Error(`Missing license notice for ${dependency.name}`);
    for (const file of dependency.license_files) requireFile(notices, file);
  }
  const python = (runtime.python || "").match(/^3\.12\.(\d+)(?:\s|$)/);
  if (!python || Number(python[1]) < 15) {
    throw new Error("Packaged backend requires Python 3.12.15 or a later 3.12 security release");
  }
  // Python's own licence does not cover the third-party code compiled into it.
  const pythonNotices = inventory.python_notices || [];
  if (!pythonNotices.some(file => /incorporated-software/.test(file))) {
    throw new Error("The notices for third-party code compiled into Python are missing. Rebuild the backend.");
  }
  for (const file of pythonNotices) requireFile(notices, file);
  if (/FFMPEG:\s+YES/.test(runtime.opencv_build || "") && !runtime.ffmpeg?.length) {
    throw new Error("OpenCV enables FFmpeg but no native license inspection was recorded; review this platform's native runtime before packaging");
  }
  for (const ffmpeg of runtime.ffmpeg || []) {
    const flags = (ffmpeg.configuration || "").split(/\s+/);
    if (ffmpeg.inspection_error || !ffmpeg.license || !ffmpeg.configuration) {
      throw new Error(`FFmpeg license inspection incomplete: ${ffmpeg.file}`);
    }
    if (flags.includes("--enable-nonfree") || flags.includes("--enable-gpl") ||
        !/^LGPL\b/.test(ffmpeg.license)) {
      throw new Error(`FFmpeg configuration is outside the reviewed LGPL packaging policy: ${ffmpeg.file} (${ffmpeg.license}). Replace/rebuild the native dependency; copying license text does not clear this build.`);
    }
  }
  const native = JSON.parse(fs.readFileSync(requireFile(notices, "native-inventory.json"), "utf8"));
  for (const binary of native.binaries) {
    const files = binary.license_files.map(file => requireFile(notices, file));
    if (files.length && binary.owner?.kind !== "python-distribution" &&
        files.every(file => fs.statSync(file).size < POINTER_SIZE)) {
      throw new Error(`The only notice for ${binary.owner?.name || binary.path} points to a licence text that is not included`);
    }
  }
  verifyCrateLists(notices);
  verifyEmbeddedNotices(notices, native);
  verifyMacFrameworks(resources);
  verifyStatedVersions(resources, runtime, native);
  verifyPublishable(resources, machineRoots, runtime.platform);
  const pending = [...new Set([...native.unresolved_notices,
    ...native.binaries.filter(binary => binary.notice_coverage !== "collected").map(binary => binary.path)])];
  if (strictNative && pending.length) {
    throw new Error(`Native notice review required: ${pending.join(", ")}`);
  }
  return pending;
}

function collectChromiumNotice(context) {
  const mac = context.electronPlatformName === "darwin";
  const app = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`);
  const resources = mac ? path.join(app, "Contents", "Resources") : path.join(context.appOutDir, "resources");
  const candidates = [
    path.join(resources, "LICENSES.chromium.html"),
    path.join(context.appOutDir, "LICENSES.chromium.html"),
    path.join(app, "Contents", "Frameworks", "Electron Framework.framework", "Versions", "A", "Resources", "LICENSES.chromium.html"),
  ];
  const source = candidates.find(file => fs.existsSync(file));
  if (!source) throw new Error("Exact Electron runtime Chromium notices are missing");
  fs.mkdirSync(path.join(resources, "licenses"), {recursive:true});
  fs.copyFileSync(source, path.join(resources, "licenses", "LICENSES.chromium.html"));
  return resources;
}

if (require.main === module) {
  try {
    if (!process.argv[2]) throw new Error("Usage: node scripts/verify-licenses.js <resources-directory> [--strict-native]");
    const pending = verifyLicenseFiles(path.resolve(process.argv[2]), {strictNative:process.argv.includes("--strict-native")});
    console.log(`License files verified; ${pending.length} native notice entries need review. Corresponding-source review is separate.`);
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}

module.exports = {verifyLicenseFiles, collectChromiumNotice, pruneReference, isJunk, machinePathPatterns, otherPlatform};
