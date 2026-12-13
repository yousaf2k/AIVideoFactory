"""
GeminiWeb music prompt composition: duration-led, no "Create a music:" prefix.
"""
from core.geminiweb_music_subprocess import compose_music_prompt


def test_duration_leads_the_prompt():
    assert compose_music_prompt("slow melancholic piano", 30) == "30 seconds of slow melancholic piano"
    # Fractional durations round to whole seconds
    assert compose_music_prompt("upbeat drums", 30.4) == "30 seconds of upbeat drums"
    assert compose_music_prompt("upbeat drums", 29.5) == "30 seconds of upbeat drums"


def test_no_prefix_is_added():
    """The old 'Create a music:' prefix is gone — prompt text only."""
    result = compose_music_prompt("warm jazz", 60)
    assert "Create a music" not in result
    assert result == "60 seconds of warm jazz"


def test_no_duration_keeps_bare_prompt():
    assert compose_music_prompt("warm jazz", None) == "warm jazz"
    assert compose_music_prompt("warm jazz", 0) == "warm jazz"


def test_empty_prompt_with_duration():
    assert compose_music_prompt("", 30) == "30 seconds of"
    assert compose_music_prompt("   ", None) == ""
