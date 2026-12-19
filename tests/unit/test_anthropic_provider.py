"""
AnthropicProvider (native /v1/messages): request body shape, SSE parsing,
text-block extraction, thinking dispatch via the anthropic wire format, and
the get_provider("anthropic") registry wiring.
"""
import logging
from types import SimpleNamespace

import pytest

import core.llm_engine as lle
from core import model_registry
from core.llm_engine import AnthropicProvider, get_provider


@pytest.fixture
def real_registry():
    model_registry.load_models_config(force=True)
    yield
    model_registry.load_models_config(force=True)


def _shim(**overrides):
    import config
    s = SimpleNamespace()
    for attr in dir(config):
        if attr.isupper():
            setattr(s, attr, getattr(config, attr))
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


# ------------------------------------------------------------- unit helpers

def test_extract_text_joins_text_blocks_ignoring_thinking():
    data = {"content": [
        {"type": "thinking", "thinking": "hidden reasoning"},
        {"type": "text", "text": "Hello "},
        {"type": "text", "text": "world"},
        {"type": "tool_use", "id": "x"},
    ]}
    assert AnthropicProvider._extract_text(data) == "Hello world"
    assert AnthropicProvider._extract_text({}) == ""


def test_parse_sse_event_deltas():
    text_line = '{"type":"content_block_delta","delta":{"type":"text_delta","text":"Hi"}}'
    think_line = '{"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"hmm"}}'
    other_line = '{"type":"message_start","message":{}}'
    assert AnthropicProvider._parse_sse_event(text_line) == ("Hi", "")
    assert AnthropicProvider._parse_sse_event(think_line) == ("", "hmm")
    assert AnthropicProvider._parse_sse_event(other_line) == ("", "")
    assert AnthropicProvider._parse_sse_event("not json") == ("", "")
    assert AnthropicProvider._parse_sse_event("") == ("", "")


# ------------------------------------------------------------ request shape

def test_request_body_always_sets_max_tokens():
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    body = p._request_body("hi")
    assert body["model"] == "claude-sonnet-5-5"
    assert body["max_tokens"] == p.max_tokens
    assert body["messages"] == [{"role": "user", "content": "hi"}]
    # no thinking level configured -> no output_config
    assert "output_config" not in body


def test_request_body_sends_output_config_effort(real_registry):
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.provider_key = "anthropic"
    p.set_thinking_level("high")
    body = p._request_body("hi")
    # adaptive opt-in + depth: without thinking.type=adaptive the adaptive
    # (non always-on) models skip thinking entirely
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {"effort": "high"}


def test_off_maps_to_between_tools_for_sonnet(real_registry):
    # Sonnet 5.5 accepts between_tools (not "disabled"): selecting Off sends
    # the between_tools thinking block, no effort steering
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.provider_key = "anthropic"
    p.set_thinking_level("off")
    body = p._request_body("hi")
    assert body["thinking"] == {"type": "between_tools"}
    assert "output_config" not in body


def test_mapped_null_level_sends_nothing(real_registry):
    # off/minimal are null for Opus (always-on thinking, "disabled" is a
    # 400) -> nothing is sent
    p = AnthropicProvider(api_key="k", model="claude-opus-5-5")
    p.provider_key = "anthropic"
    p.set_thinking_level("off")
    assert "output_config" not in p._request_body("hi")
    assert "thinking" not in p._request_body("hi")


def test_story_disable_thinking_sends_nothing(real_registry):
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.provider_key = "anthropic"
    p.set_thinking_level("max")
    p.disable_thinking()
    assert "output_config" not in p._request_body("hi")


# -------------------------------------------------------------------- ask()

def test_ask_non_streaming(real_registry, monkeypatch):
    calls = {}

    def _post(url, json=None, headers=None, timeout=None, **kwargs):
        calls["url"] = url
        calls["headers"] = headers
        calls["body"] = json
        return SimpleNamespace(
            status_code=200, text="{}",
            json=lambda: {"content": [
                {"type": "thinking", "thinking": "h"},
                {"type": "text", "text": "PONG"},
            ]})

    monkeypatch.setattr(lle, "http_session", SimpleNamespace(post=_post))
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.provider_key = "anthropic"
    p.set_thinking_level("medium")
    p._console_stream_enabled = lambda: False  # exercise the blocked path
    out = p.ask("ping")
    assert out == "PONG"
    assert calls["url"] == "https://api.anthropic.com/v1/messages"
    assert calls["headers"]["x-api-key"] == "k"
    assert calls["headers"]["anthropic-version"] == AnthropicProvider.ANTHROPIC_VERSION
    assert calls["body"]["output_config"] == {"effort": "medium"}


def test_ask_streams_to_console(real_registry, monkeypatch, capsys):
    sse_lines = [
        'event: message_start',
        'data: {"type":"message_start","message":{}}',
        'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"hmm"}}',
        'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"PONG"}}',
        'data: {"type":"message_stop"}',
    ]

    def _post(url, json=None, headers=None, timeout=None, **kwargs):
        assert json.get("stream") is True
        return SimpleNamespace(
            status_code=200, text="", encoding=None,
            iter_lines=lambda decode_unicode: iter(sse_lines))

    monkeypatch.setattr(lle, "http_session", SimpleNamespace(post=_post))
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.set_thinking_level("low")
    p._console_stream_enabled = lambda: True  # exercise the SSE path
    assert p.ask("ping") == "PONG"
    # thinking deltas are rendered to the console, separated from output
    out = capsys.readouterr().out
    assert "[thinking]" in out and "hmm" in out
    assert "[output]" in out and "PONG" in out


