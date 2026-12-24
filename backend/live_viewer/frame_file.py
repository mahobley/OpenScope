"""Recorded sonar frame files: the GLS10's own JPEG plus OpenScope metadata.

A frame file is the JPEG exactly as the sonar sent it, with two additions that
no JPEG decoder looks at:

  FF D8                      start of image (from the original JPEG)
  FF EA <length>             application segment (APP10), added by OpenScope
      "OpenScope\\0" <record>
  ...                        the rest of the original JPEG, unchanged
  FF D9                      end of image (from the original JPEG)
  "OpenScope\\0" <record>     second copy of the record
  <uint32 length> "OSFT"     trailer locating the second copy

The record (little-endian) is:

  uint8    version (1)
  uint8    reserved (0)
  uint16   length of the pre-JPEG block
  uint32   frame ID
  int64    capture time, Unix microseconds
  float32  temperature, Celsius                  (NaN if unknown)
  float32  tilt, degrees as reported             (NaN if unknown)
  float32  roll, degrees as reported             (NaN if unknown)
  float32  requested range, feet; 0 means "min"  (NaN if unknown)
  uint32   length of the original JPEG
  uint32   CRC32 of the original JPEG
  bytes    pre-JPEG block exactly as received (range scale, theta table, ...)
  uint32   CRC32 of every record byte before this field

Removing the segment and everything after the original end-of-image marker
gives back the sonar's JPEG byte for byte; ``read_frame_file`` does this and
checks it against the stored CRC.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from typing import Optional, Union

JPEG_SOI = b"\xff\xd8"
SEGMENT_MARKER = b"\xff\xea"
IDENTIFIER = b"OpenScope\x00"
TRAILER_MAGIC = b"OSFT"
VERSION = 1
_FIXED = struct.Struct("<BBHIqffffII")
_CRC = struct.Struct("<I")
_TRAILER = struct.Struct("<I4s")
# A JPEG segment length is a uint16 that counts itself.
MAX_PREJPG_BYTES = 0xFFFF - 2 - len(IDENTIFIER) - _FIXED.size - _CRC.size


@dataclass(frozen=True)
class FrameFile:
    frame_id: int
    capture_time: float
    temperature_c: Optional[float]
    tilt_degrees: Optional[float]
    roll_degrees: Optional[float]
    requested_range: Union[str, float, None]
    prejpg: bytes
    jpeg: bytes
    """The original JPEG, without OpenScope's additions."""
    image_intact: bool
    """False if the JPEG no longer matches the CRC stored when it was saved."""


def _pack_float(value: Optional[float]) -> float:
    return math.nan if value is None else float(value)


def _unpack_float(value: float) -> Optional[float]:
    return None if math.isnan(value) else value


def build_frame_file(
    jpeg: bytes,
    prejpg: bytes,
    frame_id: int,
    capture_time: float,
    temperature_c: Optional[float] = None,
    tilt_degrees: Optional[float] = None,
    roll_degrees: Optional[float] = None,
    requested_range: Union[str, int, float, None] = None,
) -> bytes:
    """Return the bytes of a frame file for one JPEG received from the sonar."""
    if not jpeg.startswith(JPEG_SOI):
        raise ValueError("Sonar frame is not a JPEG")
    if len(prejpg) > MAX_PREJPG_BYTES:
        raise ValueError(f"Pre-JPEG block of {len(prejpg)} bytes does not fit in a JPEG segment")
    if requested_range == "min":
        requested_range = 0.0
    elif isinstance(requested_range, str):
        requested_range = None
    body = _FIXED.pack(
        VERSION, 0, len(prejpg), frame_id & 0xFFFFFFFF,
        round(capture_time * 1_000_000),
        _pack_float(temperature_c), _pack_float(tilt_degrees),
        _pack_float(roll_degrees), _pack_float(requested_range),
        len(jpeg), zlib.crc32(jpeg),
    ) + prejpg
    copy = IDENTIFIER + body + _CRC.pack(zlib.crc32(body))
    segment = SEGMENT_MARKER + struct.pack(">H", len(copy) + 2) + copy
    return b"".join((
        JPEG_SOI, segment, jpeg[2:], copy, _TRAILER.pack(len(copy), TRAILER_MAGIC),
    ))


def _parse_copy(copy: bytes):
    """Return (fields, prejpg) from one identifier-plus-record copy, or None."""
    if not copy.startswith(IDENTIFIER):
        return None
    record = copy[len(IDENTIFIER):]
    if len(record) < _FIXED.size + _CRC.size:
        return None
    fields = _FIXED.unpack_from(record)
    if fields[0] != VERSION or len(record) != _FIXED.size + fields[2] + _CRC.size:
        return None
    body = record[:-_CRC.size]
    if _CRC.unpack_from(record, len(body))[0] != zlib.crc32(body):
        return None
    return fields, body[_FIXED.size:]


def _leading_copy(data: bytes) -> Optional[bytes]:
    if data[2:4] != SEGMENT_MARKER or len(data) < 6:
        return None
    length = struct.unpack_from(">H", data, 4)[0]
    return data[6:4 + length] if length >= 2 and 4 + length <= len(data) else None


def _trailing_copy(data: bytes) -> Optional[bytes]:
    if len(data) < _TRAILER.size:
        return None
    length, magic = _TRAILER.unpack_from(data, len(data) - _TRAILER.size)
    start = len(data) - _TRAILER.size - length
    if magic != TRAILER_MAGIC or start < 2:
        return None
    return data[start:start + length]


def read_frame_file(data: bytes) -> Optional[FrameFile]:
    """Parse a frame file; return None if it holds no valid OpenScope record."""
    if not data.startswith(JPEG_SOI):
        return None
    parsed = None
    for copy in (_leading_copy(data), _trailing_copy(data)):
        parsed = None if copy is None else _parse_copy(copy)
        if parsed is not None:
            break
    if parsed is None:
        return None
    fields, prejpg = parsed
    (_version, _reserved, _prejpg_length, frame_id, capture_us, temperature,
     tilt, roll, requested, jpeg_length, jpeg_crc) = fields
    # Both copies are the same length, so either one locates the original JPEG.
    after_segment = 2 + 4 + len(IDENTIFIER) + _FIXED.size + len(prejpg) + _CRC.size
    jpeg = JPEG_SOI + data[after_segment:after_segment + jpeg_length - 2]
    requested_range = _unpack_float(requested)
    return FrameFile(
        frame_id=frame_id,
        capture_time=capture_us / 1_000_000,
        temperature_c=_unpack_float(temperature),
        tilt_degrees=_unpack_float(tilt),
        roll_degrees=_unpack_float(roll),
        requested_range="min" if requested_range == 0 else requested_range,
        prejpg=prejpg,
        jpeg=jpeg,
        image_intact=len(jpeg) == jpeg_length and zlib.crc32(jpeg) == jpeg_crc,
    )
