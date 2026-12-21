import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from live_viewer import warp_polar_to_xy as warp
from live_viewer.frame_file import build_frame_file


@pytest.fixture
def recording(tmp_path):
    images = tmp_path / "images"
    sidecars = tmp_path / "sidecars"
    images.mkdir()
    sidecars.mkdir()
    angles = np.linspace(-1.2, 1.2, 16, dtype="<f4")
    block = bytes(68) + angles.tobytes()
    raw = images / "raw.jpg"
    Image.fromarray(np.arange(16 * 32, dtype=np.uint8).reshape(16, 32)).save(raw)
    (sidecars / "raw.prejpg.bin").write_bytes(block)
    (images / "embedded.jpg").write_bytes(build_frame_file(raw.read_bytes(), block, 7, 1))
    with Image.open(raw) as image:
        Image.fromarray(np.rot90(np.asarray(image))).save(images / "old_raw_rotated.png")
    (sidecars / "angles.csv").write_text("theta_degrees\n" + "".join(
        f"{angle}\n" for angle in np.degrees(angles.astype(float))))
    (sidecars / "old_warp_metadata.txt").write_text(
        "source_polar_rows_theta: 16\nsource_polar_columns_range: 32\n"
        "estimated_selected_range_meters: 5.1\ntheta_csv: angles.csv\n")
    return images, sidecars


def test_sidecars_and_embedded_angles_have_the_same_orientation(recording):
    images, sidecars = recording
    pixels, theta, _ = warp.load_polar_frame(images / "embedded.jpg")
    for name, source in (("old_raw_rotated.png", sidecars), ("raw.jpg", sidecars),
                         ("raw.jpg", sidecars / "angles.csv"), ("raw.jpg", sidecars / "old_warp_metadata.txt")):
        other, angles, distance = warp.load_polar_frame(images / name, source, rotated=name.endswith(".png"))
        np.testing.assert_array_equal(other, pixels)
        np.testing.assert_allclose(theta, angles)
        if name.endswith(".png") or source.suffix == ".txt":
            assert distance == 5.1


def test_standalone_mixed_batch_continues_after_bad_image(recording, tmp_path):
    images, sidecars = recording
    output = tmp_path / "output"
    command = [sys.executable, warp.__file__, images, "--metadata-dir", sidecars,
               "--width", "64", "--height", "64", "--out", output]
    subprocess.run(command, cwd=tmp_path, check=True)
    assert {file.name for file in output.iterdir()} == {
        "raw_xy.png", "embedded_xy.png", "old_raw_rotated_xy.png"}
    np.testing.assert_array_equal(np.asarray(Image.open(output / "old_raw_rotated_xy.png")),
                                  np.asarray(Image.open(output / "raw_xy.png")))
    (images / "aaa.jpg").write_bytes((images / "raw.jpg").read_bytes())
    (output / "raw_xy.png").unlink()
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1 and "aaa.jpg" in result.stderr
    assert (output / "raw_xy.png").exists()


def test_no_sidecar_or_bad_geometry(recording):
    images, sidecars = recording
    raw = images / "raw.jpg"
    with pytest.raises(ValueError, match="no OpenScope metadata"):
        warp.load_polar_frame(raw)
    with pytest.raises(ValueError, match="no embedded"):
        warp.read_theta_table(raw, 16)
    summary = sidecars / "old_warp_metadata.txt"
    summary.write_text(summary.read_text().replace("16", "17"))
    with pytest.raises(ValueError, match="does not match"):
        warp.load_polar_frame(raw, summary)
    csv = sidecars / "angles.csv"
    csv.write_text("theta_degrees\n1\n2\n")
    with pytest.raises(ValueError, match="2 theta rows"):
        warp.load_polar_frame(raw, csv)


def test_bad_checksum_cannot_be_hidden_by_external_angles(recording):
    images, sidecars = recording
    frame = images / "embedded.jpg"
    data = bytearray(frame.read_bytes())
    data[len(data) // 2] ^= 1
    frame.write_bytes(data)
    with pytest.raises(ValueError, match="checksum"):
        warp.load_polar_frame(frame, sidecars / "angles.csv")
    data[20] ^= 1
    data[-20] ^= 1
    frame.write_bytes(data)
    with pytest.raises(ValueError, match="damaged"):
        warp.load_polar_frame(frame)
