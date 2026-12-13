"""
Sticky generation seeds: workflow seed-node discovery ([seed] tags +
heuristics) across all ComfyUI families, the shared inject_seed helper, and
seed persistence on shots.
"""
import json
import os


def test_inject_seed_input_name_fallbacks():
    """noise_seed -> seed -> value -> default, matching ComfyUI node layouts."""
    from core.workflow_loader import inject_seed

    # KSamplerAdvanced-style noise_seed
    wf = {"1": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 5}}}
    assert inject_seed(wf, "1", 77) is True
    assert wf["1"]["inputs"]["noise_seed"] == 77

    # Plain KSampler seed
    wf = {"1": {"class_type": "KSampler", "inputs": {"seed": 5}}}
    assert inject_seed(wf, "1", 8) is True
    assert wf["1"]["inputs"]["seed"] == 8

    # FLFI2V fallback input name
    wf = {"142": {"class_type": "Seed", "inputs": {"value": 3}}}
    assert inject_seed(wf, "142", 9) is True
    assert wf["142"]["inputs"]["value"] == 9

    # Node without any known seed input still receives one
    wf = {"1": {"class_type": "X", "inputs": {"other": 1}}}
    assert inject_seed(wf, "1", 2) is True
    assert wf["1"]["inputs"]["seed"] == 2

    # None seed / missing node = no-op
    wf = {"1": {"class_type": "X", "inputs": {"seed": 1}}}
    assert inject_seed(wf, "1", None) is False
    assert inject_seed(wf, "missing", 5) is False
    assert wf["1"]["inputs"]["seed"] == 1


def test_seed_node_discovered_in_every_comfyui_family():
    """[seed] tag or heuristics must resolve a seed node per workflow family."""
    import config

    # Video: explicit [seed] tag (wan22) and RandomNoise heuristic (minimax h3)
    assert config.VIDEO_WORKFLOWS["wan22_workflow"].get("seed_node_id")
    assert config.VIDEO_WORKFLOWS["minimax_h3_i2v"].get("seed_node_id")

    # Sound FX: sampler nodes carry seed inputs
    for key in ("mmaudio", "woosh_v_50s"):
        info = config.SOUNDFX_WORKFLOWS[key]
        sid = info.get("seed_node_id")
        assert sid, f"{key} has no seed_node_id"
        with open(info["workflow_path"], "r", encoding="utf-8") as f:
            wf = json.load(f)
        assert sid in wf
        assert "seed" in wf[sid].get("inputs", {})

    # Music: acestep's KSampler
    info = config.MUSIC_WORKFLOWS["acestep_t2m"]
    sid = info.get("seed_node_id")
    assert sid, "acestep_t2m has no seed_node_id"
    with open(info["workflow_path"], "r", encoding="utf-8") as f:
        wf = json.load(f)
    assert wf[sid]["class_type"] == "KSampler"

    # TTS: Drama3 keeps text + seed on the same node
    info = config.TTS_WORKFLOWS["drama3_text_to_speech"]
    assert info.get("seed_node_id") == info["text_node_id"]
    with open(info["workflow_path"], "r", encoding="utf-8") as f:
        wf = json.load(f)
    assert isinstance(wf[info["seed_node_id"]]["inputs"]["seed"], int)


def test_seed_fields_on_models():
    """Shot/Scene carry per-asset sticky seeds; requests accept a seed."""
    from web_ui.backend.models.shot import Shot, RegenerateVideoRequest, RegenerateSoundFXRequest, RegenerateMusicRequest, BatchRegenerateRequest
    from web_ui.backend.models.story import Scene, GenerateSceneNarrationRequest, BatchGenerateNarrationRequest, GenerateSceneMusicRequest

    shot = Shot(index=1, image_prompt="i", motion_prompt="m", camera="c")
    assert shot.image_seed is None
    assert shot.video_seed is None
    assert shot.soundfx_seed is None
    assert shot.music_seed is None

    scene = Scene(location="l", characters="c", action="a", emotion="e", narration="n")
    assert scene.narration_seed is None
    assert scene.music_seed is None

    assert RegenerateVideoRequest(seed=42).seed == 42
    assert RegenerateSoundFXRequest(seed=42).seed == 42
    assert RegenerateMusicRequest(seed=42).seed == 42
    assert BatchRegenerateRequest(shot_ids=["a"], seed=42).seed == 42
    assert GenerateSceneNarrationRequest(seed=7).seed == 7
    assert BatchGenerateNarrationRequest(scene_indices=[0], seed=7).seed == 7
    assert GenerateSceneMusicRequest(seed=7).seed == 7


def test_save_shots_whitelist_persists_seeds(tmp_path):
    """save_shots must keep the sticky seed fields across replans."""
    from core.project_manager import ProjectManager

    pm = ProjectManager(projects_dir=str(tmp_path))
    pid = "proj_seeds"
    os.makedirs(os.path.join(str(tmp_path), pid), exist_ok=True)

    shots = [{
        "scene_id": 0,
        "duration": 5,
        "image_prompt": "i",
        "motion_prompt": "m",
        "camera": "c",
        "image_seed": 111,
        "video_seed": 222,
        "soundfx_seed": 333,
        "music_seed": 444,
    }]
    pm.save_shots(pid, shots)

    saved = pm.get_shots(pid)[0]
    assert saved["image_seed"] == 111
    assert saved["video_seed"] == 222
    assert saved["soundfx_seed"] == 333
    assert saved["music_seed"] == 444


def test_narration_seed_flows_through_core(monkeypatch, tmp_path):
    """generate_scene_narration forwards the seed to the ComfyUI TTS path."""
    import core.narration_generator as ng

    captured = {}

    def fake_comfyui(script, output_path, workflow_name, voice, seed=None):
        captured["seed"] = seed
        return output_path

    monkeypatch.setattr(ng, "_generate_with_comfyui", fake_comfyui)

    result = ng.generate_scene_narration(
        "proj", 0, "hello", tts_method="comfyui", tts_workflow="drama3_text_to_speech",
        voice="default", seed=4242)
    assert result["status"] == "success"
    assert captured["seed"] == 4242
