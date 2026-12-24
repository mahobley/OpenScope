"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const {collectChromiumNotice, verifyLicenseFiles, pruneReference, isJunk, machinePathPatterns, otherPlatform} = require("../scripts/verify-licenses");

function fixture(t, platform = "linux") {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "openscope-license-test-"));
  t.after(() => fs.rmSync(directory, {recursive:true, force:true}));
  const resources = platform === "darwin"
    ? path.join(directory, "OpenScope.app", "Contents", "Resources")
    : path.join(directory, "resources");
  const root = path.resolve(__dirname, "../..");
  fs.mkdirSync(path.join(resources,"licenses"), {recursive:true});
  for (const [source, target] of [
    ["LICENSE", "OpenScope-LICENSE"], ["AUTHORS.md", "AUTHORS.md"], ["THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"],
    ["docs/LICENSING.md", "LICENSING.md"], ["desktop/node_modules/electron/LICENSE", "Electron-LICENSE"],
  ]) fs.copyFileSync(path.join(root,source),path.join(resources,"licenses",target));
  // electron-builder leaves Finder and editor files out of this copy.
  fs.cpSync(path.join(root,"third_party"),path.join(resources,"licenses","reference"),{recursive:true,filter:source => !isJunk(source)});
  pruneReference(resources, platform);
  const notices = path.join(resources,"backend","THIRD_PARTY_LICENSES");
  fs.mkdirSync(notices,{recursive:true});
  fs.copyFileSync(path.join(root,"third_party/notices/pyserial-3.5-LICENSE.txt"),path.join(notices,"pyserial-LICENSE.txt"));
  const packages = fs.readFileSync(path.join(root,"backend/requirements.txt"),"utf8").trim().split(/\r?\n/).map(line => {
    const [name,version] = line.split("==");
    return {name,version,license_files:["pyserial-LICENSE.txt"]};
  });
  const pythonNotice = "python-3.12.15-incorporated-software-licenses.rst";
  fs.copyFileSync(path.join(root,"third_party/notices",pythonNotice),path.join(notices,pythonNotice));
  fs.writeFileSync(path.join(notices,"inventory.json"),JSON.stringify({packages,python_notices:[pythonNotice]}));
  fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({binaries:[],unresolved_notices:[]}));
  fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({python:"3.12.15 (test fixture)",ffmpeg:[]}));
  fs.writeFileSync(path.join(platform === "darwin" ? resources : directory,"LICENSES.chromium.html"),"Exact runtime Chromium notices");
  const context = {appOutDir:directory,electronPlatformName:platform,packager:{appInfo:{productFilename:"OpenScope"}}};
  return {directory,resources,notices,context};
}

for (const platform of ["linux","win32","darwin"]) {
  test(`${platform} packaging retains exact runtime Chromium notices with dependency licenses`, t => {
    const {resources,context} = fixture(t,platform);
    assert.equal(collectChromiumNotice(context),resources);
    assert.equal(fs.readFileSync(path.join(resources,"licenses/LICENSES.chromium.html"),"utf8"),"Exact runtime Chromium notices");
    assert.deepEqual(verifyLicenseFiles(resources,{strictNative:true}),[]);
  });
}

test("missing dependency notice prevents package verification", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.unlinkSync(path.join(notices,"pyserial-LICENSE.txt"));
  assert.throws(() => verifyLicenseFiles(resources),/missing or empty/);
});

test("missing Chromium notices prevent packaging", t => {
  const {context,directory} = fixture(t);
  fs.unlinkSync(path.join(directory,"LICENSES.chromium.html"));
  assert.throws(() => collectChromiumNotice(context),/Chromium notices are missing/);
});

test("strict release check rejects unresolved native notices", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({binaries:[],unresolved_notices:["vendor.dll"]}));
  assert.deepEqual(verifyLicenseFiles(resources),["vendor.dll"]);
  assert.throws(() => verifyLicenseFiles(resources,{strictNative:true}),/vendor.dll/);
});

