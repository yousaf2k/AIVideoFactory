"""
Offline tests for the ComfyUI server pool (core.comfyui_servers) and the code
that routes work to it: per-server request routing in core.comfy_client, the
queue processor's server selection, targeted cancel, the queue ETA across the
pool, and the Configuration API for managing servers.

No ComfyUI is contacted: HTTP goes through mocks and the server registry lives
in a per-test temp file.
"""
import asyncio
import json
import os
import time
from datetime import datetime
from unittest.mock import MagicMock

import pytest
import requests

import config
from core import comfy_client as cc
from core import comfyui_servers as cs
from web_ui.backend.models.queue import QueueItem, QueueItemStatus, GenerationType
from web_ui.backend.services.queue_service import QueueService


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def registry(tmp_path, monkeypatch):
    """Isolated server registry + pool state for EVERY test in this module:
    just the env-backed default server (127.0.0.1:8188, one slot). Returns the
    registry file path.

    autouse on purpose: a test that creates servers without this fixture would
    write them into the real comfyui_servers.json next to .env."""
    registry_file = tmp_path / "comfyui_servers.json"
    monkeypatch.setattr(cs, "SERVERS_FILENAME", str(registry_file))
    assert os.path.dirname(cs.servers_file_path()) == str(tmp_path)
    monkeypatch.setattr(config, "COMFY_URL", "http://127.0.0.1:8188")
    monkeypatch.setattr(config, "CONCURRENT_GENERATION_LIMITS", {"comfyui": 1, "default": 1})
    for name, value in (("_cache", None), ("_cache_sig", None), ("_warned_corrupt", False),
                        ("_active", {}), ("_offline_until", {}), ("_health", {})):
        monkeypatch.setattr(cs, name, value)
    monkeypatch.setattr(cc, "_output_dir_cache", {})
    monkeypatch.setattr(cc, "_input_dir_cache", {})
    return registry_file


@pytest.fixture
def queue_service(tmp_path):
    """QueueService with an isolated persistence file."""
    return QueueService(persistence_path=str(tmp_path / "queue_state.json"))


_item_seq = {"n": 0}


def _item(generation_type=GenerationType.VIDEO, status="queued", **extra) -> QueueItem:
    _item_seq["n"] += 1
    item = QueueItem(item_id=f"q_{_item_seq['n']}", project_id="proj",
                     generation_type=generation_type, **extra)
    item.status = QueueItemStatus(status)
    if status == "active":
        item.started_at = datetime.utcnow()
    return item


def _add(url="http://192.168.1.50:8188", **fields) -> cs.ComfyUIServer:
    return cs.add_server({"url": url, **fields})


def _mock_http(monkeypatch) -> MagicMock:
    http = MagicMock()
    monkeypatch.setattr(cc, "http_session", http)
    return http


class _Resp:
    def __init__(self, status_code=200, payload=None, chunks=None):
        self.status_code = status_code
        self.text = ""
        self._payload = payload or {}
        self._chunks = chunks or []

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=None):
        return iter(self._chunks)


def _submit_ok(http, prompt_id="p1"):
    http.post.return_value = _Resp(200, {"prompt_id": prompt_id})


def _write_image(tmp_path) -> str:
    """A project image at <tmp>/output/projects/p1/images/a.png."""
    image = tmp_path / "output" / "projects" / "p1" / "images" / "a.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"png")
    return str(image)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def test_default_server_comes_from_env_settings(registry):
    servers = cs.load_servers()
    assert [s.id for s in servers] == ["default"]
    default = servers[0]
    assert default.is_default
    assert default.url == "http://127.0.0.1:8188"
    assert default.max_concurrent == 1
    assert default.handles(None) and default.handles("video")


def test_default_server_reads_env_settings_live(registry, monkeypatch):
    monkeypatch.setattr(config, "CONCURRENT_GENERATION_LIMITS", {"comfyui": 4})
    monkeypatch.setattr(config, "COMFY_URL", "http://127.0.0.1:9000/")
    server = cs.get_server("default")
    assert server.max_concurrent == 4
    assert server.url == "http://127.0.0.1:9000"


def test_added_server_is_persisted_after_the_default(registry, monkeypatch):
    added = _add(name="Spare box", max_concurrent=2, asset_types=["video"])
    monkeypatch.setattr(cs, "_cache_sig", None)  # force a re-read of the file

    servers = cs.load_servers()
    assert [s.id for s in servers] == ["default", added.id]
    assert servers[1].name == "Spare box"
    assert servers[1].max_concurrent == 2
    assert servers[1].asset_types == ["video"]
    assert not servers[1].is_default


def test_add_rejects_invalid_input(registry):
    with pytest.raises(ValueError, match="Invalid ComfyUI URL"):
        cs.add_server({"url": "ftp://x"})
    with pytest.raises(ValueError, match="Invalid ComfyUI URL"):
        cs.add_server({"url": ""})
    with pytest.raises(ValueError, match="already configured"):
        cs.add_server({"url": "http://127.0.0.1:8188/"})  # the default server's URL
    with pytest.raises(ValueError, match="at least 1"):
        cs.add_server({"url": "http://192.168.1.50:8188", "max_concurrent": 0})
    assert [s.id for s in cs.load_servers()] == ["default"]  # nothing was stored


def test_add_requires_unique_url(registry):
    first = _add()
    with pytest.raises(cs.ServerAlreadyExists):
        _add()
    assert len(cs.load_servers()) == 2
    assert first.id


def test_update_is_partial_for_extra_servers(registry):
    added = _add(max_concurrent=2)
    server, env_updates = cs.update_server(added.id, {"enabled": False})
    assert env_updates == {}
    assert server.enabled is False
    assert server.max_concurrent == 2  # untouched
    assert server.url == "http://192.168.1.50:8188"
    assert cs.get_server(added.id).enabled is False


def test_update_validates_before_writing(registry):
    added = _add(max_concurrent=2)
    with pytest.raises(ValueError):
        cs.update_server(added.id, {"max_concurrent": 0})
    with pytest.raises(ValueError):
        cs.update_server(added.id, {"url": "http://127.0.0.1:8188"})  # the default's URL
    assert cs.get_server(added.id).max_concurrent == 2
    assert cs.get_server(added.id).url == "http://192.168.1.50:8188"


def test_update_unknown_server_raises_key_error(registry):
    with pytest.raises(KeyError):
        cs.update_server("nope", {"enabled": False})


