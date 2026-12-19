"""
Unit tests for the FlowWeb (Google Flow, flow.google.com) image mode:

- config defaults (URL, model, outputs, director mode off, timeout)
- subprocess pure helpers: text normalization, project registry round-trip,
  per-project lock acquire/release/stale-steal, selected-state heuristics
- image_generator dispatch: mode='flow' routes to generate_image_flowweb and
  reference images no longer force an auto-switch to comfyui in flow mode
- wrapper arg plumbing: model/outputs/profile flags reach the subprocess argv
- concurrent tile attribution: claim registry, sibling-slot detection, and
  _wait_for_new_image never saving a sibling worker's finished tile
  (regression for wrong-image downloads with queued Nano Banana 3 runs)
"""
import os
import sys
import time
from unittest import mock

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import config
import core.flowweb_image_subprocess as fsub
from core.image_generator import generate_image


# ── Config defaults ──────────────────────────────────────────────────────────

def test_flow_config_defaults():
    assert config.FLOWWEB_URL.startswith("https://flow.google.com")
    assert config.FLOW_IMAGE_MODEL == "Nano Banana 3"
    assert config.FLOW_IMAGE_OUTPUTS == "x1"
    assert config.FLOW_AGENT_MODE is False
    assert config.FLOWWEB_TIMEOUT >= 60


def test_flow_has_queue_engine_limit():
    """The queue processor resolves the engine from image_mode ('flow'); it
    must have its own entry in CONCURRENT_GENERATION_LIMITS instead of falling
    back to the default limit of 1 (which serialized all Flow shots)."""
    limits = config.CONCURRENT_GENERATION_LIMITS
    assert "flow" in limits, "flow must not fall through to the 'default' limit"
    # Flow drives the same browser worker pool as GeminiWeb
    assert limits["flow"] == limits["geminiweb"]
    assert limits["flow"] >= 1


def test_flow_choice_lists_match_flow_ui():
    assert fsub.FLOW_MODEL_CHOICES == ["Nano Banana 2 Lite", "Nano Banana 2.1", "Nano Banana 3"]
    assert fsub.FLOW_OUTPUT_CHOICES == ["x1", "x2", "x3", "x4"]
    assert {"16:9", "4:3", "1:1", "3:4", "9:16", "21:9", "3:2", "2:3"}.issubset(
        set(fsub.FLOW_ASPECT_RATIOS)
    )


# ── Pure helpers ─────────────────────────────────────────────────────────────

def test_normalize_text_strips_emoji_and_case():
    assert fsub._normalize_text("🍌 Nano Banana 2.1") == "nano banana 2.1"
    assert fsub._normalize_text("  Outputs   per Prompt ") == "outputs per prompt"
    assert fsub._normalize_text("") == ""


def test_registry_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    assert fsub._registry_get_project_url("proj") is None

    fsub._registry_set_project_url("proj", "https://flow.google.com/project/abc123?x=1")
    assert fsub._registry_get_project_url("proj") == "https://flow.google.com/project/abc123"

    # Non-project URLs must not be registered or returned
    fsub._registry_set_project_url("other", "https://flow.google.com/")
    assert fsub._registry_get_project_url("other") is None