test("packaging rejects a backend with old dependency pins", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  const file = path.join(notices,"inventory.json");
  const inventory = JSON.parse(fs.readFileSync(file,"utf8"));
  inventory.packages.find(item => item.name.toLowerCase() === "pillow").version = "11.3.0";
  fs.writeFileSync(file,JSON.stringify(inventory));
  assert.throws(() => verifyLicenseFiles(resources),/expected Pillow==12\.3\.0, found 11\.3\.0/);
});

for (const [description, runtime, error] of [
  ["old Python", {python:"3.12.9"}, /Python 3\.12\.15/],
  ["uninspected FFmpeg", {python:"3.12.15",opencv_build:"FFMPEG: YES",ffmpeg:[]}, /no native license inspection/],
  ["GPL FFmpeg", {python:"3.12.15",ffmpeg:[{file:"libavutil",configuration:"--enable-gpl --enable-version3",license:"GPL version 3 or later"}]}, /LGPL packaging policy/],
  ["GPL flags despite an LGPL label", {python:"3.12.15",ffmpeg:[{file:"libavutil",configuration:"--enable-gpl",license:"LGPL version 2.1 or later"}]}, /LGPL packaging policy/],
  ["nonfree FFmpeg", {python:"3.12.15",ffmpeg:[{file:"libavutil",configuration:"--enable-nonfree",license:"LGPL version 2.1 or later"}]}, /LGPL packaging policy/],
]) {
  test(`packaging rejects ${description}`, t => {
    const {resources,notices,context} = fixture(t);
    collectChromiumNotice(context);
    fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify(runtime));
    assert.throws(() => verifyLicenseFiles(resources),error);
  });
}

test("inspected LGPL FFmpeg passes the configuration check", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({
    python:"3.12.15",opencv_build:"FFMPEG: YES",
    ffmpeg:[{file:"libavutil",configuration:"--enable-shared",license:"LGPL version 2.1 or later"}],
  }));
  assert.deepEqual(verifyLicenseFiles(resources,{strictNative:true}),[]);
});

for (const platform of ["linux", "win32", "darwin"]) {
  test(`${platform} Conda OpenCV version is checked against its packaging profile`, t => {
    const {resources,notices,context} = fixture(t,platform);
    collectChromiumNotice(context);
    const file = path.join(notices, "inventory.json");
    const inventory = JSON.parse(fs.readFileSync(file, "utf8"));
    inventory.packages.find(item => item.name === "opencv-python").version = "5.0.0";
    fs.writeFileSync(file, JSON.stringify(inventory));
    fs.writeFileSync(path.join(notices, "runtime-build.json"), JSON.stringify({
      python: "3.12.15", platform, packaging_profile: "conda",
    }));
    if (platform === "darwin") assert.throws(() => verifyLicenseFiles(resources), /opencv-python/);
    else assert.deepEqual(verifyLicenseFiles(resources, {strictNative: true}), []);
  });
}

test("strict check reads pending coverage even if the summary omits it", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({
    binaries:[{path:"unknown.dylib",notice_coverage:"needs-review",license_files:[]}],unresolved_notices:[],
  }));
  assert.throws(() => verifyLicenseFiles(resources,{strictNative:true}),/unknown\.dylib/);
});

for (const [name, relative] of [
  ["compiled Python", "backend/THIRD_PARTY_LICENSES/packaging-26.4/packaging/licenses/__pycache__/_spdx.cpython-312.pyc"],
  ["a Finder file", "backend/THIRD_PARTY_LICENSES/reference/.DS_Store"],
  ["a patch leftover", "licenses/reference/README.md.orig"],
]) {
  test(`packaging rejects ${name} among the notices`, t => {
    const {resources,context} = fixture(t);
    collectChromiumNotice(context);
    const file = path.join(resources, relative);
    fs.mkdirSync(path.dirname(file), {recursive:true});
    fs.writeFileSync(file, "left behind");
    assert.throws(() => verifyLicenseFiles(resources), /Build by-product among the packaged notices/);
  });
}