def test_editing_default_server_returns_its_env_fields(registry):
    server, env_updates = cs.update_server(
        "default", {"url": "http://127.0.0.1:9000", "max_concurrent": 3, "name": "Local GPU"})
    assert env_updates == {"COMFY_URL": "http://127.0.0.1:9000", "CONCURRENT_COMFYUI_LIMIT": "3"}
    # Only the fields that have no .env variable are stored in the registry
    assert json.loads(registry.read_text())["servers"] == [
        {"id": "default", "name": "Local GPU", "enabled": True, "asset_types": ["all"]}]
    # The live server keeps reading .env until the caller applies the updates
    assert cs.get_server("default").url == "http://127.0.0.1:8188"
    assert server.url == "http://127.0.0.1:9000"


def test_editing_default_server_directories_returns_env_fields(registry):
    _, env_updates = cs.update_server("default", {"output_dir": "D:/ComfyUI/Output", "input_dir": ""})
    assert env_updates == {"COMFY_OUTPUT_DIR": "D:/ComfyUI/Output", "COMFY_INPUT_DIR": ""}


def test_disabled_default_server_stays_disabled(registry):
    cs.update_server("default", {"enabled": False})
    assert [s.id for s in cs.servers_for("video")] == []
    assert cs.wait_reason("video").startswith("no enabled ComfyUI server")


def test_default_server_cannot_be_deleted(registry):
    with pytest.raises(ValueError, match="cannot be deleted"):
        cs.delete_server("default")


def test_delete_removes_server_and_its_pool_state(registry):
    added = _add(max_concurrent=2)
    held = cs.select_server("video")
    assert held.id == added.id
    cs.delete_server(added.id)
    assert [s.id for s in cs.load_servers()] == ["default"]
    assert cs.active_count(added.id) == 0  # pool state forgotten
    with pytest.raises(KeyError):
        cs.delete_server(added.id)


def test_malformed_registry_degrades_to_the_default_server(registry):
    registry.write_text("{not json", encoding="utf-8")
    assert [s.id for s in cs.load_servers()] == ["default"]


def test_invalid_entries_are_skipped(registry):
    registry.write_text(json.dumps({"servers": [
        {"id": "bad url", "url": "nope"},
        {"id": "!!", "url": "http://192.168.1.50:8188"},
        {"id": "ok", "url": "http://192.168.1.60:8188"},
    ]}), encoding="utf-8")
    assert [s.id for s in cs.load_servers()] == ["default", "ok"]


# ---------------------------------------------------------------------------
# Asset types
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("generation_type, asset_type", [
    (GenerationType.IMAGE, cs.ASSET_IMAGE),
    (GenerationType.THEN_IMAGE, cs.ASSET_IMAGE),
    (GenerationType.BACKGROUND, cs.ASSET_BACKGROUND),
    (GenerationType.VIDEO, cs.ASSET_VIDEO),
    (GenerationType.DEPARTURE_VIDEO, cs.ASSET_VIDEO),
    (GenerationType.ASSET_VIDEO, cs.ASSET_VIDEO),
    (GenerationType.SOUNDFX, cs.ASSET_AUDIO),
    (GenerationType.MUSIC, cs.ASSET_MUSIC),
    ("video", cs.ASSET_VIDEO),
])
def test_generation_type_to_asset_type(generation_type, asset_type):
    assert cs.asset_type_for(generation_type) == asset_type


def test_asset_type_unknown_for_kinds_comfyui_never_renders():
    assert cs.asset_type_for("bananas") is None


def test_normalize_asset_types():
    assert cs.normalize_asset_types([]) == ["all"]
    assert cs.normalize_asset_types(None) == ["all"]
    assert cs.normalize_asset_types(["all", "image"]) == ["all"]
    assert cs.normalize_asset_types(["Video", "bogus", "video"]) == ["video"]


def test_server_handles_only_its_asset_types():
    server = cs.ComfyUIServer(id="a", name="A", url="http://a:1", asset_types=["video", "audio"])
    assert server.handles(cs.ASSET_VIDEO) and server.handles(cs.ASSET_AUDIO)
    assert not server.handles(cs.ASSET_IMAGE)
    assert not server.handles(None)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def test_selects_the_least_busy_server_and_respects_slots(registry):
    roomy = _add(max_concurrent=2)  # 2 free slots beat the default's 1
    picks = [cs.select_server("video").id for _ in range(3)]
    assert picks == [roomy.id, "default", roomy.id]  # a tie goes to list order
    assert cs.select_server("video") is None  # every slot is taken
    assert cs.wait_reason("video") == "all ComfyUI servers for Video are busy"

    cs.release("default")
    assert cs.select_server("video").id == "default"


def test_release_never_drops_the_count_below_zero(registry):
    cs.release("default")
    assert cs.free_slots(cs.get_server("default")) == 1


def test_asset_types_decide_which_servers_are_eligible(registry):
    cs.update_server("default", {"asset_types": ["image"]})
    video_box = _add(asset_types=["video"])

    assert cs.select_server("video").id == video_box.id
    assert cs.select_server("image").id == "default"
    assert cs.select_server("music") is None
    assert cs.wait_reason("music") == "no enabled ComfyUI server is configured for Music generation"


def test_disabled_servers_are_not_selected(registry):
    added = _add()
    cs.update_server(added.id, {"enabled": False})
    assert cs.select_server("video").id == "default"


def test_offline_server_is_skipped_until_its_window_expires(registry):
    added = _add()
    cs.mark_offline(added.id, seconds=0.05)

    # Only the default server may take work while the other is marked offline
    assert cs.select_server("video").id == "default"
    assert cs.select_server("video") is None
    assert cs.wait_reason("video") == "all ComfyUI servers for Video are busy"

    time.sleep(0.08)  # the offline window lapses
    assert cs.select_server("video").id == added.id


def test_wait_reason_reports_all_offline(registry):
    cs.mark_offline("default")
    assert cs.select_server("video") is None
    assert cs.wait_reason("video") == "all ComfyUI servers for Video are offline"


def test_recorded_server_is_preferred_for_deep_resume(registry):
    added = _add()
    # Both free: the prompt's own server wins over the emptier one
    assert cs.select_server("video", prefer_id="default").id == "default"
    # At capacity it loses to a server with a free slot ...
    assert cs.select_server("video", prefer_id="default").id == added.id
    # ... unless the caller forces the re-attach
    assert cs.select_server("video", prefer_id="default", force=True).id == "default"
    assert cs.active_count("default") == 2


def test_force_ignores_the_free_slot_requirement(registry):
    assert cs.select_server("video").id == "default"
    assert cs.select_server("video") is None
    assert cs.select_server("video", force=True).id == "default"


def test_reserve_server_waits_while_busy_then_gets_a_slot(registry):
    held = cs.select_server("video")  # the only slot

    async def scenario():
        async def free_later():
            await asyncio.sleep(0.1)
            cs.release(held.id)

        asyncio.create_task(free_later())
        server, release = await cs.reserve_server("video", poll_interval=0.02)
        assert server.id == "default"
        release(server.id)

    asyncio.run(scenario())
    assert cs.active_count("default") == 0


