"""
TTS workflow support: discovery from workflow/voice, default aliasing, and
the voice-injection guards that keep loader nodes intact.
"""
import json
import os


def test_tts_workflows_discover_drama3():
    """The Drama3 TTS workflow must resolve text/save nodes from its tags."""
    import config

    assert "drama3_text_to_speech" in config.TTS_WORKFLOWS
    info = config.TTS_WORKFLOWS["drama3_text_to_speech"]
    assert os.path.isfile(info["workflow_path"])

    with open(info["workflow_path"], "r", encoding="utf-8") as f:
        wf = json.load(f)

    assert info["text_node_id"] in wf
    assert wf[info["text_node_id"]]["class_type"] == "Drama3Generate"
    assert "text" in wf[info["text_node_id"]]["inputs"]
    assert info["save_node_id"] in wf
    assert wf[info["save_node_id"]]["class_type"] == "SaveAudioAdvanced"


def test_tts_default_alias_points_at_discovered_workflow():
    """Legacy default (tts_workflow.json) is missing -> alias to a discovery hit."""
    import config

    assert "default" in config.TTS_WORKFLOWS
    assert os.path.exists(config.TTS_WORKFLOWS["default"]["workflow_path"])
    assert config.TTS_WORKFLOWS["default"]["workflow_path"] == \
        config.TTS_WORKFLOWS["drama3_text_to_speech"]["workflow_path"]


def test_tts_text_injection_key_matches_workflow_node():
    """The injector must find a text-like input key on the tagged node."""
    import config

    info = config.TTS_WORKFLOWS["drama3_text_to_speech"]
    with open(info["workflow_path"], "r", encoding="utf-8") as f:
        wf = json.load(f)

    node_inputs = wf[info["text_node_id"]]["inputs"]
    supported = ("text", "string", "value", "text_input")
    assert any(k in node_inputs for k in supported), \
        f"Workflow text node has none of {supported}: {list(node_inputs)}"


def test_voice_injection_preserves_model_files():
    """Voice injection must not rewrite Drama3 loader/model/mode inputs."""
    from core.narration_generator import _inject_voice_input

    path = os.path.join(os.path.dirname(__file__), "..", "..",
                        "workflow", "voice", "drama3_text_to_speech.json")
    with open(path, "r", encoding="utf-8") as f:
        wf = json.load(f)

    _inject_voice_input(wf, "en-US-AriaNeural")

    # Loader filenames and the multi-line mode selector survive untouched
    assert wf["2"]["inputs"]["model_name"] == "drama3_int8experts_bf16.safetensors"
    assert wf["3"]["inputs"]["codec_name"] == "drama3_codec.safetensors"
    assert wf["4"]["inputs"]["speakers"] == "one take per line"
    # The text input itself is not mistaken for a voice slot
    assert "Hello there!" in wf["4"]["inputs"]["text"]


def test_voice_injection_exact_and_partial_keys():
    from core.narration_generator import _inject_voice_input

    # Exact key match wins
    wf = {"1": {"class_type": "TTS", "inputs": {"voice": "female_01", "text": "hi"}}}
    _inject_voice_input(wf, "Rachel")
    assert wf["1"]["inputs"]["voice"] == "Rachel"

    # Bare "speaker" is an exact voice key too
    wf = {"1": {"class_type": "TTS", "inputs": {"speaker": "female_01", "text": "hi"}}}
    _inject_voice_input(wf, "Rachel")
    assert wf["1"]["inputs"]["speaker"] == "Rachel"

    # Creative names fall back to a partial match when no exact key exists
    wf = {"1": {"class_type": "TTS", "inputs": {"selected_voice": "female_01", "text": "hi"}}}
    _inject_voice_input(wf, "Rachel")
    assert wf["1"]["inputs"]["selected_voice"] == "Rachel"

    # Model files are never overwritten, even under voice-ish keys
    wf = {"1": {"class_type": "TTS", "inputs": {"voice_model": "svc.pth", "text": "hi"}}}
    _inject_voice_input(wf, "Rachel")
    assert wf["1"]["inputs"]["voice_model"] == "svc.pth"

    # "default" / empty voice is a no-op (workflow keeps its baked-in voice)
    wf = {"1": {"class_type": "TTS", "inputs": {"voice": "female_01"}}}
    _inject_voice_input(wf, "default")
    _inject_voice_input(wf, "")
    assert wf["1"]["inputs"]["voice"] == "female_01"