def test_project_lock_acquire_release(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    title = "locktest_project"
    try:
        assert fsub._acquire_project_lock(title) is True
        # Re-entrant: a second acquire in the same process keeps the slot
        assert fsub._acquire_project_lock(title) is True
        assert fsub._HELD_LOCK_PATH == fsub._slot_lock_path(title, 0)
    finally:
        fsub._release_project_lock(title)
    assert not os.path.exists(fsub._slot_lock_path(title, 0))
    assert fsub._HELD_LOCK_PATH is None


def test_project_lock_two_slots(tmp_path, monkeypatch):
    """FLOW_PROJECT_CONCURRENCY=2: when another worker holds slot 0, the
    second worker takes slot 1 instead of waiting."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    monkeypatch.setattr(config, 'FLOW_PROJECT_CONCURRENCY', 2)
    title = "two_slots"
    other = fsub._slot_lock_path(title, 0)
    with open(other, 'w') as f:
        f.write("999999999 0")
    try:
        # Simulate a live holder: the dead-holder check must not steal slot 0
        with mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
            assert fsub._acquire_project_lock(title, timeout=2) is True
            assert fsub._HELD_LOCK_PATH == fsub._slot_lock_path(title, 1)
    finally:
        fsub._release_project_lock(title)
    assert os.path.exists(other), "other worker's slot must stay untouched"
    os.remove(other)


def test_project_lock_steals_dead_holder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    title = "dead_holder"
    lock = fsub._slot_lock_path(title, 0)
    with open(lock, 'w') as f:
        f.write("999999999 0")  # PID that cannot exist on Windows/Linux CI
    # Force the dead-holder check to pass regardless of platform semantics
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=True):
        assert fsub._acquire_project_lock(title, timeout=2) is True
    fsub._release_project_lock(title)
    assert not os.path.exists(lock)


def test_settings_lock_serializes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    title = "settings_lock"
    other = fsub._settings_lock_path(title)
    with open(other, 'w') as f:
        f.write("999999999 0")
    # Slot held by another worker -> settings lock cannot be acquired before
    # the (short) timeout, and must not steal a live-looking holder silently
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
        assert fsub._acquire_settings_lock(title, timeout=1) is True  # best-effort
        assert fsub._HELD_SETTINGS_LOCK is None  # proceeded WITHOUT the lock
    # Once free, it acquires
    os.remove(other)
    try:
        assert fsub._acquire_settings_lock(title, timeout=2) is True
        assert fsub._HELD_SETTINGS_LOCK == other
    finally:
        fsub._release_settings_lock(title)
    assert not os.path.exists(other)


def test_auto_name_pattern_matches_flow_timestamp_names():
    """Flow defaults new projects to names like 'Oct 16 - 12:57'; the
    rename-on-open heal must only touch those, never user-set names."""
    assert fsub._AUTO_NAME_RE.match("Oct 16 - 12:57")
    assert fsub._AUTO_NAME_RE.match("Mar 02 - 02:49")
    assert not fsub._AUTO_NAME_RE.match(
        "Luna's Departure: Earth Without a Moon - project_20261017_153734")
    assert not fsub._AUTO_NAME_RE.match("My Custom Name")


def test_candidate_attribution_prefers_own_prompt():
    """Tile labels derive from the prompt; the scorer must pick OUR tile."""
    ours = {
        'src': 'https://flow.google.com/asb/aaa',
        'w': 768, 'h': 1376,
        'label': 'Lighthouse on a cliff during a storm',
    }
    theirs = {
        'src': 'https://flow.google.com/asb/bbb',
        'w': 1376, 'h': 768,
        'label': 'Red sports car on a coastal highway',
    }
    prompt = "A lighthouse on a cliff during a storm, dramatic waves, moody sky"
    assert fsub._pick_own_candidate([theirs, ours], prompt)['src'] == ours['src']
    assert fsub._pick_own_candidate([theirs], prompt) is None  # keep waiting
    assert fsub._pick_own_candidate([], prompt) is None
    # Score itself: own tile high, foreign tile low
    assert fsub._score_candidate(ours, prompt) > 0.8
    assert fsub._score_candidate(theirs, prompt) < 0.2


def test_selected_hint_heuristics():
    assert fsub._selected_hint({'pressed': 'true'}) is True
    assert fsub._selected_hint({'checked': 'true'}) is True
    assert fsub._selected_hint({'state': 'checked'}) is True
    assert fsub._selected_hint({'cls': 'chip bg-white text-black'}) is True
    assert fsub._selected_hint({'pressed': 'false', 'cls': ''}) is False


def test_selected_hint_reads_parent_toggle_classes():
    """mat-button-toggle-checked sits on the wrapper, not the button."""
    assert fsub._selected_hint({'cls': '', 'pcls': 'mat-button-toggle checked'}) is True


def test_control_text_matches_icon_ligature_prefixes():
    """Flow toggle text concatenates the icon ligature without a space
    ('crop_16_916:9', 'imageimage'), so suffix matching is required."""
    assert fsub._control_text_matches({'text': '16:9'}, '16:9')
    assert fsub._control_text_matches({'text': 'crop_16_916:9'}, '16:9')
    assert fsub._control_text_matches({'text': 'crop_9_169:16'}, '9:16')
    assert fsub._control_text_matches({'text': 'imageimage'}, 'image')
    assert fsub._control_text_matches({'text': 'videocamvideo'}, 'video')
    assert fsub._control_text_matches({'text': 'x1'}, 'x1')
    # No cross-matches between similar ratios
    assert not fsub._control_text_matches({'text': 'crop_16_916:9'}, '9:16')
    assert not fsub._control_text_matches({'text': 'crop_9_169:16'}, '16:9')
    assert not fsub._control_text_matches({'text': 'nanobanana2.1x4'}, 'x1')


def test_find_model_trigger_ignores_settings_chip():
    """The prompt-bar settings chip embeds the model name too — the model
    dropdown must be found by its 'Select model family' aria-label."""
    controls = [
        {"text": "nano banana 2.1 crop_16_9 x1", "aria": "settings trigger",
         "haspopup": "", "cls": "mdc-button settings-trigger-button"},
        {"text": "nano banana 2.1 arrow_drop_down", "aria": "select model family",
         "haspopup": "menu", "cls": "mdc-button mat-mdc-menu-trigger"},
    ]
    trig = fsub._find_model_trigger(controls)
    assert trig is not None
    assert trig["aria"] == "select model family"

    # No popover present: only the chip is visible -> no dropdown found
    assert fsub._find_model_trigger([controls[0]]) is None


def test_extract_aspect_ratio_and_trigger_detection():
    assert fsub._extract_aspect_ratio("aspect ratio: 16:9") == "16:9"
    assert fsub._extract_aspect_ratio("9:16arrow_drop_down") == "9:16"
    assert fsub._extract_aspect_ratio("21:9 cinematic") == "21:9"
    assert fsub._extract_aspect_ratio("nano banana 2.1 arrow_drop_down") is None

    controls = [
        {"text": "imageimage", "aria": "", "haspopup": "", "cls": "mat-button-toggle-button"},
        {"text": "16:9arrow_drop_down", "aria": "aspect ratio: 16:9", "haspopup": "menu",
         "cls": "mdc-button mat-mdc-menu-trigger aspect-ratio-menu-trigger"},
        {"text": "nano banana 2.1 arrow_drop_down", "aria": "select model family", "haspopup": "menu",
         "cls": "mdc-button mat-mdc-menu-trigger"},
    ]
    trig = fsub._find_aspect_ratio_trigger(controls)
    assert trig is not None
    assert trig["aria"] == "aspect ratio: 16:9"

    # Legacy inline toggle buttons must not be mistaken for a dropdown trigger
    legacy = [
        {"text": "crop_16_916:9", "aria": "", "haspopup": "", "cls": "mat-button-toggle-button"},
        {"text": "crop_9_169:16", "aria": "", "haspopup": "", "cls": "mat-button-toggle-button"},
    ]
    assert fsub._find_aspect_ratio_trigger(legacy) is None


def test_select_aspect_ratio_dialog_skips_when_already_selected():
    page = mock.MagicMock()
    page.evaluate.return_value = [
        {"text": "9:16arrow_drop_down", "aria": "aspect ratio: 9:16", "haspopup": "menu",
         "cls": "aspect-ratio-menu-trigger"},
    ]
    with mock.patch.object(fsub, "_real_click_marked") as click:
        assert fsub._select_aspect_ratio(page, "9:16") is True
    click.assert_not_called()


def test_select_aspect_ratio_dialog_opens_and_picks_option():
    page = mock.MagicMock()
    before_controls = [
        {"text": "16:9arrow_drop_down", "aria": "aspect ratio: 16:9", "haspopup": "menu",
         "cls": "aspect-ratio-menu-trigger"},
    ]
    after_controls = [
        {"text": "9:16arrow_drop_down", "aria": "aspect ratio: 9:16", "haspopup": "menu",
         "cls": "aspect-ratio-menu-trigger"},
    ]
    page.evaluate.side_effect = [
        before_controls,  # initial _POPOVER_CONTROLS_JS
        True,             # _MARK_ASPECT_RATIO_TRIGGER_JS
        True,             # _MARK_ASPECT_RATIO_MENU_ITEM_JS
        after_controls,   # verification _POPOVER_CONTROLS_JS
    ]
    with mock.patch.object(fsub, "_real_click_marked", return_value=True) as click, \
         mock.patch("time.sleep"):
        assert fsub._select_aspect_ratio(page, "9:16") is True
    assert click.call_count == 2
    # Menu item JS received the requested ratio
    assert page.evaluate.call_args_list[2].args == (fsub._MARK_ASPECT_RATIO_MENU_ITEM_JS, "9:16")


def test_select_aspect_ratio_legacy_inline_fallback():
    page = mock.MagicMock()
    page.evaluate.return_value = [
        {"text": "crop_16_916:9", "aria": "", "haspopup": "", "cls": "", "pcls": "mat-button-toggle-checked"},
        {"text": "crop_9_169:16", "aria": "", "haspopup": "", "cls": "", "pcls": ""},
    ]
    with mock.patch.object(fsub, "_click_popover_button", return_value=True) as click_btn, \
         mock.patch("time.sleep"):
        assert fsub._select_aspect_ratio(page, "9:16") is True
    click_btn.assert_called_once()
    assert click_btn.call_args.args[1]["text"] == "crop_9_169:16"


# ── _ensure_flow_project on a mocked page ────────────────────────────────────

def _mock_page_with_prompt_box():
    page = mock.MagicMock()
    box = mock.MagicMock()
    box.is_visible.return_value = True
    page.query_selector.return_value = box
    page.url = "https://flow.google.com/project/new-id"
    return page


def test_ensure_project_uses_registry_url_first(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    fsub._registry_set_project_url("reg_proj", "https://flow.google.com/project/reg-uuid")
    page = _mock_page_with_prompt_box()

    with mock.patch.object(fsub, '_dismiss_overlays'):
        assert fsub._ensure_flow_project(page, "reg_proj") is True
    page.goto.assert_called_once_with(
        "https://flow.google.com/project/reg-uuid",
        wait_until='domcontentloaded', timeout=45000)


def test_ensure_project_creates_new_when_not_found(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    page = _mock_page_with_prompt_box()
    # Home page has no matching card: locator count == 0
    locator = mock.MagicMock()
    locator.count.return_value = 0
    locator.is_visible.return_value = False
    page.locator.return_value = locator

    with mock.patch.object(fsub, '_dismiss_overlays'), \
         mock.patch.object(fsub, '_open_existing_project_card', return_value=False), \
         mock.patch.object(fsub, '_create_new_project', return_value=True) as create:
        assert fsub._ensure_flow_project(page, "brand_new_proj") is True
        create.assert_called_once()


# ── Dispatch ─────────────────────────────────────────────────────────────────

def test_generate_image_dispatches_flow_mode():
    with mock.patch('core.flowweb_image_generator.generate_image_flowweb') as gen:
        gen.return_value = "/tmp/out.png"
        result = generate_image("a sunset", "/tmp/out.png", mode="flow", project_title="P")
    assert result == "/tmp/out.png"
    gen.assert_called_once()
    kwargs = gen.call_args.kwargs
    assert kwargs['project_title'] == "P"
    # No picker override -> the Flow subprocess falls back to config.FLOW_IMAGE_MODEL
    assert kwargs['model'] is None


def test_generate_image_forwards_flow_model():
    """The generate dialog's Flow Model picker reaches the Flow subprocess."""
    with mock.patch('core.flowweb_image_generator.generate_image_flowweb') as gen:
        gen.return_value = "/tmp/out.png"
        generate_image("a sunset", "/tmp/out.png", mode="flow",
                       project_title="P", flow_model="Nano Banana 3")
    gen.assert_called_once()
    assert gen.call_args.kwargs['model'] == "Nano Banana 3"


def test_generate_image_keeps_flow_mode_with_reference_images():
    """Reference images must NOT auto-switch flow mode to comfyui."""
    with mock.patch('core.flowweb_image_generator.generate_image_flowweb') as gen:
        gen.return_value = "/tmp/out.png"
        generate_image("a sunset", "/tmp/out.png", mode="flow",
                       reference_images=["/tmp/ref.png"])
    gen.assert_called_once()
    assert gen.call_args.kwargs.get('reference_image_path') == ["/tmp/ref.png"]


# ── Concurrent tile attribution (wrong-image download regression) ────────────

OWN = {'src': 'https://flow.google.com/asb/own', 'w': 768, 'h': 768,
       'label': 'lighthouse on a cliff'}
SIB = {'src': 'https://flow.google.com/asb/sib', 'w': 1376, 'h': 768,
       'label': 'red sports car on a coastal highway'}
PROMPT = "A lighthouse on a cliff during a storm, dramatic waves, moody sky"


class _FakeClock:
    """Controllable clock for _wait_for_new_image poll loops."""

    def __init__(self, start=1000.0):
        self.t = start

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _wait_page(results):
    page = mock.MagicMock()
    page.is_closed.return_value = False
    page.evaluate.side_effect = list(results)
    return page


def _install_clock(monkeypatch, start=1000.0):
    clock = _FakeClock(start)
    monkeypatch.setattr(fsub.time, 'time', clock.time)
    monkeypatch.setattr(fsub.time, 'sleep', clock.sleep)
    return clock


def test_tile_claim_round_trip_blocks_sibling(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    src = 'https://flow.google.com/asb/xyz'
    assert fsub._try_claim_tile(src, str(tmp_path / 'a.png'), 'ws') is True
    assert fsub._tile_claimed_by_other(src) is False  # our own claim

    # A fresh claim from another (live) pid blocks both the claim and reuse
    from core import json_atomic
    json_atomic.atomic_write_json(fsub._tile_claims_path(), {
        src: {'pid': 999999999, 'ts': time.time(), 'out': 'x', 'ws': 'ws'}})
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
        assert fsub._tile_claimed_by_other(src) is True
        assert fsub._try_claim_tile(src, str(tmp_path / 'b.png'), 'ws') is False

    # A dead or stale holder's claim is stolen
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=True):
        assert fsub._tile_claimed_by_other(src) is False
        assert fsub._try_claim_tile(src, str(tmp_path / 'c.png'), 'ws') is True


def test_other_workers_active_detects_sibling_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    monkeypatch.setattr(config, 'FLOW_PROJECT_CONCURRENCY', 2)
    ws = 'slotws'
    assert fsub._other_workers_active(ws) is False

    other = fsub._slot_lock_path(ws, 0)
    with open(other, 'w') as f:
        f.write("999999999 0")
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
        assert fsub._other_workers_active(ws) is True
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=True):
        assert fsub._other_workers_active(ws) is False
    # Our own slot file never counts as a sibling
    with mock.patch.object(fsub, '_HELD_LOCK_PATH', other), \
         mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
        assert fsub._other_workers_active(ws) is False


