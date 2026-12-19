"""
Per-workflow Steps overrides: steps-node detection (literal two-stage graphs,
link/switch tracing, [steps] tags), inject_steps with proportional stage-split
rescaling, the saved-override file, and apply_saved_steps at generation sites.
"""
import copy
import json


def _minimax_style_workflow():
    """BasicScheduler.steps fed through a lightning-LoRA switch, like the
    MiniMax H3 files: on_false -> 20 steps (normal), on_true -> 8 (lightning)."""
    return {
        "sched": {"class_type": "BasicScheduler", "inputs": {"steps": ["switch", 0], "denoise": 1}},
        "switch": {"class_type": "ComfySwitchNode",
                   "inputs": {"switch": ["bool", 0], "on_false": ["int20", 0], "on_true": ["int8", 0]}},
        "bool": {"class_type": "PrimitiveBoolean", "inputs": {"value": False}},
        "int20": {"class_type": "PrimitiveInt", "inputs": {"value": 20}},
        "int8": {"class_type": "PrimitiveInt", "inputs": {"value": 8}},
    }


def test_detect_literal_two_stage():
    """Both stages of a Wan 2.2-style split graph carry literal steps values."""
    from core.workflow_loader import detect_steps_nodes

    wf = {
        "86": {"class_type": "KSamplerAdvanced",
               "inputs": {"steps": 4, "start_at_step": 0, "end_at_step": 2},
               "_meta": {"title": "KSampler (Advanced)"}},
        "85": {"class_type": "KSamplerAdvanced",
               "inputs": {"steps": 4, "start_at_step": 2, "end_at_step": 4},
               "_meta": {"title": "[seed] KSampler (Advanced)"}},
    }
    targets = detect_steps_nodes(wf)
    assert [t["node_id"] for t in targets] == ["86", "85"]
    assert all(t["input_key"] == "steps" and t["default"] == 4 for t in targets)


def test_detect_traces_link_through_switch():
    """A linked steps input resolves through the switch to the primitive of
    the branch the baked-in control selects (lightning off -> on_false ->
    20; the lightning branch's 8-step value stays untouched)."""
    from core.workflow_loader import detect_steps_nodes

    targets = detect_steps_nodes(_minimax_style_workflow())
    assert len(targets) == 1
    assert targets[0]["node_id"] == "sched"
    assert targets[0]["write_node_id"] == "int20"
    assert targets[0]["input_key"] == "value"
    assert targets[0]["default"] == 20


def test_detect_follows_enabled_lightning_branch():
    """Lightning enabled (the shipped _4s/_8s minimax files): the switch
    control is a link to a PrimitiveBoolean with value True, so the on_true
    primitive (4 steps) is the workflow's real default and write target."""
    from core.workflow_loader import detect_steps_nodes

    wf = _minimax_style_workflow()
    wf["bool"]["inputs"]["value"] = True
    targets = detect_steps_nodes(wf)
    assert len(targets) == 1
    assert targets[0]["write_node_id"] == "int8"
    assert targets[0]["default"] == 8

    # An unresolvable switch control (linked to something without a value)
    # keeps the non-lightning default instead of guessing
    wf2 = _minimax_style_workflow()
    wf2["bool"]["inputs"].pop("value")
    assert detect_steps_nodes(wf2)[0]["default"] == 20


def test_detect_steps_tag_wins():
    """A [steps] title tag marks the node even without a sampler class."""
    from core.workflow_loader import detect_steps_nodes

    wf = {
        "ks": {"class_type": "KSampler", "inputs": {"steps": 10}},
        "prim": {"class_type": "PrimitiveInt", "inputs": {"value": 6},
                 "_meta": {"title": "[steps] Int"}},
    }
    targets = detect_steps_nodes(wf)
    assert len(targets) == 1
    assert targets[0]["write_node_id"] == "prim"
    assert targets[0]["input_key"] == "value"
    assert targets[0]["default"] == 6


def test_no_steps_without_literal_values():
    """UI-format normalization drops widget literals — nothing overridable."""
    from core.workflow_loader import detect_steps_nodes

    wf = {"1": {"class_type": "KSampler", "_meta": {"title": "KSampler"}, "inputs": {}}}
    assert detect_steps_nodes(wf) == []
    assert detect_steps_nodes({}) == []


def test_inject_steps_two_stage_rescale():
    """The stage split scales with the new total so both stages keep covering
    the full schedule (0-2/2-4 of 4 becomes 0-4/4-8 of 8)."""
    from core.workflow_loader import detect_steps_nodes, inject_steps

    wf = {
        "86": {"class_type": "KSamplerAdvanced",
               "inputs": {"steps": 4, "start_at_step": 0, "end_at_step": 2}},
        "85": {"class_type": "KSamplerAdvanced",
               "inputs": {"steps": 4, "start_at_step": 2, "end_at_step": 4}},
    }
    targets = detect_steps_nodes(wf)
    assert inject_steps(wf, targets, 8) is True
    assert wf["86"]["inputs"] == {"steps": 8, "start_at_step": 0, "end_at_step": 4}
    assert wf["85"]["inputs"] == {"steps": 8, "start_at_step": 4, "end_at_step": 8}

    # Same value: writes but no rescale drift
    wf2 = copy.deepcopy(wf)
    assert inject_steps(wf2, targets, 8) is True
    assert wf2["85"]["inputs"]["start_at_step"] == 4


