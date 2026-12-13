"""
Unit tests for whole-story context injection during shot planning.

Covers:
- build_props_block (exact prop names/descriptions, empty inputs)
- build_characters_block (personality alongside voice and appearance)
- build_story_context_block (story metadata, master_script, read-only full
  scene outline marking [TARGET] vs [context only], no duplicate outline in
  full single-batch mode, dialogue fallback when master_script is absent)
- plan_shots end-to-end across batched (parallel & sequential), single-batch,
  and per-scene (target_scene_ids) planning, plus dialogue-rewrite context
- GenerationService.replan_shots per-scene path passing full story + target_scene_ids
"""
import asyncio
import copy
import json
import os
import sys
import threading

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import core.shot_planner as shot_planner
from core.shot_planner import (
    build_characters_block,
    build_props_block,
    build_story_context_block,
    extract_scene_durations,
    plan_shots,
)


VALID_VIDEO_PROMPT = (
    "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
    "integrated_multimodal_description: [Shot 1] Live-action, cinematic, a medium shot frames Mara in the rain.\n\n"
    "overall_soundscape: Rain and distant thunder.\n\n"
    "non_diegetic_music: N/A"
)


def _valid_shot(scene_id=0, video_prompt=VALID_VIDEO_PROMPT, duration=10):
    return {
        "scene_id": scene_id,
        "characters": ["Mara"],
        "props": ["Brass Compass"],
        "duration": duration,
        "image_prompt": "Mara holding a brass compass in the rain",
        "motion_prompt": "She raises the compass slowly",
        "video_prompt": video_prompt,
        "soundfx_prompt": "rain pattering",
        "music_prompt": "soft cello drone",
        "camera": "dolly",
    }


def _sample_story():
    return {
        "title": "The Brass Compass",
        "style": "Gritty 35mm neo-noir thriller, wet neon reflections",
        "description": "A disgraced cartographer follows a stolen compass through a flooded city to uncover a sunken vault.",
        "total_duration": 45,
        "aspect_ratio": "16:9",
        "master_script": (
            'NARRATOR: The storm never really left Harbor Nine.\n'
            'MARA (guarded): "It points to salt, not north."\n'
            'VEY (amused): "Then we are already standing over it."\n'
        ),
        "characters": [
            {
                "name": "Mara",
                "image_prompt": "Weathered woman in her 30s with dark wet hair",
                "attire": "oilskin trench coat",
                "voice_type": "low, steady contralto voice",
                "personality": "cautious and sharp-eyed",
            },
            {
                "name": "Vey",
                "image_prompt": "Lean man with silver spectacles",
                "voice_type": "dry, measured baritone voice",
            },
        ],
        "props": [
            {
                "name": "Brass Compass",
                "description": "Tarnished nautical compass with a cracked emerald needle",
                "image_prompt": "Macro studio sheet of a tarnished nautical brass compass with cracked emerald needle",
            },
            {
                "name": "Vault Key",
                "description": "Heavy iron key etched with wave marks",
            },
        ],
        "scenes": [
            {
                "scene_id": 0,
                "scene_name": "Harbor Arrival",
                "location": "Flooded pier at midnight",
                "characters": "Mara",
                "action": "Mara steps off the ferry and checks the Brass Compass under a flickering dock lamp.",
                "emotion": "brooding anticipation",
                "narration": "The storm never really left Harbor Nine.",
                "scene_duration": 15,
            },
            {
                "scene_id": 1,
                "scene_name": "The Exchange",
                "location": "Empty boathouse",
                "characters": "Mara, Vey",
                "action": "Mara confronts Vey beside a hanging lantern and opens the compass.",
                "emotion": "razor-thin tension",
                "narration": "",
                "dialogue": [
                    {"speaker": "Mara", "line": "It points to salt, not north.", "delivery": "guarded"},
                    {"speaker": "Vey", "line": "Then we are already standing over it.", "delivery": "amused"},
                ],
                "scene_duration": 15,
            },
            {
                "scene_id": 2,
                "scene_name": "Sunken Vault",
                "location": "Submerged stone stairwell",
                "characters": "Mara, Vey",
                "action": "Water rushes down the steps as Mara turns the Vault Key in the rusted lock.",
                "emotion": "urgent triumph",
                "narration": "Beneath the tide, the iron seal finally gave way.",
                "scene_duration": 15,
            },
        ],
    }