def test_wait_returns_own_tile_not_sibling(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch)
    results = [{'ready': [SIB], 'busy': []}] * 2 + [{'ready': [SIB, OWN], 'busy': []}] * 3
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 60,
            workspace_key='ws', output_path=str(tmp_path / 'own.png'))
    assert got and got['src'] == OWN['src']
    # Only our tile may end up claimed
    import json
    claims = json.load(open(fsub._tile_claims_path(), encoding='utf-8'))
    assert OWN['src'].split('?')[0] in claims
    assert SIB['src'].split('?')[0] not in claims


def test_wait_skips_tile_claimed_by_sibling(tmp_path, monkeypatch):
    """A tile claimed by a live sibling is invisible to us — even when its
    label would word-match (the true owner downloads it, not us)."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch, start=1100.0)
    from core import json_atomic
    json_atomic.atomic_write_json(fsub._tile_claims_path(), {
        OWN['src'].split('?')[0]: {'pid': 999999999, 'ts': 1100.0, 'out': 'x', 'ws': 'ws'}})
    with mock.patch.object(fsub, '_lock_holder_dead', return_value=False):
        results = [{'ready': [OWN], 'busy': []}] * 40
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 30,
            workspace_key='ws', output_path=str(tmp_path / 'own.png'))
    assert got is None  # kept waiting, never saved the (claimed) tile


def test_generic_sheet_label_never_cross_claims():
    """Parallel character sheets share all boilerplate, so Flow's generic
    summaries ('Character reference sheet creation', '... character
    reference ...') score 0.67-0.75 for EVERY worker. A label without at
    least one content word must never be claimed via prompt-match
    (regression: Nazir's worker downloaded Baala's sheet)."""
    prompt = ("Pixar animation style, create a professional character reference "
              "sheet for an old Punjabi landlord Chaudhry Nazir, 8 views")
    generic = {'src': 'x', 'w': 1600, 'h': 900, 'label': 'Character reference sheet creation'}
    businesswoman = {'src': 'y', 'w': 1600, 'h': 900, 'label': 'Businesswoman character reference'}
    own = {'src': 'z', 'w': 1600, 'h': 900, 'label': 'Chaudhry Nazir character reference'}
    assert fsub._pick_own_candidate([generic], prompt) is None
    assert fsub._pick_own_candidate([businesswoman], prompt) is None
    assert fsub._pick_own_candidate([own], prompt)['src'] == 'z'


def test_busy_match_does_not_shrink_the_deadline(tmp_path, monkeypatch):
    """The queued placeholder (label = full prompt) matches at ~1.0 right
    after submit; the extend branch must never REPLACE the nominal timeout
    with a rolling now+60 window (regression: 300s waits ended after ~87s)."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    clock = _install_clock(monkeypatch, start=1000.0)
    own_busy = {'src': '', 'w': 0, 'h': 0, 'label': 'lighthouse on a cliff during a storm'}
    results = [{'ready': [], 'busy': [own_busy], 'failedCount': 0}] * 4         + [{'ready': [], 'busy': [], 'failedCount': 0}] * 40
    got = fsub._wait_for_new_image(
        _wait_page(results), [], PROMPT, 30, workspace_key='ws',
        output_path=str(tmp_path / 'x.png'))
    assert got is None
    # With the shrink bug the wait rolled to last-busy-poll+60 (~72s+); fixed
    # behaviour ends at the nominal 30s timeout.
    assert (clock.t - 1000.0) < 40


def test_placeholder_transition_attributes_own_tile(tmp_path, monkeypatch):
    """Our queued tile carries the FULL prompt as its label. When it vanishes
    and exactly one new tile appears, that tile is ours even if its label is
    generic (regression: Baala's generic-labelled sheet never downloaded)."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch, start=2000.0)
    placeholder = {'src': '', 'w': 0, 'h': 0, 'label': PROMPT}
    generic_tile = {'src': 'https://flow.google.com/asb/xyz', 'w': 1600, 'h': 900,
                    'label': 'Character reference sheet creation'}
    results = [
        {'ready': [], 'busy': [dict(placeholder)], 'failedCount': 0},
        {'ready': [], 'busy': [dict(placeholder)], 'failedCount': 0},
        {'ready': [dict(generic_tile)], 'busy': [], 'failedCount': 0},
    ]
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 60, workspace_key='ws',
            output_path=str(tmp_path / 'x.png'))
    assert got and got['src'] == generic_tile['src']


def test_placeholder_transition_ambiguous_keeps_waiting(tmp_path, monkeypatch):
    """Two tiles appearing around the transition is ambiguous — never guess."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    clock = _install_clock(monkeypatch, start=2000.0)
    placeholder = {'src': '', 'w': 0, 'h': 0, 'label': PROMPT}
    tile_a = {'src': 'https://flow.google.com/asb/a1', 'w': 1600, 'h': 900,
              'label': 'Character reference sheet creation'}
    tile_b = {'src': 'https://flow.google.com/asb/b2', 'w': 1600, 'h': 900,
              'label': 'Character reference sheet drawing'}
    results = [
        {'ready': [], 'busy': [dict(placeholder)], 'failedCount': 0},
        {'ready': [dict(tile_a), dict(tile_b)], 'busy': [], 'failedCount': 0},
    ]
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 20, workspace_key='ws',
            output_path=str(tmp_path / 'x.png'))
    assert got is None
    import json, os
    if os.path.exists(fsub._tile_claims_path()):
        claims = json.load(open(fsub._tile_claims_path(), encoding='utf-8'))
        assert 'https://flow.google.com/asb/a1' not in claims
        assert 'https://flow.google.com/asb/b2' not in claims