def test_inject_steps_write_through_link():
    """Linked steps write into the feeding primitive; None is a no-op."""
    from core.workflow_loader import detect_steps_nodes, inject_steps

    wf = _minimax_style_workflow()
    targets = detect_steps_nodes(wf)
    assert inject_steps(wf, targets, 30) is True
    assert wf["int20"]["inputs"]["value"] == 30
    assert wf["int8"]["inputs"]["value"] == 8
    assert wf["sched"]["inputs"]["steps"] == ["switch", 0]  # link untouched

    assert inject_steps(copy.deepcopy(wf), targets, None) is False


def test_inject_steps_missing_node_is_noop():
    from core.workflow_loader import inject_steps

    targets = [{"node_id": "1", "write_node_id": "gone", "input_key": "steps", "default": 4}]
    wf = {"1": {"class_type": "KSampler", "inputs": {"steps": 4}}}
    assert inject_steps(wf, targets, 8) is False
    assert wf["1"]["inputs"]["steps"] == 4


def test_saved_steps_roundtrip(monkeypatch, tmp_path):
    """workflow_steps.json stores one override per category/workflow."""
    import core.workflow_steps as ws

    monkeypatch.setattr(ws, "steps_file_path", lambda: str(tmp_path / "workflow_steps.json"))

    assert ws.get_saved_steps("video", "wan22_workflow") is None
    assert ws.set_saved_steps("video", "wan22_workflow", 8) == 8
    assert ws.get_saved_steps("video", "wan22_workflow") == 8

    # Values are clamped to a usable range
    assert ws.set_saved_steps("video", "wan22_workflow", 0) == 1
    assert ws.set_saved_steps("video", "wan22_workflow", 500) == 200

    # None clears the override; categories stay isolated
    assert ws.set_saved_steps("video", "wan22_workflow", None) is None
    assert ws.get_saved_steps("video", "wan22_workflow") is None
    ws.set_saved_steps("image", "flux", 10)
    assert ws.get_saved_steps("image", "flux") == 10
    assert ws.get_saved_steps("video", "wan22_workflow") is None


def test_apply_saved_steps(monkeypatch, tmp_path):
    """apply_saved_steps injects only when an override is stored."""
    import core.workflow_steps as ws

    monkeypatch.setattr(ws, "steps_file_path", lambda: str(tmp_path / "workflow_steps.json"))

    wf = {"1": {"class_type": "KSampler", "inputs": {"steps": 4}}}
    cfg = {"steps_targets": [{"node_id": "1", "write_node_id": "1", "input_key": "steps", "default": 4}]}

    # No saved entry = untouched (the workflow's baked-in steps run)
    assert ws.apply_saved_steps(wf, cfg, "video", "wan22_workflow") is False
    assert wf["1"]["inputs"]["steps"] == 4

    ws.set_saved_steps("video", "wan22_workflow", 12)
    assert ws.apply_saved_steps(wf, cfg, "video", "wan22_workflow") is True
    assert wf["1"]["inputs"]["steps"] == 12

    # A saved value with no discoverable steps node only warns
    ws.set_saved_steps("video", "wan22_workflow", 5)
    assert ws.apply_saved_steps(copy.deepcopy(wf), {}, "video", "wan22_workflow") is False


def test_discovery_records_steps_for_registries():
    """Every ComfyUI family with steps nodes exposes targets + a default."""
    import config

    for key in ("wan22_workflow", "minimax_h3_r2v", "minimax_h3_i2v"):
        info = config.VIDEO_WORKFLOWS[key]
        assert info.get("steps_targets"), f"{key} has no steps targets"
        assert isinstance(info.get("steps_default"), int)

    # Two-stage Wan: both sampler nodes are targets
    assert len(config.VIDEO_WORKFLOWS["wan22_workflow"]["steps_targets"]) == 2

    # MiniMax traces through the lightning switch to the primitive of the
    # branch each workflow actually runs (lightning off -> 20, the shipped
    # _4s/_8s files have lightning enabled -> 4/8)
    target = config.VIDEO_WORKFLOWS["minimax_h3_r2v"]["steps_targets"][0]
    assert target["input_key"] == "value"
    assert target["default"] == 20
    assert config.VIDEO_WORKFLOWS["minimax_h3_r2v_4s"]["steps_default"] == 4
    assert config.VIDEO_WORKFLOWS["minimax_h3_i2v_8s"]["steps_default"] == 8
    assert config.VIDEO_WORKFLOWS["minimax_h3_r2v_anyflow_4s"]["steps_default"] == 4

    # Image / music / soundfx registries carry steps as well
    assert config.IMAGE_WORKFLOWS["krea2_reference"].get("steps_default") == 20
    assert config.MUSIC_WORKFLOWS["acestep_t2m"].get("steps_default")
    assert config.SOUNDFX_WORKFLOWS["mmaudio"].get("steps_default")


def test_real_wan22_workflow_injects_two_stages():
    """End-to-end on the shipped default workflow file."""
    import config
    from core.workflow_loader import inject_steps

    info = config.VIDEO_WORKFLOWS["wan22_workflow"]
    with open(info["workflow_path"], "r", encoding="utf-8") as f:
        wf = json.load(f)
    before = {nid: dict(wf[t["node_id"]]["inputs"]) for t in info["steps_targets"] for nid in (t["node_id"],)}

    assert inject_steps(wf, info["steps_targets"], 8) is True
    for target in info["steps_targets"]:
        inputs = wf[target["node_id"]]["inputs"]
        assert inputs["steps"] == 8
        # Stage split scales proportionally from the original
        ratio = 8 / before[target["node_id"]]["steps"]
        assert inputs["start_at_step"] == round(before[target["node_id"]]["start_at_step"] * ratio)
        assert inputs["end_at_step"] == round(before[target["node_id"]]["end_at_step"] * ratio)