class RecordingProvider:
    def __init__(self, responder):
        self._responder = responder
        self.prompts = []
        self._lock = threading.Lock()

    def ask(self, prompt, response_format=None):
        with self._lock:
            self.prompts.append(prompt)
            idx = len(self.prompts) - 1
        return self._responder(prompt, idx)


class TestBuildPropsBlock:
    def test_lists_names_descriptions_and_prompts(self):
        block = build_props_block([
            {"name": "Brass Compass", "description": "Tarnished compass",
             "image_prompt": "Macro view of tarnished brass compass"},
            {"name": "Vault Key", "description": "Heavy iron key"},
            {"name": "Lantern", "description": "Rusty oil lantern",
             "image_prompt": "rusty oil lantern"},  # duplicate substring skipped
            {"name": "Bare Prop"},
            {"name": ""},
            "not-a-dict",
        ])
        assert "STORY PROPS" in block
        assert "- Brass Compass: Tarnished compass — Macro view of tarnished brass compass" in block
        assert "- Vault Key: Heavy iron key" in block
        assert "- Lantern: Rusty oil lantern\n" in block
        assert "- Bare Prop\n" in block

    def test_empty_when_no_props(self):
        assert build_props_block([]) == ""
        assert build_props_block(None) == ""
        assert build_props_block([{"description": "no name"}]) == ""


class TestBuildCharactersBlockPersonality:
    def test_includes_personality_after_voice(self):
        block = build_characters_block([
            {
                "name": "Mara",
                "image_prompt": "Weathered woman",
                "voice_type": "low contralto",
                "personality": "cautious and sharp-eyed",
            }
        ])
        assert "- Mara: Weathered woman\n  voice: low contralto\n  personality: cautious and sharp-eyed" in block


class TestBuildStoryContextBlock:
    def test_subset_includes_metadata_master_script_and_marked_outline(self):
        story = _sample_story()
        block = build_story_context_block(
            story, all_scenes=story["scenes"], target_scene_ids=[1]
        )

        assert "FULL STORY CONTEXT (REFERENCE ONLY" in block
        assert "Title: The Brass Compass" in block
        assert "Visual Style: Gritty 35mm neo-noir thriller, wet neon reflections" in block
        assert "Synopsis: A disgraced cartographer follows a stolen compass" in block
        assert "Total Video Duration: ~45s" in block
        assert "Aspect Ratio: 16:9" in block
        assert "MASTER SCRIPT" in block
        assert "The storm never really left Harbor Nine." in block

        assert "FULL SCENE OUTLINE (3 scenes total" in block
        assert "Scene 0 (Harbor Arrival) [~15s] [context only]" in block
        assert "Scene 1 (The Exchange) [~15s] [TARGET — GENERATE SHOTS FOR THIS SCENE]" in block
        assert "Scene 2 (Sunken Vault) [~15s] [context only]" in block
        assert "Flooded pier at midnight" in block
        assert "Submerged stone stairwell" in block
        # Master script already carries dialogue, so outline shouldn't duplicate it
        assert "Dialogue (other scene" not in block

    def test_full_single_batch_skips_redundant_outline(self):
        story = _sample_story()
        block = build_story_context_block(
            story, all_scenes=story["scenes"], target_scene_ids=[0, 1, 2]
        )
        assert "Title: The Brass Compass" in block
        assert "MASTER SCRIPT" in block
        assert "FULL SCENE OUTLINE" not in block

    def test_without_master_script_outline_carries_other_scene_dialogue(self):
        story = _sample_story()
        story.pop("master_script")
        block = build_story_context_block(
            story, all_scenes=story["scenes"], target_scene_ids=[2]
        )
        assert "MASTER SCRIPT" not in block
        assert "FULL SCENE OUTLINE" in block
        assert 'Dialogue (other scene, do NOT speak in target): Mara: "It points to salt, not north."' in block

    def test_bare_single_scene_list_returns_empty(self):
        scenes = [{"scene_id": 0, "location": "Alley", "action": "Walks."}]
        assert build_story_context_block(scenes, all_scenes=scenes, target_scene_ids=[0]) == ""

    def test_bare_multi_scene_list_subset_still_gets_outline(self):
        scenes = [
            {"scene_id": 0, "location": "Alley", "action": "Starts."},
            {"scene_id": 1, "location": "Rooftop", "action": "Ends."},
        ]
        block = build_story_context_block(scenes, all_scenes=scenes, target_scene_ids=[1])
        assert "FULL SCENE OUTLINE (2 scenes total" in block
        assert "Scene 0 [context only]" in block
        assert "Scene 1 [TARGET — GENERATE SHOTS FOR THIS SCENE]" in block

    def test_include_master_script_false_omits_script(self):
        story = _sample_story()
        block = build_story_context_block(
            story, all_scenes=story["scenes"], target_scene_ids=None,
            include_master_script=False,
        )
        assert "Title: The Brass Compass" in block
        assert "MASTER SCRIPT" not in block
        assert "FULL SCENE OUTLINE" not in block