def test_wait_aborts_on_new_usage_limit_failure(tmp_path, monkeypatch):
    """A NEW 'reached your usage limit' failure card aborts the wait fast:
    Flow refused the generation (nothing was charged), so waiting out the
    full timeout would only burn minutes before the same-wall retry."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch)
    results = [
        {'ready': [], 'busy': [], 'failedCount': 1},  # old card, before submit
        {'ready': [], 'busy': [], 'failedCount': 2},  # NEW failure card
    ]
    got = fsub._wait_for_new_image(
        _wait_page(results), [], PROMPT, 60, failed_before=1,
        workspace_key='ws', output_path=str(tmp_path / 'x.png'))
    assert got and got.get('failed')
    assert not (tmp_path / 'x.png').exists()


def test_wait_ignores_pre_existing_failure_cards(tmp_path, monkeypatch):
    """Failure cards that existed before submit (failedCount == failed_before)
    belong to older runs and must not abort the wait."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch, start=1100.0)
    own = {'src': 'https://flow.google.com/asb/new?x=1', 'w': 1024, 'h': 576,
           'label': 'lighthouse on a cliff during a storm'}
    results = [{'ready': [own], 'busy': [], 'failedCount': 3}] * 3
    got = fsub._wait_for_new_image(
        _wait_page(results), [], PROMPT, 30, failed_before=3,
        workspace_key='ws', output_path=str(tmp_path / 'own.png'))
    assert got and got.get('src') == own['src']


