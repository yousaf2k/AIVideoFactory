"""
Unit tests for prop-section parsing and story.props harvesting.

Covers:
- _prop_section_texts: numbered (<Prop 1>:) and unnumbered (<Prop>:) tags,
  legacy <Prop or VFX>, citation/inheritance suffix stripping, and
  retention_analysis lines never matching
- _prop_candidates_from_video_prompt: name/description extraction from
  numbered sections, VFX-only and quantity-led descriptions skipped
- ProjectManager.sync_story_props: a prop defined only in a numbered <Prop N>
  section is harvested into story.props WITH its description as image_prompt
  (the gpt-6-luna numbered-tag regression: bare-name fallback sheets like the
  "Ember" flame)
"""
import json
import os
import sys

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core.project_manager import (
    ProjectManager,
    _prop_candidates_from_video_prompt,
    _prop_section_texts,
)


SINGULARITY_PROMPT_NUMBERED = (
    'id="x16"\n\nsubject_definitions:\n'
    "<Subject 1>: Rin Akatsuki, wiry athletic teenager.\n"
    "<Environment>: Damaged ventilation junction.\n"
    "<Prop 1>: Glowing parcel in its weathered harness; cite <Picture 3>.\n"
    "<Prop 2>: Ember, gold-lit blunt dark-metal sword; cite <Picture 4>.\n"
    "<Prop 3>: Tiny living Fire Seed resting in a glass cradle; cite <Picture 5>.\n"
    "<VFX>: The seed's warm pulse lights the glass.\n\n"
    "summary:\n[reference generation] Rin opens the parcel.\n\n"
    "retention_analysis:\n"
    "<Prop 1> (Shot 1): fully_preserved - parcel continuity retained.\n"
    "<Prop 2> (Shot 1): fully_preserved - Ember remains lit.\n"
)

SINGULARITY_PROMPT_UNNUMBERED = (
    'id="x2"\n\nsubject_definitions:\n'
    "<Subject 1>: Mara, a courier in the rain.\n"
    "<Environment>: Rooftop district.\n"
    "<Prop>: A gandasa blade — a heavy single-edged battle-axe, wide curved steel head.\n"
    "<VFX>: Rain streaks.\n\n"
    "summary:\n[reference generation] Mara runs.\n"
)


def test_numbered_prop_tags_parsed():
    texts = _prop_section_texts(SINGULARITY_PROMPT_NUMBERED)
    assert texts == [
        "Glowing parcel in its weathered harness",
        "Ember, gold-lit blunt dark-metal sword",
        "Tiny living Fire Seed resting in a glass cradle",
    ]


def test_unnumbered_prop_tag_parsed():
    texts = _prop_section_texts(SINGULARITY_PROMPT_UNNUMBERED)
    assert texts == ["A gandasa blade — a heavy single-edged battle-axe, wide curved steel head"]


def test_legacy_prop_or_vfx_tag_parsed():
    texts = _prop_section_texts("subject_definitions:\n<Prop or VFX>: glowing oil lanterns drifting over the water")
    assert texts == ["glowing oil lanterns drifting over the water"]


def test_inherited_from_suffix_stripped():
    texts = _prop_section_texts(
        "subject_definitions:\n<Prop 1>: The parcel, appearance inherited from <Picture 3>")
    assert texts == ["The parcel"]


def test_retention_analysis_lines_never_match():
    assert _prop_section_texts(SINGULARITY_PROMPT_NUMBERED) == _prop_section_texts(
        SINGULARITY_PROMPT_NUMBERED)
    # retention lines must not leak into the harvested descriptions
    assert all("fully_preserved" not in t for t in _prop_section_texts(SINGULARITY_PROMPT_NUMBERED))


def test_empty_and_none_inputs():
    assert _prop_section_texts("") == []
    assert _prop_section_texts(None) == []


def test_candidates_from_numbered_sections():
    candidates = _prop_candidates_from_video_prompt(SINGULARITY_PROMPT_NUMBERED)
    names = [name for name, _ in candidates]
    # Name = head noun phrase of the description (stopwords dropped)
    assert names == ["Parcel Weathered Harness", "Ember", "Living Fire Seed"]
    by_name = dict(candidates)
    assert by_name["Ember"] == "Ember, gold-lit blunt dark-metal sword"


def test_candidates_skip_vfx_and_quantity_descriptions():
    vp = (
        "subject_definitions:\n"
        "<Prop 1>: Dozens of glowing oil lanterns drifting over the rooftops.\n"
        "<Prop 2>: A soft golden glow bathing the courtyard.\n"
        "<Prop 3>: A battered tin lantern with a dented cap.\n"
    )
    names = [name for name, _ in _prop_candidates_from_video_prompt(vp)]
    assert names == ["Battered Tin Lantern"]


def _make_project(tmp_path, story, shots):
    pid = "project_test"
    project_dir = tmp_path / pid
    project_dir.mkdir()
    with open(project_dir / "story.json", "w", encoding="utf-8") as f:
        json.dump(story, f)
    with open(project_dir / "shots.json", "w", encoding="utf-8") as f:
        json.dump(shots, f)
    return ProjectManager(projects_dir=str(tmp_path)), pid


def test_sync_story_props_harvests_numbered_section_with_prompt(tmp_path):
    """The numbered-<Prop N> regression: a prop defined only inside a numbered
    section must reach story.props WITH its description, so its reference
    sheet prompt is never the bare ambiguous name."""
    story = {"title": "T", "props": []}
    shots = [{
        "id": "shot_1", "index": 0, "scene_id": 0,
        "props": [],
        "video_prompt": SINGULARITY_PROMPT_NUMBERED,
    }]
    pm, pid = _make_project(tmp_path, story, shots)

    added = pm.sync_story_props(pid)
    assert added == 3

    props = pm.get_story(pid)["props"]
    by_name = {p["name"]: p for p in props}
    ember = by_name["Ember"]
    assert ember["image_prompt"] == "Ember, gold-lit blunt dark-metal sword"

    # The shot adopts the harvested names too
    shot = pm.get_shots(pid)[0]
    assert set(shot["props"]) == {"Parcel Weathered Harness", "Ember", "Living Fire Seed"}


def test_sync_story_props_merges_shot_props_into_story(tmp_path):
    story = {"title": "T", "props": [{"name": "Battered grav-board", "image_prompt": "board"}]}
    shots = [{"id": "shot_1", "index": 0, "scene_id": 0,
              "props": ["Battered grav-board", "Glowing parcel"], "video_prompt": ""}]
    pm, pid = _make_project(tmp_path, story, shots)

    added = pm.sync_story_props(pid)
    assert added == 1

    props = pm.get_story(pid)["props"]
    names = [p["name"] for p in props]
    assert names == ["Battered grav-board", "Glowing parcel"]
    # Existing prop entry (its prompt) is preserved as-is
    assert props[0]["image_prompt"] == "board"


def test_sync_story_props_is_idempotent(tmp_path):
    story = {"title": "T", "props": []}
    shots = [{"id": "shot_1", "index": 0, "scene_id": 0,
              "props": [], "video_prompt": SINGULARITY_PROMPT_NUMBERED}]
    pm, pid = _make_project(tmp_path, story, shots)

    assert pm.sync_story_props(pid) == 3
    assert pm.sync_story_props(pid) == 0
    assert len(pm.get_story(pid)["props"]) == 3