def test_ask_non_200_raises(real_registry, monkeypatch):
    def _post(url, json=None, headers=None, timeout=None, **kwargs):
        return SimpleNamespace(status_code=401, text='{"error":"bad key"}')

    monkeypatch.setattr(lle, "http_session", SimpleNamespace(post=_post))
    p = AnthropicProvider(api_key="bad", model="claude-sonnet-5-5")
    p._console_stream_enabled = lambda: False
    with pytest.raises(Exception, match="HTTP 401"):
        p.ask("ping")


# ------------------------------------------------------------ prompt caching

def test_request_body_includes_cache_control_by_default():
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    body = p._request_body("hi")
    assert body["cache_control"] == {"type": "ephemeral"}


def test_request_body_with_images_keeps_cache_control():
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    body = p._request_body("hi", images=["data:image/png;base64,QUJD"])
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["messages"][0]["content"][0]["type"] == "image"


def test_request_body_omits_cache_control_when_disabled():
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p.prompt_caching = False
    body = p._request_body("hi")
    assert "cache_control" not in body


def test_parse_sse_usage_events():
    start = ('{"type":"message_start","message":{"usage":{"input_tokens":25,'
             '"cache_read_input_tokens":0,"cache_creation_input_tokens":2000}}}')
    delta = ('{"type":"message_delta","delta":{"stop_reason":"end_turn"},'
             '"usage":{"output_tokens":15}}')
    other = '{"type":"content_block_delta","delta":{"type":"text_delta","text":"Hi"}}'
    assert AnthropicProvider._parse_sse_usage(start) == {
        "input_tokens": 25, "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 2000}
    assert AnthropicProvider._parse_sse_usage(delta) == {"output_tokens": 15}
    assert AnthropicProvider._parse_sse_usage(other) == {}
    assert AnthropicProvider._parse_sse_usage("not json") == {}
    assert AnthropicProvider._parse_sse_usage("") == {}


def test_format_usage_compact_line():
    assert AnthropicProvider._format_usage({}) == ""
    line = AnthropicProvider._format_usage({
        "input_tokens": 25, "cache_read_input_tokens": 2000,
        "cache_creation_input_tokens": 0, "output_tokens": 15})
    assert "input=25" in line
    assert "cache_read=2000" in line
    assert "cache_created=0" in line
    assert "output=15" in line


def test_ask_streams_usage_into_raw_response(real_registry, monkeypatch):
    sse_lines = [
        'data: {"type":"message_start","message":{"usage":{"input_tokens":25,'
        '"cache_read_input_tokens":2000,"cache_creation_input_tokens":0}}}',
        'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"PONG"}}',
        'data: {"type":"message_delta","usage":{"output_tokens":7}}',
        'data: {"type":"message_stop"}',
    ]
    raw = {}

    def _post(url, json=None, headers=None, timeout=None, **kwargs):
        return SimpleNamespace(
            status_code=200, text="", encoding=None,
            iter_lines=lambda decode_unicode: iter(sse_lines))

    monkeypatch.setattr(lle, "http_session", SimpleNamespace(post=_post))
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p._console_stream_enabled = lambda: True
    monkeypatch.setattr(
        p, "log_raw_response",
        lambda status, body=None: raw.update({"status": status, "body": body}))
    assert p.ask("ping") == "PONG"
    assert raw["body"]["usage"] == {
        "input_tokens": 25, "cache_read_input_tokens": 2000,
        "cache_creation_input_tokens": 0, "output_tokens": 7}


def test_ask_non_streaming_logs_usage(real_registry, monkeypatch, caplog):
    def _post(url, json=None, headers=None, timeout=None, **kwargs):
        return SimpleNamespace(
            status_code=200, text="{}",
            json=lambda: {"content": [{"type": "text", "text": "PONG"}],
                          "usage": {"input_tokens": 10,
                                    "cache_read_input_tokens": 5,
                                    "cache_creation_input_tokens": 0,
                                    "output_tokens": 3}})

    monkeypatch.setattr(lle, "http_session", SimpleNamespace(post=_post))
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    p._console_stream_enabled = lambda: False
    with caplog.at_level(logging.DEBUG, logger="core.llm_engine"):
        assert p.ask("ping") == "PONG"
    assert "cache_read=5" in caplog.text
    assert "input=10" in caplog.text


# --------------------------------------------------------- factory wiring

def test_get_provider_anthropic_branch(real_registry):
    shim = _shim(ANTHROPIC_MODEL="claude-opus-5-5",
                 ANTHROPIC_THINKING_LEVEL="xhigh",
                 LLM_STREAM_TO_CONSOLE=False)
    p = get_provider("anthropic", config_module=shim)
    assert isinstance(p, AnthropicProvider)
    assert p.model == "claude-opus-5-5"
    assert p.requires_api_key is True
    assert p.thinking_level == "xhigh"
    assert p.base_url == "https://api.anthropic.com"
    # caching defaults on (real config ships ANTHROPIC_PROMPT_CACHING=true)
    assert p.prompt_caching is True


def test_get_provider_reads_prompt_caching_toggle(real_registry):
    shim = _shim(ANTHROPIC_MODEL="claude-sonnet-5-5",
                 ANTHROPIC_PROMPT_CACHING=False,
                 LLM_STREAM_TO_CONSOLE=False)
    p = get_provider("anthropic", config_module=shim)
    assert p.prompt_caching is False
    assert "cache_control" not in p._request_body("hi")


def test_get_provider_anthropic_default_model_from_registry(real_registry):
    # Empty ANTHROPIC_MODEL -> first models.json entry for the provider
    shim = _shim(ANTHROPIC_MODEL="", LLM_STREAM_TO_CONSOLE=False)
    p = get_provider("anthropic", config_module=shim)
    assert p.model in model_registry.get_model_ids("anthropic")