def test_wait_extends_while_own_tile_is_busy(tmp_path, monkeypatch):
    """Queued generation: a busy tile matching our prompt extends the wait past
    FLOWWEB_TIMEOUT instead of giving up (and falling into the timeout
    fallback that used to grab a sibling's finished image)."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    clock = _install_clock(monkeypatch)
    busy_own = {'src': '', 'w': 0, 'h': 0, 'label': 'lighthouse on a cliff'}
    results = [{'ready': [SIB], 'busy': [busy_own]}] * 12 \
        + [{'ready': [SIB, OWN], 'busy': []}] * 3
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 30,
            workspace_key='ws', output_path=str(tmp_path / 'own.png'))
    assert got and got['src'] == OWN['src']
    assert clock.t >= 1000 + 30 + 6, "wait must have run past the nominal timeout"


def test_timeout_with_two_unclaimed_tiles_refuses(tmp_path, monkeypatch):
    """The old fallback grabbed the newest tile on timeout — that is how
    siblings downloaded each other's image. With several unclaimed candidates
    and a sibling active, the run must fail instead."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch)
    sib2 = {'src': 'https://flow.google.com/asb/sib2', 'w': 768, 'h': 1376,
            'label': 'portrait of an old fisherman'}
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        results = [{'ready': [SIB, sib2], 'busy': []}] * 40
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 30,
            workspace_key='ws', output_path=str(tmp_path / 'o.png'))
    assert got is None
    assert not os.path.exists(fsub._tile_claims_path()), "no tile may be claimed on refusal"


