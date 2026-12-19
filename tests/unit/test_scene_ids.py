"""Tests for the scene_id text-label contract.

scene_id is an opaque label assigned once at story creation ('1', '2', ...
for new projects; legacy projects keep stored numbers). It is never
renumbered; joins compare values and file names derive from
scene_file_tag.
"""
import json
import os
import sys

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core.scene_ids import next_scene_id, scene_file_tag, scene_id_sort_key
from core.shot_planner import plan_shots_batch
from core.story_engine import assign_scene_ids, normalize_scene_ids


class TestSceneFileTag:
    def test_numeric_ids_zero_pad_to_three(self):
        assert scene_file_tag(0) == "000"
        assert scene_file_tag("1") == "001"
        assert scene_file_tag(12) == "012"
        assert scene_file_tag("123") == "123"

    def test_non_numeric_labels_pass_through(self):
        assert scene_file_tag("A") == "A"
        assert scene_file_tag("scene-alpha") == "scene-alpha"

    def test_none_and_whitespace(self):
        assert scene_file_tag(None) == ""
        assert scene_file_tag(" 2 ") == "002"


class TestNextSceneId:
    def test_counts_above_numeric_ids(self):
        assert next_scene_id([{"scene_id": 0}, {"scene_id": 1}]) == "2"
        assert next_scene_id([{"scene_id": "14"}]) == "15"
        assert next_scene_id([]) == "1"

    def test_ignores_non_numeric_labels(self):
        assert next_scene_id([{"scene_id": "A"}, {"scene_id": 3}]) == "4"
        assert next_scene_id([{"scene_id": None}]) == "1"

    def test_skips_non_dict_entries(self):
        assert next_scene_id([{"scene_id": 2}, "junk", None]) == "3"


class TestSceneIdSortKey:
    def test_numeric_before_labels(self):
        key = scene_id_sort_key
        assert key(3) < key("A")
        assert key("10") < key("A")
        assert key(2) < key(10)  # numeric order, not lexicographic


class TestAssignSceneIds:
    def test_new_stories_get_one_based_string_labels(self):
        story = {"scenes": [{"location": "a"}, {"location": "b"}, {"location": "c"}]}
        assign_scene_ids(story)
        assert [s["scene_id"] for s in story["scenes"]] == ["1", "2", "3"]

    def test_safe_on_degenerate_input(self):
        assert assign_scene_ids({}) == {}
        assert assign_scene_ids("not a dict") == "not a dict"


class TestLegacyProjectsKeepWorking:
    def test_background_tag_of_legacy_zero_based_id(self):
        """Legacy scene_id 0 must still resolve to background_000 files."""
        assert scene_file_tag(0) == "000"

    def test_new_project_background_tag(self):
        """New scene_id '1' derives background_001."""
        assert scene_file_tag("1") == "001"


_VALID_PROMPT = (
    "For the target video, at 0.00 seconds into the target video, "
    "<Picture 1> (from [Shot 1]) is fully referenced.\n\n"
    "integrated_multimodal_description: [Shot 1] A medium shot.\n\n"
    "overall_soundscape: Quiet.\n\n"
    "non_diegetic_music: N/A"
)


def _labelled_shot(scene_id, index=1):
    return {
        "scene_id": scene_id,
        "duration": 5,
        "image_prompt": "a boxer",
        "motion_prompt": "jab",
        "video_prompt": _VALID_PROMPT,
        "soundfx_prompt": "",
        "camera": "static",
        "index": index,
    }


class TestLabelPreservationThroughPlanning:
    def _plan_with_echoing_provider(self, monkeypatch, echoed_id):
        class EchoingProvider:
            def ask(self, prompt, response_format=None):
                return json.dumps([_labelled_shot(echoed_id, i + 1) for i in range(3)])

        monkeypatch.setattr("core.shot_planner.get_provider", lambda: EchoingProvider())

    def test_batch_plan_preserves_stored_string_label(self, monkeypatch):
        """plan_shots must NOT renumber stored labels — a batch whose scene
        carries '7' comes back with shots labeled '7'."""
        self._plan_with_echoing_provider(monkeypatch, "x")
        scenes_batch = [{"scene_id": "7", "location": "l", "action": "a", "scene_duration": 15}]
        shots = plan_shots_batch(scenes_batch=scenes_batch, batch_num=1, total_batches=1,
                                 max_shots_instruction="Generate 3 shots.", shots_director="default")
        assert len(shots) == 3
        assert all(s["scene_id"] == "7" for s in shots)

    def test_batch_plan_preserves_legacy_number_label(self, monkeypatch):
        """Legacy int ids (0-based projects) flow through unchanged."""
        self._plan_with_echoing_provider(monkeypatch, "x")
        scenes_batch = [{"scene_id": 2, "location": "l", "action": "a", "scene_duration": 15}]
        shots = plan_shots_batch(scenes_batch=scenes_batch, batch_num=1, total_batches=1,
                                 max_shots_instruction="Generate 3 shots.", shots_director="default")
        assert all(s["scene_id"] == 2 for s in shots)


class TestNarrationTagNaming:
    def test_narration_file_uses_scene_label_tag(self, monkeypatch, tmp_path):
        """scene_id '1' writes narration/scene_001_001.wav; legacy id 0
        writes scene_000_001.wav (raw tag, no +1 shift)."""
        import core.narration_generator as ng

        projects_dir = str(tmp_path / "projects")
        narration_dir = os.path.join(projects_dir, "p1")
        os.makedirs(narration_dir, exist_ok=True)

        class StubPM:
            def get_project_dir(self, project_id):
                return narration_dir

        import core.project_manager as pm_mod
        monkeypatch.setattr(pm_mod, "ProjectManager", lambda: StubPM())
        monkeypatch.setattr(ng, "generate_narration_audio", lambda text, path, **kw: path)

        result = ng.generate_scene_narration("p1", "1", "hello")
        assert result["status"] == "success"
        assert result["rel_path"].replace("\\", "/").endswith("narration/scene_001_001.wav")

        result = ng.generate_scene_narration("p1", 0, "hello")
        assert result["rel_path"].replace("\\", "/").endswith("narration/scene_000_001.wav")