class TestPlanShotsStoryContext:
    @pytest.mark.parametrize("local", [False, True])
    def test_batched_planning_gives_every_batch_full_story_context(self, monkeypatch, local):
        story = _sample_story()
        # Keep scene 1 dialogue-free here so no extra rewrite calls trigger
        story["scenes"][1].pop("dialogue")

        def responder(prompt, _idx):
            # Infer which scene is the target batch from the prompt
            for sid in (0, 1, 2):
                if f"Scene {sid} (" in prompt and "[TARGET — GENERATE SHOTS FOR THIS SCENE]" in prompt:
                    if f"Scene {sid}: ~15s total" in prompt:
                        return json.dumps([_valid_shot(scene_id=sid, duration=15)])
            return json.dumps([_valid_shot(scene_id=0, duration=15)])

        provider = RecordingProvider(responder)
        monkeypatch.setattr(shot_planner, "get_provider", lambda: provider)
        monkeypatch.setattr(shot_planner, "is_local_provider", lambda: local)
        monkeypatch.setattr(
            shot_planner, "get_llm_tuning",
            lambda _p=None: {"max_tokens": 16384, "shot_batch_size": 1, "parallel_threads": 3},
        )

        shots = plan_shots(json.dumps(story), shots_director="default")

        assert len(provider.prompts) == 3
        assert [s["scene_id"] for s in shots] == [0, 1, 2]

        # Every batch must see full story metadata, master script, characters, props, and all 3 scenes
        for prompt in provider.prompts:
            assert "Title: The Brass Compass" in prompt
            assert "Visual Style: Gritty 35mm neo-noir thriller" in prompt
            assert "Synopsis: A disgraced cartographer" in prompt
            assert "MASTER SCRIPT" in prompt
            assert "STORY CHARACTERS" in prompt
            assert "personality: cautious and sharp-eyed" in prompt
            assert "STORY PROPS" in prompt
            assert "- Brass Compass:" in prompt
            assert "- Vault Key:" in prompt
            assert "FULL SCENE OUTLINE (3 scenes total" in prompt
            assert "Flooded pier at midnight" in prompt
            assert "Empty boathouse" in prompt
            assert "Submerged stone stairwell" in prompt
            # Exactly one scene is marked [TARGET] per batch
            assert prompt.count("[TARGET — GENERATE SHOTS FOR THIS SCENE]") == 1
            assert prompt.count("[context only]") == 2

        # Verify each batch targeted a distinct scene (0, 1, 2)
        targeted = set()
        for prompt in provider.prompts:
            for sid in (0, 1, 2):
                if f"Scene {sid} (" in prompt and f"Scene {sid} ({story['scenes'][sid]['scene_name']}) [~15s] [TARGET" in prompt:
                    targeted.add(sid)
        assert targeted == {0, 1, 2}

    def test_single_batch_includes_story_metadata_script_and_props(self, monkeypatch):
        story = _sample_story()
        story["scenes"][1].pop("dialogue")
        provider = RecordingProvider(lambda _p, _i: json.dumps([
            _valid_shot(scene_id=0, duration=15),
            _valid_shot(scene_id=1, duration=15),
            _valid_shot(scene_id=2, duration=15),
        ]))
        monkeypatch.setattr(shot_planner, "get_provider", lambda: provider)
        monkeypatch.setattr(
            shot_planner, "get_llm_tuning",
            lambda _p=None: {"max_tokens": 16384, "shot_batch_size": 10, "parallel_threads": 3},
        )

        shots = plan_shots(json.dumps(story), shots_director="default")

        assert len(provider.prompts) == 1
        prompt = provider.prompts[0]
        assert "Title: The Brass Compass" in prompt
        assert "MASTER SCRIPT" in prompt
        assert "STORY PROPS" in prompt
        assert "- Brass Compass:" in prompt
        assert "FULL SCENE OUTLINE" not in prompt  # all scenes are already in TARGET SCENES JSON
        assert len(shots) == 3

    def test_target_scene_ids_plans_one_scene_with_full_story_context(self, monkeypatch):
        story = _sample_story()
        story["scenes"][1].pop("dialogue")
        # Even if LLM echoes scene_id 0, repair pins it to the targeted scene (1)
        provider = RecordingProvider(lambda _p, _i: json.dumps([
            _valid_shot(scene_id=0, duration=8),
            _valid_shot(scene_id=0, duration=7),
        ]))
        monkeypatch.setattr(shot_planner, "get_provider", lambda: provider)
        monkeypatch.setattr(
            shot_planner, "get_llm_tuning",
            lambda _p=None: {"max_tokens": 16384, "shot_batch_size": 1, "parallel_threads": 3},
        )

        shots = plan_shots(json.dumps(story), shots_director="default", target_scene_ids=[1])

        assert len(provider.prompts) == 1
        assert [s["scene_id"] for s in shots] == [1, 1]

        prompt = provider.prompts[0]
        assert "Title: The Brass Compass" in prompt
        assert "MASTER SCRIPT" in prompt
        assert "STORY PROPS" in prompt
        assert "FULL SCENE OUTLINE (3 scenes total" in prompt
        assert "Scene 0 (Harbor Arrival) [~15s] [context only]" in prompt
        assert "Scene 1 (The Exchange) [~15s] [TARGET — GENERATE SHOTS FOR THIS SCENE]" in prompt
        assert "Scene 2 (Sunken Vault) [~15s] [context only]" in prompt
        # Budget refers to the real scene index (1), not 0
        assert "Scene 1: ~15s total" in prompt
        assert "Scene 0: ~15s total" not in prompt
        # Target JSON contains only Scene 1
        target_section = prompt.split("TARGET SCENES (generate shots ONLY for these 1 scene(s)):", 1)[1]
        assert '"Empty boathouse"' in target_section
        assert '"Flooded pier at midnight"' not in target_section
        assert '"Submerged stone stairwell"' not in target_section

    def test_target_scene_ids_missing_raises(self):
        story = _sample_story()
        with pytest.raises(ValueError, match="not found"):
            plan_shots(json.dumps(story), target_scene_ids=[99])

    def test_extract_scene_durations_uses_explicit_scene_id(self):
        scenes = [{"scene_id": 2, "scene_duration": 22}]
        assert extract_scene_durations(scenes) == [(2, 22.0)]

    def test_dialogue_rewrite_gets_story_header_and_props_without_master_script(self, monkeypatch):
        story = _sample_story()
        # First call (plan for scene 1) drops both scripted dialogue lines;
        # second call (dialogue rewrite) puts them in.
        fixed_prompt = (
            "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
            'integrated_multimodal_description: [Shot 1] Mara (S1) speaks with a low, steady contralto voice: '
            '<d>[English] It points to salt, not north.</d> Vey (S2) replies with a dry, measured baritone voice: '
            '<d>[English] Then we are already standing over it.</d>\n\n'
            "overall_soundscape: Rain on the roof.\n\n"
            "non_diegetic_music: N/A"
        )
        responses = [
            json.dumps([_valid_shot(scene_id=1, duration=15)]),
            json.dumps([_valid_shot(scene_id=1, video_prompt=fixed_prompt, duration=15)]),
        ]
        provider = RecordingProvider(lambda _p, idx: responses[idx])
        monkeypatch.setattr(shot_planner, "get_provider", lambda: provider)

        shots = plan_shots(json.dumps(story), shots_director="default", target_scene_ids=[1])

        assert len(provider.prompts) == 2
        rewrite_prompt = provider.prompts[1]
        assert "Title: The Brass Compass" in rewrite_prompt
        assert "STORY PROPS" in rewrite_prompt
        assert "- Brass Compass:" in rewrite_prompt
        # Rewrite prompt intentionally omits master_script so lines from other scenes don't leak in
        assert "MASTER SCRIPT" not in rewrite_prompt
        assert "It points to salt, not north." in shots[0]["video_prompt"]

    def test_standalone_r2v_base_director_receives_context_once(self, monkeypatch):
        """r2v projects resolve 'default' to base/base_shots_r2v_singularity,
        which has no explicit {USER_INPUT} placeholder; format_prompt appends
        ## Input cleanly once rather than duplicating or dropping it."""
        story = _sample_story()
        story["scenes"][1].pop("dialogue")
        r2v_video_prompt = (
            "subject_definitions:\n<Subject 1> in <Picture 1> is Mara.\n\n"
            "summary:\nMara checks the compass.\n\n"
            "retention_analysis:\nKeep Mara consistent with <Picture 1>.\n\n"
            "detailed_description:\n[Shot 1] Mara raises the brass compass.\n\n"
            "overall_soundscape:\nRain.\n\n"
            "non_diegetic_music:\nN/A"
        )
        provider = RecordingProvider(lambda _p, _i: json.dumps([
            _valid_shot(scene_id=1, video_prompt=r2v_video_prompt, duration=15),
        ]))
        monkeypatch.setattr(shot_planner, "get_provider", lambda: provider)

        plan_shots(
            json.dumps(story),
            shots_director="base/base_shots_r2v_singularity",
            video_generation_type="r2v",
            r2v_mode="singularity",
            target_scene_ids=[1],
        )

        assert len(provider.prompts) == 1
        prompt = provider.prompts[0]
        assert prompt.count("FULL STORY CONTEXT (REFERENCE ONLY") == 1
        assert prompt.count("## Input\n") == 1
        assert "Title: The Brass Compass" in prompt
        assert "STORY PROPS" in prompt
        assert "FULL SCENE OUTLINE (3 scenes total" in prompt