for (const [name, roots, text] of [
  ["the Mac checkout", ["/Users/builder/Code/OpenScope", "/Users/builder"], "Install to: /Users/builder/Code/OpenScope/build/native-security/prefix"],
  ["the Windows home folder in JSON", ["C:\\Users\\builder\\OpenScope", "C:\\Users\\builder"], JSON.stringify({cache:"C:\\Users\\builder\\AppData\\Local\\Temp"})],
  ["a Windows path with forward slashes", ["C:\\Users\\builder\\OpenScope", "C:\\Users\\builder"], "c:/users/BUILDER/openscope/build"],
]) {
  test(`packaging rejects a notice that names ${name}`, t => {
    const {resources,notices,context} = fixture(t);
    collectChromiumNotice(context);
    fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({python:"3.12.15 (test fixture)",ffmpeg:[],opencv_build:text}));
    assert.throws(() => verifyLicenseFiles(resources,{machineRoots:roots}),/names a folder on the build machine: backend\/THIRD_PARTY_LICENSES\/runtime-build\.json/);
  });
}

test("a builder's account name in a project address is not a machine path", () => {
  const patterns = machinePathPatterns(["/Users/builder/Code/OpenScope", "/Users/builder"]);
  assert.equal(patterns.some(pattern => pattern.test("https://github.com/builder/openscope")), false);
  // A home such as /root is too short to tell apart from ordinary text.
  assert.equal(machinePathPatterns(["/src/openscope", "/root"]).length, 1);
});

test("notice names are judged by file name, not by words inside them", () => {
  assert.equal(isJunk("numpy-2.0.2/numpy/LICENSE.txt"), false);
  assert.equal(isJunk("native/pycache-notes/COPYING"), false);
  assert.equal(isJunk("a\\__pycache__\\b.cpython-312.pyc"), true);
});

for (const [name, platform, ffmpegVersion, qtVersion, error] of [
  ["a matching Windows build", "win32", "9.0.2", "6.12.1", null],
  ["a matching Mac build", "darwin", "8.1.3", null, null],
  ["a newer Windows Qt", "win32", "9.0.2", "6.12.2", /states "Qt 6\.12\.1" for Windows, but this build bundles Qt 6\.12\.2/],
  ["a newer Windows FFmpeg", "win32", "9.0.3", "6.12.1", /for Windows, but this build bundles FFmpeg 9\.0\.3/],
  ["a longer version that only starts the same", "darwin", "8.1.30", null, /for macOS, but this build bundles FFmpeg 8\.1\.30/],
]) {
  test(`stated runtime versions are compared with the build: ${name}`, t => {
    const {resources,notices,context} = fixture(t,platform);
    collectChromiumNotice(context);
    fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({
      python:"3.12.15",platform,
      ffmpeg:[{file:"libavutil",version:ffmpegVersion,configuration:"--enable-shared",license:"LGPL version 2.1 or later"}],
    }));
    const qtNotice = `native/qt6-main-${qtVersion}/1-qt-${qtVersion}-third-party-licenses.txt`;
    if (qtVersion) {
      fs.mkdirSync(path.dirname(path.join(notices,qtNotice)),{recursive:true});
      fs.writeFileSync(path.join(notices,qtNotice),"Libraries covered: Qt6Core\n" + "Permission is hereby granted. ".repeat(12));
    }
    const binaries = qtVersion ? [{path:"Qt6Core.dll",notice_coverage:"collected",license_files:[qtNotice],
      owner:{name:"qt6-main",version:qtVersion,kind:"conda-package"}}] : [];
    fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({binaries,unresolved_notices:[]}));
    if (error) assert.throws(() => verifyLicenseFiles(resources), error);
    else assert.deepEqual(verifyLicenseFiles(resources,{strictNative:true}),[]);
  });
}

test("the Windows installer does not pack the unused elevate helper", () => {
  const settings = JSON.parse(fs.readFileSync(path.resolve(__dirname,"../package.json"),"utf8"));
  // elevate.exe serves electron-updater only, and would ship without a notice.
  assert.equal(settings.build.nsis.packElevateHelper, false);
  assert.notEqual(settings.build.nsis.perMachine, true);
});

test("packaging rejects Python code filed as a notice", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.mkdirSync(path.join(notices,"packaging-26.4/packaging/licenses"),{recursive:true});
  fs.writeFileSync(path.join(notices,"packaging-26.4/packaging/licenses/_spdx.py"),"EXCEPTIONS = {}");
  assert.throws(() => verifyLicenseFiles(resources),/Python code among the packaged notices/);
});