def test_reserve_server_fails_fast_when_nothing_can_render_the_type(registry):
    cs.update_server("default", {"enabled": False})
    with pytest.raises(RuntimeError, match="no enabled ComfyUI server"):
        asyncio.run(cs.reserve_server("video"))


def test_refresh_health_drops_unreachable_servers(registry, monkeypatch):
    added = _add()
    probes = {added.url: {"online": False}, "http://127.0.0.1:8188": {"online": True}}
    monkeypatch.setattr(cs, "probe_server", lambda url, timeout=None: probes[url])

    assert cs.refresh_health(force=True) == {"default": True, added.id: False}
    picks = [server and server.id for server in (cs.select_server("video") for _ in range(3))]
    assert added.id not in picks and "default" in picks
    assert cs.wait_reason("video") == "all ComfyUI servers for Video are busy"


@pytest.mark.parametrize("stats, version, vram", [
    # current builds nest the details under "system" and report VRAM in bytes
    ({"system": {"comfyui_version": "0.47.0"},
      "devices": [{"name": "cuda:0 GPU", "vram_total": 16_000_000_000, "vram_free": 1_000_000_000}]},
     "0.47.0", (16_000_000_000, 1_000_000_000)),
    # older builds keep them at the top level and report VRAM in MB
    ({"comfyui_version": "0.3.0",
      "devices": [{"name": "cuda:0 GPU", "vram_total": 16000, "vram_free": 1000}]},
     "0.3.0", (16000 * 1024 * 1024, 1000 * 1024 * 1024)),
])
def test_probe_reads_both_system_stats_layouts(monkeypatch, stats, version, vram):
    http = MagicMock()
    stats_response = MagicMock()
    stats_response.json.return_value = stats
    queue_response = MagicMock()
    queue_response.json.return_value = {"queue_running": [1], "queue_pending": []}
    http.get.side_effect = [stats_response, queue_response]
    monkeypatch.setattr(cs, "_http", http)

    info = cs.probe_server("http://127.0.0.1:8188/")

    assert info["online"] is True and info["error"] is None
    assert info["comfyui_version"] == version
    assert info["gpus"] == [{"name": "cuda:0 GPU", "vram_total": vram[0], "vram_free": vram[1]}]
    assert (info["queue_running"], info["queue_pending"]) == (1, 0)


def test_probe_never_raises_for_an_unreachable_server(monkeypatch):
    http = MagicMock()
    http.get.side_effect = requests.exceptions.ConnectionError(
        "HTTPConnection(host='127.0.0.1', port=1): Failed to establish a new connection")
    monkeypatch.setattr(cs, "_http", http)
    info = cs.probe_server("http://127.0.0.1:1")
    assert info["online"] is False
    assert info["error"].startswith("Failed to establish a new connection")


def test_probe_reports_an_invalid_url():
    info = cs.probe_server("nope")
    assert info["online"] is False and "Invalid ComfyUI URL" in info["error"]


def test_short_error_unwraps_the_requests_exception():
    text = cs._short_error(
        "HTTPConnectionPool(host='127.0.0.1', port=1): Max retries exceeded with url: / "
        '(Caused by NewConnectionError("<urllib3.connection.HTTPConnection object at 0x7>: '
        'Failed to establish a new connection: [WinError 10061] refused"))')
    assert text == "Failed to establish a new connection: [WinError 10061] refused"
    assert cs._short_error(
        'NewConnectionError("HTTPConnection(host=\'127.0.0.1\', port=1): connection refused")'
    ) == "connection refused"


# ---------------------------------------------------------------------------
# Binding: which server a task's ComfyUI calls go to
# ---------------------------------------------------------------------------

def test_use_server_switches_and_restores_the_current_server(registry):
    added = _add()
    assert cc.current_url() == "http://127.0.0.1:8188"
    with cs.use_server(added):
        assert cs.current_server().id == added.id
        assert cc.current_url() == added.url
    assert cc.current_url() == "http://127.0.0.1:8188"


def test_binding_is_private_to_each_task(registry):
    added = _add()

    async def scenario():
        seen = {}

        async def worker(name, server, delay):
            with cs.use_server(server):
                await asyncio.sleep(delay)
                seen[name] = cs.current_server().id

        await asyncio.gather(
            worker("a", cs.get_server("default"), 0.05),
            worker("b", added, 0.01),
            worker("c", added, 0.03),
        )
        return seen

    assert asyncio.run(scenario()) == {"a": "default", "b": added.id, "c": added.id}


def test_worker_threads_inherit_the_bound_server(registry):
    added = _add()

    async def scenario():
        with cs.use_server(added):
            return await asyncio.to_thread(cc.current_url)

    assert asyncio.run(scenario()) == added.url


def test_report_prompt_reaches_only_the_bound_tracker(registry):
    prompts = []
    with cs.use_server(_add(), on_prompt=prompts.append):
        cs.report_prompt("p1")
    cs.report_prompt("p2")
    assert prompts == ["p1"]


def test_a_failing_tracker_never_breaks_submission(registry):
    def boom(_):
        raise RuntimeError("tracker broke")

    with cs.use_server(_add(), on_prompt=boom):
        cs.report_prompt("p1")  # must not raise


# ---------------------------------------------------------------------------
# comfy_client: requests, cancel, directories
# ---------------------------------------------------------------------------

def test_requests_target_the_bound_server(registry, monkeypatch):
    added = _add()
    http = _mock_http(monkeypatch)
    _submit_ok(http)
    http.get.side_effect = lambda url, timeout=None: (
        _Resp(200, {}) if "/history/" in url
        else _Resp(200, {"queue_running": [], "queue_pending": [[1, "p1"]]}))

    with cs.use_server(added):
        assert cc.submit({"1": {}})["prompt_id"] == "p1"
        assert cc.is_prompt_reattachable("p1") is True
        assert cc.interrupt_generation() is True
        assert cc.clear_queue() is True
        assert cc.cancel_all() is True

    calls = http.get.call_args_list + http.post.call_args_list
    assert calls and all(c.args[0].startswith(added.url) for c in calls)

    # Unbound again: the env-backed default server
    http.post.reset_mock()
    cc.submit({"1": {}})
    assert http.post.call_args.args[0] == "http://127.0.0.1:8188/prompt"