def test_timeout_single_unclaimed_tile_is_accepted(tmp_path, monkeypatch):
    """A generic label must not lose the image when it is unambiguous: a lone
    unclaimed tile at timeout is still saved (old good behaviour kept)."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    _install_clock(monkeypatch)
    generic = {'src': 'https://flow.google.com/asb/gen', 'w': 768, 'h': 768,
               'label': 'generated image'}
    with mock.patch.object(fsub, '_other_workers_active', return_value=True):
        results = [{'ready': [generic], 'busy': []}] * 40
        got = fsub._wait_for_new_image(
            _wait_page(results), [], PROMPT, 30,
            workspace_key='ws', output_path=str(tmp_path / 'g.png'))
    assert got and got['src'] == generic['src']


def test_wait_sole_candidate_without_siblings_accepted_fast(tmp_path, monkeypatch):
    """No sibling holds a generation slot: the single new ready tile must be
    ours even with a score-0 label — no full-timeout wait, no fallback."""
    monkeypatch.setattr(config, 'OUTPUT_DIR', str(tmp_path))
    clock = _install_clock(monkeypatch)
    generic = {'src': 'https://flow.google.com/asb/gen', 'w': 768, 'h': 768,
               'label': 'generated image'}
    results = [{'ready': [generic], 'busy': []}] * 5
    got = fsub._wait_for_new_image(
        _wait_page(results), [], PROMPT, 60,
        workspace_key='ws', output_path=str(tmp_path / 'g.png'))
    assert got and got['src'] == generic['src']
    assert clock.t < 1000 + 30, "must be accepted long before the timeout"


# ── Wrapper argv plumbing ────────────────────────────────────────────────────

def test_wrapper_builds_expected_subprocess_command(tmp_path, monkeypatch):
    out = str(tmp_path / "shot.png")
    fake_pool = mock.MagicMock()
    fake_pool.get_worker_id.return_value = 3
    monkeypatch.setattr('core.geminiweb_pool.get_worker_id', fake_pool.get_worker_id)
    monkeypatch.setattr('core.geminiweb_pool.release_worker_id', fake_pool.release_worker_id)

    run = mock.MagicMock()
    run.return_value = mock.MagicMock(returncode=0, stdout=f"SUCCESS:{out}", stderr="")
    monkeypatch.setattr('subprocess.run', run)
    real_exists = os.path.exists
    monkeypatch.setattr('os.path.exists',
                        lambda p: True if ('worker_' in str(p) or str(p) == out) else real_exists(p))
    monkeypatch.setattr('os.path.getsize', lambda p: 1234)

    from core.flowweb_image_generator import generate_image_flowweb
    result = generate_image_flowweb(
        "a cat", out, aspect_ratio="9:16", project_title="My Proj",
        reference_image_path=["/tmp/a.png", "/tmp/b.png"],
        model="Nano Banana Pro", outputs="x2")

    assert result == out
    cmd = run.call_args.args[0]
    assert "core.flowweb_image_subprocess" in cmd
    assert "a cat" in cmd
    assert cmd[cmd.index("--aspect-ratio") + 1] == "9:16"
    assert cmd[cmd.index("--project-title") + 1] == "My Proj"
    assert cmd.count("--reference-image") == 2
    assert cmd[cmd.index("--model") + 1] == "Nano Banana Pro"
    assert cmd[cmd.index("--outputs") + 1] == "x2"
    assert any("worker_3" in c for c in cmd), "worker profile must be passed"
    fake_pool.release_worker_id.assert_called_once_with(3)