const referenceFiles = resources => {
  const walk = directory => fs.readdirSync(directory,{withFileTypes:true}).flatMap(entry => entry.isDirectory()
    ? walk(path.join(directory,entry.name)) : [path.join(directory,entry.name)]);
  const reference = path.join(resources,"licenses","reference");
  return walk(reference).map(found => path.relative(reference,found).split(path.sep).join("/"));
};

test("each platform's reference folder keeps only what its own build uses", t => {
  const mac = referenceFiles(fixture(t,"darwin").resources);
  const windows = referenceFiles(fixture(t,"win32").resources);
  const linux = referenceFiles(fixture(t,"linux").resources);
  assert.ok(mac.includes("notices/macos/Mantle-LICENSE.md") && mac.includes("macos-native-sources.json"));
  assert.deepEqual(mac.filter(name => /conda|windows|linux/.test(name)),[]);
  assert.ok(windows.includes("notices/conda/librsvg-2.62.4-crate-licenses.txt") && windows.includes("windows-runtime.yml"));
  assert.deepEqual(windows.filter(name => /macos|linux/.test(name)),[]);
  assert.ok(linux.includes("licenses/conda/MIT.txt") && linux.includes("linux-runtime.yml"));
  assert.deepEqual(linux.filter(name => /macos|windows/.test(name)),[]);
  for (const names of [mac,windows,linux]) {
    assert.ok(names.includes("licenses/MPL-2.0.txt") && names.includes("notices/pyserial-3.5-LICENSE.txt"));
  }
});

test("a path is another platform's when every platform word in it is foreign", () => {
  assert.equal(otherPlatform("notices/conda/eigen-5.0.1/COPYING.MPL2","mac"),true);
  assert.equal(otherPlatform("notices/conda/eigen-5.0.1/COPYING.MPL2","win"),false);
  assert.equal(otherPlatform("notices/conda/example-windows.txt","linux"),true);
  assert.equal(otherPlatform("notices/conda/example-windows.txt","win"),false);
  assert.equal(otherPlatform("licenses/Apache-2.0.txt","mac"),false);
});

test("a reference file for another platform is not published", t => {
  const {resources,notices,context} = fixture(t,"win32");
  collectChromiumNotice(context);
  fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({python:"3.12.15 (test fixture)",ffmpeg:[],platform:"win32"}));
  fs.writeFileSync(path.join(resources,"licenses","THIRD_PARTY_NOTICES.md"),"| Windows | none | none |\n");
  verifyLicenseFiles(resources);
  fs.mkdirSync(path.join(resources,"licenses/reference/notices/macos"),{recursive:true});
  fs.writeFileSync(path.join(resources,"licenses/reference/notices/macos/Mantle-LICENSE.md"),"Mantle");
  assert.throws(() => verifyLicenseFiles(resources),/Reference file for another platform among the packaged notices: licenses\/reference\/notices\/macos\/Mantle-LICENSE.md/);
});

const crateList = `third_party_libraries:
- package_name: complete
  package_version: 1.0.0
  license: MIT
  licenses:
  - license: MIT
    text: |
      Permission is hereby granted
- package_name: gap
  package_version: '0.2.0'
  license: MIT
  licenses:
  - license: MIT
    text: NOT FOUND
`;

test("a Rust library's missing crate licence must be recorded beside its list", t => {
  const {resources,notices,context} = fixture(t,"win32");
  collectChromiumNotice(context);
  const folder = path.join(notices,"native","example-1.0");
  fs.mkdirSync(folder,{recursive:true});
  fs.writeFileSync(path.join(folder,"1-THIRDPARTY.yml"),crateList);
  assert.throws(() => verifyLicenseFiles(resources),/example-1.0 lists Rust crates without their licence text: gap 0.2.0/);
  fs.writeFileSync(path.join(folder,"2-example-1.0-crate-licenses.txt"),"=== gap 0.1.0 ===\nMIT: an older version\n");
  assert.throws(() => verifyLicenseFiles(resources),/gap 0.2.0/);
  fs.writeFileSync(path.join(folder,"2-example-1.0-crate-licenses.txt"),
    "=== gap 0.2.0 ===\r\nMIT: the crate ships no file with this text. The standard text is reference/licenses/conda/MIT.txt.\r\n");
  assert.throws(() => verifyLicenseFiles(resources),/missing or empty: reference\/licenses\/conda\/MIT.txt/);
  fs.cpSync(path.join(resources,"licenses","reference"),path.join(notices,"reference"),{recursive:true});
  assert.deepEqual(verifyLicenseFiles(resources),[]);
});

