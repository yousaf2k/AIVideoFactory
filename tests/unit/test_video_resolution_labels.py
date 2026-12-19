"""
Offline tests for video resolution label handling in core.config_utils.

Every p-label selectable in the video-resolution dropdowns (GenerationDialog,
ShotGrid batch) must resolve to its own dimensions — an unknown label used to
fall back silently to 720p (1280 width), which made selections appear ignored.
"""
import pytest

from core.config_utils import (
    calculate_minimax_h3_dimensions,
    calculate_video_dimensions,
)


@pytest.mark.parametrize("label,expected", [
    ("120p", (216, 120)),
    ("240p", (432, 240)),
    ("480p", (848, 480)),
    ("720p", (1280, 720)),
    ("1080p", (1920, 1080)),
    ("608", (608, 336)),   # scalar width (landscape)
])
def test_labels_map_to_distinct_dimensions(label, expected):
    assert calculate_video_dimensions("16:9", label) == expected


def test_unknown_label_falls_back_to_config_default():
    # Fallback is intentional but must stay 720p-like, not crash.
    assert calculate_video_dimensions("16:9", "not-a-resolution")[0] == 1280


@pytest.mark.parametrize("label,expected", [
    ("120p", (224, 128)),    # rounded up to multiples of 32
    ("240p", (448, 256)),
    ("480p", (864, 480)),
    ("720p", (1280, 736)),
    ("1080p", (1920, 1088)),
])
def test_minimax_h3_rounds_all_labels_to_32(label, expected):
    assert calculate_minimax_h3_dimensions("16:9", label) == expected


def test_portrait_uses_resolution_as_height():
    # For portrait the scalar/p-label resolution is the height, not the width.
    # "240p" -> res 432 as height, width derived: int(432 * 9 / 16) -> 240 (floor 8)
    assert calculate_video_dimensions("9:16", "240p") == (240, 432)