def test_submit_reports_the_prompt_id_to_the_bound_item(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    _submit_ok(http, prompt_id="abc")
    prompts = []
    with cs.use_server(_add(), on_prompt=prompts.append):
        cc.submit({})
    assert prompts == ["abc"]


def test_submit_passes_the_shared_client_id(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    _submit_ok(http)
    cc.submit({})
    assert http.post.call_args.kwargs["json"]["client_id"] == cc.CLIENT_ID


def test_dropped_connection_marks_the_server_offline(registry, monkeypatch):
    added = _add()
    http = _mock_http(monkeypatch)
    http.post.side_effect = requests.exceptions.ConnectionError("refused")
    with cs.use_server(added), pytest.raises(requests.exceptions.ConnectionError):
        cc.submit({})
    assert not cs.is_online(added.id)


def test_an_http_error_does_not_mark_the_server_offline(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    http.post.return_value = _Resp(400, {})
    with pytest.raises(Exception, match="400"):
        cc.submit({})
    assert cs.is_online("default")


def test_cancel_prompt_removes_a_pending_prompt(registry, monkeypatch):
    added = _add()
    http = _mock_http(monkeypatch)
    http.get.return_value = _Resp(200, {"queue_running": [], "queue_pending": [[1, "p9"], [2, "p10"]]})
    http.post.return_value = _Resp(200)

    assert cc.cancel_prompt("p9", server=added) is True
    http.post.assert_called_once_with(f"{added.url}/queue", json={"delete": ["p9"]}, timeout=5)


def test_cancel_prompt_interrupts_a_running_prompt(registry, monkeypatch):
    added = _add()
    http = _mock_http(monkeypatch)
    http.get.return_value = _Resp(200, {"queue_running": [[1, "p9"]], "queue_pending": []})
    http.post.return_value = _Resp(200)

    assert cc.cancel_prompt("p9", server=added) is True
    http.post.assert_called_once_with(f"{added.url}/interrupt", timeout=5)


def test_cancel_prompt_of_an_unknown_prompt_does_nothing(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    http.get.return_value = _Resp(200, {"queue_running": [], "queue_pending": []})

    with cs.use_server(_add()):
        assert cc.cancel_prompt("gone") is False
    http.post.assert_not_called()


def test_cancel_prompt_targets_the_bound_server(registry, monkeypatch):
    added = _add()
    http = _mock_http(monkeypatch)
    http.get.return_value = _Resp(200, {"queue_running": [], "queue_pending": [[1, "p9"]]})
    with cs.use_server(added):
        cc.cancel_prompt("p9")
    assert http.post.call_args.args[0] == f"{added.url}/queue"


def test_launch_arguments_are_read_from_nested_and_flat_stats():
    assert cc._stats_argv({"system": {"argv": ["main.py", "--listen"]}}) == ["main.py", "--listen"]
    assert cc._stats_argv({"argv": ["main.py"]}) == ["main.py"]
    assert cc._stats_argv({}) == []
    assert cc._dir_from_argv(["main.py", "--output-directory", "X:/out"], "--output-directory") == "X:/out"
    assert cc._dir_from_argv(["main.py", "--output-directory"], "--output-directory") is None


def test_directory_caches_are_kept_per_server(registry, tmp_path):
    a = cs.ComfyUIServer(id="a", name="A", url="http://127.0.0.1:8188",
                         output_dir=str(tmp_path / "outA"), input_dir=str(tmp_path / "inA"))
    b = cs.ComfyUIServer(id="b", name="B", url="http://127.0.0.1:8189",
                         output_dir=str(tmp_path / "outB"), input_dir=str(tmp_path / "inB"))
    assert cc.get_comfyui_output_directory(a) == os.path.normpath(a.output_dir)
    assert cc.get_comfyui_output_directory(b) == os.path.normpath(b.output_dir)
    assert cc.get_comfyui_input_directory(b) == os.path.normpath(b.input_dir)
    assert cc.get_comfyui_input_directory(a) == os.path.normpath(a.input_dir)


def test_remote_server_directories_come_from_its_api_not_local_disks(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    monkeypatch.setattr(os.path, "exists", lambda path: True)  # every local path "exists"

    def fake_get(url, timeout=None):
        if url.endswith("/system_stats"):
            return _Resp(200, {"system": {"argv": ["main.py", "--output-directory", "X:/out",
                                                   "--input-directory", "X:/in"]}})
        return _Resp(404)

    http.get.side_effect = fake_get
    remote = cs.ComfyUIServer(id="r", name="R", url="http://192.168.1.9:8188")
    assert cc.get_comfyui_output_directory(remote) == "X:/out"
    assert cc.get_comfyui_input_directory(remote) == os.path.normpath("X:/in")

    # Nothing exposed and not on this machine: local install paths are never assumed
    http.get.side_effect = lambda url, timeout=None: _Resp(404)
    silent = cs.ComfyUIServer(id="r2", name="R2", url="http://192.168.1.10:8188")
    assert cc.get_comfyui_output_directory(silent) == "ComfyUI/output"
    assert cc.get_comfyui_input_directory(silent) == "ComfyUI/input"


def test_loopback_server_falls_back_to_known_install_locations(registry, monkeypatch):
    http = _mock_http(monkeypatch)
    http.get.side_effect = lambda url, timeout=None: _Resp(404)
    seen = []
    monkeypatch.setattr(os.path, "exists", lambda path: seen.append(path) or True)
    local = cs.ComfyUIServer(id="l", name="L", url="http://127.0.0.1:8190")
    assert cc.get_comfyui_output_directory(local) == "C:/ComfyUI/output"
    assert "C:/ComfyUI/output" in seen


@pytest.mark.parametrize("url, local", [
    ("http://127.0.0.1:8188", True), ("http://localhost:8188", True), ("http://[::1]:8188", True),
    ("http://192.168.1.9:8188", False), ("http://mybox:8188", False), ("https://comfy.example.com", False),
])
def test_is_local_host(url, local):
    assert cc._is_local_host(url) is local


def test_inputs_are_copied_into_a_local_servers_input_dir(registry, tmp_path, monkeypatch):
    http = _mock_http(monkeypatch)
    image = _write_image(tmp_path)
    (tmp_path / "input").mkdir()
    local = cs.ComfyUIServer(id="l", name="L", url="http://127.0.0.1:8189", input_dir=str(tmp_path / "input"))

    with cs.use_server(local):
        prepared = cc.prepare_comfyui_input_image(image)

    assert prepared == "projects/p1/images/a.png"
    assert (tmp_path / "input" / "projects" / "p1" / "images" / "a.png").read_bytes() == b"png"
    http.post.assert_not_called()


def test_a_configured_local_input_dir_is_created_on_demand(registry, tmp_path, monkeypatch):
    http = _mock_http(monkeypatch)
    image = _write_image(tmp_path)
    input_dir = tmp_path / "not created yet" / "input"  # configured, but missing
    local = cs.ComfyUIServer(id="l", name="L", url="http://127.0.0.1:8189", input_dir=str(input_dir))

    with cs.use_server(local):
        assert cc.prepare_comfyui_input_image(image) == "projects/p1/images/a.png"
    assert (input_dir / "projects" / "p1" / "images" / "a.png").read_bytes() == b"png"
    http.post.assert_not_called()


def test_inputs_are_uploaded_for_a_server_on_another_machine(registry, tmp_path, monkeypatch):
    http = _mock_http(monkeypatch)
    http.post.return_value = _Resp(200, {"name": "a.png", "subfolder": "projects/p1/images"})
    image = _write_image(tmp_path)
    remote = cs.ComfyUIServer(id="r", name="R", url="http://192.168.1.9:8188")

    with cs.use_server(remote):
        assert cc.prepare_comfyui_input_image(image) == "projects/p1/images/a.png"

    assert http.post.call_args.args[0] == f"{remote.url}/upload/image"
    assert http.post.call_args.kwargs["data"] == {"subfolder": "projects/p1/images", "type": "input"}


def test_output_is_read_from_a_local_server_without_http(registry, tmp_path, monkeypatch):
    http = _mock_http(monkeypatch)
    (tmp_path / "out" / "video").mkdir(parents=True)
    (tmp_path / "out" / "video" / "clip_00001_.mp4").write_bytes(b"local")
    local = cs.ComfyUIServer(id="l", name="L", url="http://127.0.0.1:8189", output_dir=str(tmp_path / "out"))

    with cs.use_server(local):
        path = cc.get_output_file_path("clip_00001_.mp4", file_type="video")

    assert open(path, "rb").read() == b"local"
    http.get.assert_not_called()


def test_output_is_downloaded_from_a_remote_server(registry, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ABS_OUTPUT_DIR", str(tmp_path / "app_output"))
    http = _mock_http(monkeypatch)
    http.get.return_value = _Resp(200, chunks=[b"abc", b"def"])
    remote = cs.ComfyUIServer(id="r", name="R", url="http://192.168.1.9:8188",
                              output_dir=str(tmp_path / "not_on_this_machine"))

    with cs.use_server(remote):
        path = cc.get_output_file_path("clip_00001_.mp4", subfolder="video", file_type="video")

    http.get.assert_called_once_with(
        f"{remote.url}/view?filename=clip_00001_.mp4&type=output&subfolder=video",
        timeout=(10, 300), stream=True)
    assert open(path, "rb").read() == b"abcdef"
    assert os.path.dirname(path) == os.path.join(str(tmp_path / "app_output"), "comfyui_cache", "r", "video")


def test_audio_outputs_also_resolve_from_the_audio_subfolder(registry, tmp_path):
    (tmp_path / "out" / "audio").mkdir(parents=True)
    (tmp_path / "out" / "audio" / "voice_00001_.wav").write_bytes(b"wav")
    server = cs.ComfyUIServer(id="s", name="S", url="http://127.0.0.1:8189", output_dir=str(tmp_path / "out"))
    with cs.use_server(server):
        path = cc.get_output_file_path("voice_00001_.wav", file_type="audio")
    assert open(path, "rb").read() == b"wav"


def test_comfyui_tts_copies_the_rendered_audio_from_its_server(registry, tmp_path, monkeypatch):
    from core import narration_generator as ng

    workflow = tmp_path / "tts.json"
    workflow.write_text(json.dumps({"3": {"inputs": {"text": "hello"}}}), encoding="utf-8")
    monkeypatch.setattr(config, "TTS_WORKFLOWS",
                        {"default": {"workflow_path": str(workflow), "text_node_id": "3"}})
    monkeypatch.setattr(ng, "submit", lambda wf: {"prompt_id": "tts-1"})
    monkeypatch.setattr(ng, "wait_for_prompt_completion", lambda pid, timeout=300: {
        "success": True,
        "outputs": [{"type": "audio", "filename": "voice_00001_.wav", "subfolder": "audio"}]})
    http = _mock_http(monkeypatch)
    (tmp_path / "out" / "audio").mkdir(parents=True)
    (tmp_path / "out" / "audio" / "voice_00001_.wav").write_bytes(b"wav")
    server = cs.ComfyUIServer(id="s", name="S", url="http://192.168.1.9:8188", output_dir=str(tmp_path / "out"))
    target = tmp_path / "narration" / "scene_001_001.wav"
    target.parent.mkdir()

    with cs.use_server(server):
        result = ng._generate_with_comfyui("hello", str(target), "default", "female_01")

    assert result == str(target)
    assert target.read_bytes() == b"wav"
    http.get.assert_not_called()  # found on disk: nothing downloaded


# ---------------------------------------------------------------------------
# Queue service
# ---------------------------------------------------------------------------

def test_soundfx_items_are_a_comfyui_engine(queue_service):
    from web_ui.backend.services.generation_service import GenerationService

    item = _item(GenerationType.SOUNDFX)
    assert GenerationService.get_item_engine(item) == "comfyui"
    assert queue_service._item_engine(item) == "comfyui"
    assert cs.asset_type_for(item.generation_type) == cs.ASSET_AUDIO


def test_wait_banner_is_broadcast_only_when_it_changes(queue_service, monkeypatch):
    broadcast = MagicMock()
    monkeypatch.setattr("web_ui.backend.services.queue_service.manager.broadcast_sync", broadcast)
    queue_service.set_comfyui_wait({"count": 2, "reason": "busy"})
    queue_service.set_comfyui_wait({"count": 2, "reason": "busy"})
    queue_service.set_comfyui_wait({"count": 3, "reason": "busy"})
    queue_service.set_comfyui_wait(None)
    assert broadcast.call_count == 3
    assert queue_service.get_statistics().comfyui_wait is None


def test_requeue_drops_the_recorded_server_and_prompt(queue_service):
    item = _item(GenerationType.VIDEO, status="failed",
                 comfyui_prompt_id="p1", comfyui_server_id="srv_old")
    queue_service._queue = [item]
    assert queue_service.requeue_item(item.item_id)
    assert item.comfyui_prompt_id is None and item.comfyui_server_id is None


def test_items_saved_before_server_routing_still_load():
    legacy = QueueItem(**{"item_id": "legacy", "project_id": "proj", "generation_type": "video"})
    assert legacy.comfyui_server_id is None


def test_eta_spreads_comfyui_items_over_every_server_slot(queue_service, registry):
    _add(max_concurrent=2)  # the default has 1 slot, the new server 2
    queue_service._generation_history = {"video": [500.0]}
    queue_service._queue = [_item(GenerationType.VIDEO) for _ in range(3)]
    assert queue_service.get_eta().estimated_seconds == pytest.approx(500.0)  # all three at once

    queue_service._queue = [_item(GenerationType.VIDEO) for _ in range(5)]
    assert queue_service.get_eta().estimated_seconds == pytest.approx(1000.0)  # 3 slots: two rounds


def test_eta_only_uses_servers_allowed_for_the_asset_type(queue_service, registry):
    cs.update_server("default", {"asset_types": ["image"]})
    _add(max_concurrent=1)
    queue_service._generation_history = {"video": [500.0], "image": [10.0]}
    queue_service._queue = [_item(GenerationType.VIDEO), _item(GenerationType.VIDEO), _item(GenerationType.IMAGE)]
    # 2 videos on the one video-capable server = 1000s; the image on the default = 10s
    assert queue_service.get_eta().estimated_seconds == pytest.approx(1010.0)


def test_eta_counts_items_no_server_can_render(queue_service, registry):
    cs.update_server("default", {"asset_types": ["image"]})
    queue_service._generation_history = {"video": [500.0]}
    queue_service._queue = [_item(GenerationType.VIDEO), _item(GenerationType.VIDEO)]
    assert queue_service.get_eta().estimated_seconds == pytest.approx(1000.0)


def test_other_engines_keep_their_own_concurrency_limit(queue_service, monkeypatch):
    monkeypatch.setattr(config, "CONCURRENT_GENERATION_LIMITS", {"comfyui": 1, "gemini": 2, "default": 1})
    queue_service._generation_history = {"video": [500.0, 500.0], "image": [40.0]}
    queue_service._queue = [
        _item(GenerationType.VIDEO), _item(GenerationType.VIDEO),
        _item(GenerationType.IMAGE, image_mode="gemini"),
    ]
    assert queue_service.get_eta().estimated_seconds == pytest.approx(1040.0)


# ---------------------------------------------------------------------------
# Generation service: targeted cancel, force start, processor routing
# ---------------------------------------------------------------------------

@pytest.fixture
def service(queue_service, tmp_path, monkeypatch):
    """A GenerationService with just the state the queue processor loop needs,
    bound to the isolated QueueService."""
    from web_ui.backend.services import generation_service as gsm

    monkeypatch.setattr(gsm, "get_queue_service", lambda: queue_service)
    # The loop appends a debug line to <root>/startup_debug.txt: keep it in tmp
    real_resolve = config.resolve_path
    monkeypatch.setattr(config, "resolve_path", lambda path: (
        str(tmp_path / "startup_debug.txt") if path == "startup_debug.txt" else real_resolve(path)))
    monkeypatch.setattr(cs, "refresh_health", lambda force=False: {})

    svc = gsm.GenerationService.__new__(gsm.GenerationService)
    svc.running_item_ids = set()
    svc.cancelled_projects = set()
    svc.cancelled_shots = {}
    svc.cancelled_scenes = {}
    svc.queued_shots = {}
    svc.queued_scenes = {}
    svc.active_shots = {}
    svc.active_scenes = {}
    svc.active_queue_items = {}
    svc._scene_comfyui_prompts = {}
    svc._queue_processor_running = False
    svc._loop_wake_up = None
    svc.project_manager = MagicMock()
    svc.project_manager.get_shots.return_value = []
    return svc


def test_interrupt_targets_the_items_own_prompt_and_server(service, monkeypatch):
    cancel_prompt, cancel_all = MagicMock(), MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    monkeypatch.setattr(cc, "cancel_all", cancel_all)
    server = _add()
    item = _item(GenerationType.VIDEO, status="active", comfyui_prompt_id="p7", comfyui_server_id=server.id)

    service.interrupt_item(item)

    cancel_prompt.assert_called_once_with("p7", server=server)
    cancel_all.assert_not_called()


def test_interrupt_before_a_prompt_id_exists_flushes_only_that_server(service, monkeypatch):
    cancel_prompt, cancel_all = MagicMock(), MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    monkeypatch.setattr(cc, "cancel_all", cancel_all)
    server = _add()
    item = _item(GenerationType.VIDEO, status="active", comfyui_server_id=server.id)

    service.interrupt_item(item)

    cancel_all.assert_called_once_with(server)
    cancel_prompt.assert_not_called()


def test_interrupt_of_a_pre_routing_item_targets_the_default_server(service, monkeypatch):
    cancel_prompt, cancel_all = MagicMock(), MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    monkeypatch.setattr(cc, "cancel_all", cancel_all)
    service.interrupt_item(_item(GenerationType.VIDEO, status="active", comfyui_prompt_id="p1"))
    # Queue state saved before servers were recorded: it ran on the one server
    cancel_prompt.assert_called_once_with("p1", server=cs.get_server(cs.DEFAULT_SERVER_ID))
    cancel_all.assert_not_called()


def test_interrupt_of_an_item_whose_server_was_removed_spares_the_default(service, monkeypatch):
    cancel_prompt, cancel_all = MagicMock(), MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    monkeypatch.setattr(cc, "cancel_all", cancel_all)
    item = _item(GenerationType.VIDEO, status="active", comfyui_prompt_id="p1", comfyui_server_id="srv_gone")
    service.interrupt_item(item)
    # Only that prompt is touched — other renders on the default server go on
    cancel_prompt.assert_called_once_with("p1", server=cs.get_server(cs.DEFAULT_SERVER_ID))
    cancel_all.assert_not_called()


def test_interrupt_with_neither_server_nor_prompt_stops_everything(service, monkeypatch):
    cancel_prompt, cancel_all = MagicMock(), MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    monkeypatch.setattr(cc, "cancel_all", cancel_all)
    service.interrupt_item(_item(GenerationType.VIDEO, status="active"))
    cancel_all.assert_called_once_with()
    cancel_prompt.assert_not_called()


def test_cancelling_a_shot_stops_only_its_own_comfyui_render(service, queue_service, monkeypatch):
    interrupt = MagicMock()
    service.interrupt_item = interrupt
    own = _item(GenerationType.VIDEO, status="active", shot_index=1)
    other_shot = _item(GenerationType.VIDEO, status="active", shot_index=2)
    other_engine = _item(GenerationType.IMAGE, status="active", shot_index=1, image_mode="gemini")
    queue_service._queue = [own, other_shot, other_engine]

    service.cancel_single_shot("proj", 1)

    interrupt.assert_called_once_with(own)
    # Every item of the shot is marked cancelled; only its ComfyUI work is stopped
    assert own.status == QueueItemStatus.CANCELLED and other_engine.status == QueueItemStatus.CANCELLED
    assert other_shot.status == QueueItemStatus.ACTIVE


def test_cancelling_a_project_stops_its_renders_but_not_another_projects(service, queue_service, monkeypatch):
    interrupt = MagicMock()
    service.interrupt_item = interrupt
    mine = [_item(GenerationType.VIDEO, status="active", shot_index=i) for i in (1, 2)]
    theirs = _item(GenerationType.VIDEO, status="active", shot_index=1)
    theirs.project_id = "other"
    queue_service._queue = [*mine, theirs]

    service.cancel_project("proj")

    assert [call.args[0] for call in interrupt.call_args_list] == mine
    assert all(item.status == QueueItemStatus.CANCELLED for item in mine)
    assert theirs.status == QueueItemStatus.ACTIVE


def test_cancelling_scene_narration_stops_the_scenes_comfyui_items(service, queue_service, monkeypatch):
    interrupt = MagicMock()
    service.interrupt_item = interrupt
    monkeypatch.setattr(config, "TTS_METHOD", "comfyui")
    tts = _item(GenerationType.NARRATION, status="active", scene_id=3)
    music = _item(GenerationType.MUSIC, status="active", scene_id=3, music_mode="comfyui")
    next_scene = _item(GenerationType.NARRATION, status="active", scene_id=4)
    queue_service._queue = [tts, music, next_scene]

    service.cancel_scene_narration("proj", 3)

    assert [call.args[0] for call in interrupt.call_args_list] == [tts, music]
    assert next_scene.status == QueueItemStatus.ACTIVE


def test_cancelling_scene_narration_stops_its_running_tts_prompt(service, queue_service, monkeypatch):
    cancel_prompt = MagicMock()
    monkeypatch.setattr(cc, "cancel_prompt", cancel_prompt)
    server = _add()
    # production keys the prompt map by str(scene_id) (text label)
    service._scene_comfyui_prompts[("proj", "3")] = (server.id, "p31")
    service.active_scenes = {"proj": "3"}

    service.cancel_scene_narration("proj", 3)

    cancel_prompt.assert_called_once_with("p31", server=server)


def test_prompt_ids_are_recorded_with_their_server(service, queue_service):
    server = _add()
    item = _item(GenerationType.VIDEO)
    queue_service._queue = [item]
    with cs.use_server(server):
        service._save_comfyui_prompt_id(item, "p42")
    assert (item.comfyui_prompt_id, item.comfyui_server_id) == ("p42", server.id)


async def _drive(service, until, timeout=10.0):
    """Run the real queue processor loop until `until()` holds, then stop it."""
    service._queue_processor_running = True
    task = asyncio.create_task(service._queue_processor_loop())
    try:
        deadline = time.monotonic() + timeout
        while not until() and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        assert until(), "queue processor did not reach the expected state"
    finally:
        service._queue_processor_running = False
        if service._loop_wake_up is not None:
            service._loop_wake_up.set()
        await asyncio.wait_for(task, 20)


def _record_renders(service, spans):
    """Replace the ComfyUI render with a fake that notes the bound server,
    reports a prompt id (as comfy_client.submit does) and takes a moment."""
    from web_ui.backend.services import generation_service as gsm

    async def fake_render(item):
        span = {"item": item.item_id, "server": cs.current_server().id, "start": time.monotonic()}
        spans.append(span)  # kept by reference: parallel renders interleave here
        cs.report_prompt(f"prompt-{item.item_id}")
        await asyncio.sleep(0.15)
        span["end"] = time.monotonic()
        gsm.get_queue_service().mark_completed(item.item_id, 100)

    service._process_video_generation = fake_render
    service._process_image_generation = fake_render
    return spans


def _completed(queue_service, count):
    return lambda: len(queue_service.get_queue(status=QueueItemStatus.COMPLETED)) == count


def test_processor_renders_on_two_servers_at_once(service, queue_service, registry):
    added = _add()
    queue_service.add_items([_item(GenerationType.VIDEO), _item(GenerationType.VIDEO)])
    spans = _record_renders(service, [])

    asyncio.run(_drive(service, _completed(queue_service, 2)))

    assert sorted(s["server"] for s in spans) == sorted(["default", added.id])
    # Both renders were in flight at the same time
    assert max(s["start"] for s in spans) < min(s["end"] for s in spans)
    # Each item learned its prompt id and its server; every slot was released
    for item in queue_service.get_queue(status=QueueItemStatus.COMPLETED):
        assert item.comfyui_prompt_id == f"prompt-{item.item_id}"
        assert item.comfyui_server_id in ("default", added.id)
    assert cs.active_count("default") == 0 and cs.active_count(added.id) == 0
    assert queue_service._comfyui_wait is None


def test_one_server_with_one_slot_renders_one_item_at_a_time(service, queue_service, registry):
    queue_service.add_items([_item(GenerationType.VIDEO), _item(GenerationType.VIDEO)])
    spans = _record_renders(service, [])
    banners = []

    def both_done():
        if len(queue_service.get_queue(status=QueueItemStatus.ACTIVE)) == 1:
            banners.append(dict(queue_service._comfyui_wait or {}))
        return _completed(queue_service, 2)()

    asyncio.run(_drive(service, both_done))

    first, second = sorted(spans, key=lambda s: s["start"])
    assert second["start"] >= first["end"]  # never overlapping
    # While the second item waited for the slot, the queue said why
    assert {"count": 1, "reason": "all ComfyUI servers for Video are busy"} in banners
    assert queue_service._comfyui_wait is None


def test_processor_routes_each_kind_to_a_server_allowed_to_render_it(service, queue_service, registry):
    cs.update_server("default", {"asset_types": ["image"]})
    video_box = _add(asset_types=["video"])
    image_item, video_item = _item(GenerationType.IMAGE), _item(GenerationType.VIDEO)
    queue_service.add_items([image_item, video_item])
    spans = _record_renders(service, [])

    asyncio.run(_drive(service, _completed(queue_service, 2)))

    assert {s["item"]: s["server"] for s in spans} == {image_item.item_id: "default", video_item.item_id: video_box.id}


def test_items_wait_with_a_banner_when_nothing_can_render_them(service, queue_service, registry):
    cs.update_server("default", {"enabled": False})
    queue_service.add_items([_item(GenerationType.VIDEO)])

    asyncio.run(_drive(service, lambda: queue_service._comfyui_wait is not None))

    assert queue_service._comfyui_wait == {
        "count": 1, "reason": "no enabled ComfyUI server is configured for Video generation"}
    assert len(queue_service.get_queue(status=QueueItemStatus.QUEUED)) == 1  # untouched
    assert service.running_item_ids == set()


def test_offline_server_holds_items_until_it_answers_again(service, queue_service, registry):
    cs.mark_offline("default", seconds=3600)
    queue_service.add_items([_item(GenerationType.VIDEO)])

    asyncio.run(_drive(service, lambda: queue_service._comfyui_wait is not None))

    assert queue_service._comfyui_wait["reason"] == "all ComfyUI servers for Video are offline"
    assert service.running_item_ids == set()


def test_force_start_without_an_eligible_server_is_refused(service, queue_service, registry):
    cs.update_server("default", {"asset_types": ["image"]})
    item = _item(GenerationType.VIDEO)
    queue_service._queue = [item]

    with pytest.raises(RuntimeError, match="no enabled ComfyUI server"):
        asyncio.run(service.force_start_item(item.item_id))
    assert item.status == QueueItemStatus.QUEUED  # nothing changed


def test_force_start_binds_a_server_and_learns_the_prompt(service, queue_service, registry):
    roomy = _add(max_concurrent=2)  # 2 free slots beat the default's 1
    item = _item(GenerationType.VIDEO)
    queue_service._queue = [item]
    seen = {}

    async def fake_render(it):
        seen["server"] = cs.current_server().id
        cs.report_prompt("forced-prompt")
        queue_service.mark_completed(it.item_id, 100)

    service._process_video_generation = fake_render

    async def scenario():
        await service.force_start_item(item.item_id)  # schedules the render ...
        await asyncio.sleep(0.2)                      # ... and stays around for it

    asyncio.run(scenario())

    assert seen["server"] == roomy.id
    assert (item.comfyui_prompt_id, item.comfyui_server_id) == ("forced-prompt", roomy.id)
    assert cs.active_count(roomy.id) == 0  # the slot is released afterwards


# ---------------------------------------------------------------------------
# Configuration API
# ---------------------------------------------------------------------------

@pytest.fixture
def client(registry, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from web_ui.backend.api import comfyui as api

    applied = {}
    monkeypatch.setattr(api, "apply_env_updates", lambda env, attrs: applied.update(env))
    monkeypatch.setattr(api, "_wake_processor", lambda: None)
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app), applied


BASE = "/api/config/comfyui-servers"


def test_api_lists_servers_and_the_asset_catalog(client):
    http, _ = client
    body = http.get(BASE).json()
    assert [s["id"] for s in body["servers"]] == ["default"]
    assert body["default_server_id"] == "default"
    assert [t["value"] for t in body["asset_types"]] == list(cs.ASSET_TYPES)


def test_api_add_edit_and_delete_a_server(client):
    http, applied = client
    created = http.post(BASE, json={
        "url": "http://192.168.1.50:8188/", "name": "Spare box", "max_concurrent": 2,
        "asset_types": ["video", "audio"]})
    assert created.status_code == 201
    server = created.json()
    assert server["url"] == "http://192.168.1.50:8188"
    assert server["asset_types"] == ["video", "audio"]
    assert not server["is_default"]
    assert applied == {}  # an extra server has no .env fields

    edited = http.put(f"{BASE}/{server['id']}", json={"enabled": False, "max_concurrent": 3}).json()
    assert edited["enabled"] is False and edited["max_concurrent"] == 3
    assert edited["name"] == "Spare box" and edited["asset_types"] == ["video", "audio"]

    assert http.delete(f"{BASE}/{server['id']}").status_code == 200
    assert [s["id"] for s in http.get(BASE).json()["servers"]] == ["default"]


def test_api_add_validates_input(client):
    http, _ = client
    assert http.post(BASE, json={}).status_code == 400
    assert http.post(BASE, json={"url": "nope"}).status_code == 400
    assert http.post(BASE, json={"url": "http://192.168.1.50:8188", "max_concurrent": 0}).status_code == 400
    assert http.post(BASE, json={"url": "http://192.168.1.50:8188"}).status_code == 201
    duplicate = http.post(BASE, json={"url": "http://192.168.1.50:8188/"})
    assert duplicate.status_code == 409
    assert "already configured" in duplicate.json()["detail"]


def test_api_editing_the_default_server_writes_its_env_fields(client):
    http, applied = client
    response = http.put(f"{BASE}/default", json={
        "url": "http://127.0.0.1:9000", "max_concurrent": 2, "name": "Local GPU"})
    assert response.status_code == 200
    assert applied == {"COMFY_URL": "http://127.0.0.1:9000", "CONCURRENT_COMFYUI_LIMIT": "2"}
    assert response.json()["is_default"] is True

    http.put(f"{BASE}/default", json={"enabled": False})
    # enabling / asset types are registry fields: nothing new to write to .env
    assert applied == {"COMFY_URL": "http://127.0.0.1:9000", "CONCURRENT_COMFYUI_LIMIT": "2"}


def test_api_rejects_bad_edits_and_deletes(client):
    http, _ = client
    assert http.put(f"{BASE}/nope", json={"enabled": False}).status_code == 404
    assert http.put(f"{BASE}/default", json={"max_concurrent": 0}).status_code == 400
    refused = http.delete(f"{BASE}/default")
    assert refused.status_code == 400 and "cannot be deleted" in refused.json()["detail"]
    assert http.delete(f"{BASE}/nope").status_code == 404


def test_api_status_and_connection_test(client, monkeypatch):
    http, _ = client
    probe = {"online": True, "error": None, "comfyui_version": "0.47.0", "gpus": [],
             "queue_running": 0, "queue_pending": 0}
    monkeypatch.setattr(cs, "probe_server", lambda url, timeout=None: dict(probe))
    status = [{"id": "default", "online": True, "active": 0, "capacity": 1}]
    monkeypatch.setattr(cs, "server_status", lambda: status)

    assert http.get(f"{BASE}/status").json() == {"servers": status}
    # an unsaved URL from the form ...
    assert http.post(f"{BASE}/test", json={"url": "http://192.168.1.50:8188"}).json()["online"] is True
    # ... or a saved server
    assert http.post(f"{BASE}/test", json={"server_id": "default"}).status_code == 200
    assert http.post(f"{BASE}/test", json={"server_id": "nope"}).status_code == 404
    assert http.post(f"{BASE}/test", json={}).status_code == 400


def test_engine_concurrency_limits_apply_live(monkeypatch):
    """The limits live inside a dict, not as module attributes — changing one
    must take effect in the running process."""
    from web_ui.backend.api import config_api

    monkeypatch.setattr(config, "CONCURRENT_GENERATION_LIMITS", {"comfyui": 1, "default": 1})
    monkeypatch.setenv("CONCURRENT_COMFYUI_LIMIT", "1")
    captured = {}
    monkeypatch.setattr(config_api, "update_env_config", lambda updates, env_path: captured.update(updates))

    config_api.apply_env_updates({"CONCURRENT_COMFYUI_LIMIT": "3"}, {})

    assert captured == {"CONCURRENT_COMFYUI_LIMIT": "3"}
    assert config.CONCURRENT_GENERATION_LIMITS["comfyui"] == 3
    assert os.environ["CONCURRENT_COMFYUI_LIMIT"] == "3"


def test_apply_env_updates_is_a_no_op_without_changes(monkeypatch):
    from web_ui.backend.api import config_api

    def boom(*args, **kwargs):
        raise AssertionError("nothing should be written")

    monkeypatch.setattr(config_api, "update_env_config", boom)
    original = config.COMFY_URL
    config_api.apply_env_updates({}, {"COMFY_URL": "http://127.0.0.1:1"})
    assert config.COMFY_URL == original