test("a native library whose only notice points elsewhere is rejected", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  fs.mkdirSync(path.join(notices,"native","pcre2-10.49"),{recursive:true});
  fs.writeFileSync(path.join(notices,"native","pcre2-10.49","0-COPYING"),"Please see the file LICENCE.md in the PCRE2 distribution.");
  const binary = {path:"pcre2-8.dll",owner:{name:"pcre2",kind:"conda-package"},license_files:["native/pcre2-10.49/0-COPYING"],notice_coverage:"collected"};
  fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({binaries:[binary],unresolved_notices:[]}));
  assert.throws(() => verifyLicenseFiles(resources),/only notice for pcre2 points to a licence text that is not included/);
  fs.writeFileSync(path.join(notices,"native","pcre2-10.49","0-COPYING"),"PCRE2 LICENCE\n" + "Redistribution and use in source and binary forms are permitted. ".repeat(8));
  assert.deepEqual(verifyLicenseFiles(resources),[]);
});

test("Qt needs the notices for the other projects' code inside it", t => {
  const {resources,notices,context} = fixture(t,"win32");
  collectChromiumNotice(context);
  fs.writeFileSync(path.join(notices,"runtime-build.json"),JSON.stringify({python:"3.12.15 (test fixture)",ffmpeg:[],platform:"win32"}));
  fs.writeFileSync(path.join(resources,"licenses","THIRD_PARTY_NOTICES.md"),"| Windows | none | Qt 6.12.1 |\n");
  const folder = path.join(notices,"native","qt6-main-6.12.1");
  fs.mkdirSync(folder,{recursive:true});
  fs.writeFileSync(path.join(folder,"0-LGPL-3.0-only.txt"),"GNU LESSER GENERAL PUBLIC LICENSE ".repeat(20));
  const owner = {name:"qt6-main",version:"6.12.1",kind:"conda-package"};
  const inventory = files => fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({unresolved_notices:[],binaries:
    ["Qt6Core.dll","qt6\\plugins\\platforms\\qwindows.dll"].map(file => ({path:file,owner,license_files:files,notice_coverage:"collected"}))}));
  inventory(["native/qt6-main-6.12.1/0-LGPL-3.0-only.txt"]);
  assert.throws(() => verifyLicenseFiles(resources),/Qt6Core.dll has no notices recovered from the source of qt6-main. Run scripts\/recover_conda_qt_notices.py/);
  const listed = ["native/qt6-main-6.12.1/0-LGPL-3.0-only.txt","native/qt6-main-6.12.1/1-qt-6.12.1-third-party-licenses.txt"];
  inventory(listed);
  assert.throws(() => verifyLicenseFiles(resources),/missing or empty: native\/qt6-main-6.12.1\/1-qt-6.12.1-third-party-licenses.txt/);
  const recovered = covered => fs.writeFileSync(path.join(folder,"1-qt-6.12.1-third-party-licenses.txt"),
    `Third-party code inside Qt Base 6.12.1\r\n\r\n${covered}\r\n\r\n=== MD4C (md4c) ===\r\n` + "Permission is hereby granted. ".repeat(12));
  recovered("Libraries covered: Qt6Core Qt6Gui\r\nPlugins covered: qminimal");
  assert.throws(() => verifyLicenseFiles(resources),/qwindows.dll is not covered by 1-qt-6.12.1-third-party-licenses.txt/);
  recovered("Libraries covered: Qt6Core Qt6Gui\r\nPlugins covered: qminimal qwindows");
  assert.deepEqual(verifyLicenseFiles(resources),[]);
});