class TestGenerationServicePerSceneReplanContext:
    def test_replan_single_scene_passes_full_story_and_target_scene_ids(self, tmp_path, monkeypatch):
        from web_ui.backend.services.generation_service import GenerationService
        import web_ui.backend.services.generation_service as gen_mod

        story = _sample_story()
        story_path = tmp_path / "story.json"
        story_path.write_text(json.dumps(story), encoding="utf-8")

        existing_shots = [
            {"id": "s0", "index": 0, "scene_id": 0, "image_prompt": "keep0"},
            {"id": "s1", "index": 1, "scene_id": 1, "image_prompt": "replace1"},
            {"id": "s2", "index": 2, "scene_id": 2, "image_prompt": "keep2"},
        ]
        saved = {}

        class FakePM:
            def get_project_dir(self, _pid):
                return str(tmp_path)

            def get_project(self, _pid):
                return {"project_type": 3, "video_generation_type": "i2v"}

            def get_shots(self, _pid):
                return copy.deepcopy(existing_shots)

            def save_shots(self, _pid, shots):
                saved["shots"] = shots

            def sync_story_props(self, _pid):
                return 0

            def sync_character_asset_refs(self, _pid):
                return 0

        captured = {}

        def fake_plan_shots(scene_graph, **kwargs):
            captured["scene_graph"] = json.loads(scene_graph)
            captured["kwargs"] = kwargs
            return [{"id": "new1", "index": 1, "scene_id": 1, "image_prompt": "fresh1"}]

        monkeypatch.setattr(gen_mod, "plan_shots", fake_plan_shots)

        svc = GenerationService.__new__(GenerationService)
        svc.project_manager = FakePM()

        result = asyncio.run(svc.replan_shots("proj1", scene_id=1))

        # Full story with all 3 scenes was passed to plan_shots, targeted at scene 1
        assert len(captured["scene_graph"]["scenes"]) == 3
        assert captured["scene_graph"]["title"] == "The Brass Compass"
        assert captured["kwargs"]["target_scene_ids"] == [1]

        # Splice preserved scenes 0 and 2 and replaced scene 1 in place
        assert [s["image_prompt"] for s in result] == ["keep0", "fresh1", "keep2"]
        assert [s["scene_id"] for s in saved["shots"]] == [0, 1, 2]