test("libuuid needs the copyright notices recovered from its source", t => {
  const {resources,notices,context} = fixture(t,"linux");
  collectChromiumNotice(context);
  const folder = path.join(notices,"native","libuuid-2.42.4");
  fs.mkdirSync(folder,{recursive:true});
  fs.writeFileSync(path.join(folder,"0-notice-util-linux-2.42.4_libuuid_COPYING"),"Modified BSD License. ".repeat(12));
  const owner = {name:"libuuid",version:"2.42.4",kind:"conda-package"};
  const inventory = files => fs.writeFileSync(path.join(notices,"native-inventory.json"),JSON.stringify({unresolved_notices:[],binaries:
    [{path:"libuuid.so.1",owner,license_files:files,notice_coverage:"collected"}]}));
  inventory(["native/libuuid-2.42.4/0-notice-util-linux-2.42.4_libuuid_COPYING"]);
  assert.throws(() => verifyLicenseFiles(resources),/libuuid.so.1 has no notices recovered from the source of libuuid. Run scripts\/recover_conda_copyright_lines.py/);
  inventory(["native/libuuid-2.42.4/0-notice-util-linux-2.42.4_libuuid_COPYING","native/libuuid-2.42.4/1-libuuid-2.42.4-copyright-lines.txt"]);
  fs.writeFileSync(path.join(folder,"1-libuuid-2.42.4-copyright-lines.txt"),
    "Copyright notices in the source files of libuuid 2.42.4\n\nLibraries covered: uuid\n\n" + "Copyright (C) 1996, 1997 Theodore Ts'o.\n".repeat(6));
  assert.deepEqual(verifyLicenseFiles(resources),[]);
});

test("every framework in the Mac app needs a recorded notice", t => {
  const {resources,context} = fixture(t,"darwin");
  collectChromiumNotice(context);
  const frameworks = path.join(resources,"..","Frameworks");
  for (const name of ["Electron Framework","Mantle","ReactiveObjC","Squirrel"]) fs.mkdirSync(path.join(frameworks,`${name}.framework`),{recursive:true});
  fs.mkdirSync(path.join(frameworks,"OpenScope Helper.app"),{recursive:true});
  assert.throws(() => verifyLicenseFiles(resources),/Chromium notices no longer include Squirrel/);
  fs.writeFileSync(path.join(resources,"licenses","LICENSES.chromium.html"),"Exact runtime Chromium notices, with Squirrel");
  assert.deepEqual(verifyLicenseFiles(resources),[]);
  fs.rmSync(path.join(resources,"licenses/reference/notices/macos/Mantle-LICENSE.md"));
  assert.throws(() => verifyLicenseFiles(resources),/missing or empty: licenses\/reference\/notices\/macos\/Mantle-LICENSE.md/);
  fs.rmSync(path.join(frameworks,"Mantle.framework"),{recursive:true});
  fs.mkdirSync(path.join(frameworks,"Sparkle.framework"));
  assert.throws(() => verifyLicenseFiles(resources),/bundles Sparkle.framework and no licence notice is recorded/);
});

test("the pinned Electron sources are for the Electron this app is built with", () => {
  const root = path.resolve(__dirname,"../..");
  const sources = JSON.parse(fs.readFileSync(path.join(root,"third_party/release-sources.json"),"utf8"));
  const settings = JSON.parse(fs.readFileSync(path.join(root,"desktop/package.json"),"utf8"));
  assert.equal(sources.electron.version,settings.devDependencies.electron);
  assert.deepEqual(Object.keys(sources.electron.mac_frameworks).sort(),["Mantle","ReactiveObjC","Squirrel"]);
});

test("the notices for code compiled into Python are required", t => {
  const {resources,notices,context} = fixture(t);
  collectChromiumNotice(context);
  const file = path.join(notices,"inventory.json");
  const inventory = JSON.parse(fs.readFileSync(file,"utf8"));
  fs.writeFileSync(file,JSON.stringify({...inventory,python_notices:[]}));
  assert.throws(() => verifyLicenseFiles(resources),/third-party code compiled into Python are missing/);
  fs.writeFileSync(file,JSON.stringify(inventory));
  fs.rmSync(path.join(notices,inventory.python_notices[0]));
  assert.throws(() => verifyLicenseFiles(resources),/missing or empty: python-3.12.15-incorporated-software-licenses.rst/);
});
