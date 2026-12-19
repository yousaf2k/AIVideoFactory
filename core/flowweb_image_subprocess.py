"""
FlowWeb Image Subprocess — standalone Playwright script for Google Flow.

Invoked as a subprocess by core/flowweb_image_generator.py (same isolation
rationale as geminiweb_subprocess: Playwright's sync API cannot run inside
the FastAPI/asyncio process on Windows).

Usage:
    python -m core.flowweb_image_subprocess <prompt> <output_path> [options]

Exit code 0 + prints "SUCCESS:<path>" on success, exit code 1 + "FAILED".

Flow automation contract (https://flow.google.com/, verified live 2026-12-15):
1. The Flow home page is a unified "What should we create?" prompt page;
   projects live under its "Projects" tab (grid of a[href*="/project"] cards
   plus the "New project" button). Project handling mirrors the GeminiWeb chat
   registry: the project-title -> project-URL registry
   (output/flow_project_registry.json) is consulted first; otherwise the
   Projects tab is searched for a card with the title (click to open);
   otherwise a new project is created via that tab's "New project" button.
   Newly created/opened project URLs are registered for future runs. A
   redirect to /about or accounts.google.com means the Google login is gone —
   the run fails with a clear message instead of timing out.
2. Each project has a per-project "Flow Agent" toggle in the prompt bar. When
   the agent is ON, the prompt bar is the agent chat (settings popover gone,
   generations follow the agent's own Image/Video defaults and ignore the
   requested aspect ratio/model/outputs). The automation therefore CLOSES the
   agent side panel (right panel, aria 'Close') and turns the agent OFF
   (button[aria-label="Flow Agent"], aria-pressed true) before generating —
   that restores the classic prompt bar with the 'settings trigger' chip.
3. Generation settings live in the settings popover behind that chip
   (Image/Video tabs, aspect ratio, model, outputs per prompt). Every setting
   is only touched when its current value differs from the requested one —
   the picker state is read first ("already selected -> skip" to save time).
4. Reference images (ingredients) are attached through the '+' add-media
   panel: Flow does not keep local file names, so a known asset is matched
   by its registered reference name (asset registry label) and confirmed
   with 'Add to prompt' — only genuinely new files are uploaded via the
   panel's 'Upload media' file chooser. Flow's 'Uploading image...' modal
   is awaited (and dismissed + retried when stuck) before anything else is
   clicked, because its backdrop blocks every control.
5. The prompt is typed into the Slate contenteditable box and submitted with
   the arrow button; completion is detected by a NEW "Generated image" tile
   that has fully rendered. Tiles are attributed to their worker by matching
   the tile's English aria-label against the prompt's words; prompts written
   in a non-Latin script (e.g. Urdu scene locations inside background-sheet
   prompts) can never match that label, so they are first rendered into
   English label keywords via one LLM call (see _label_hints_for_prompt).
6. With FLOW_PROJECT_CONCURRENCY > 1, sibling workers watch the same grid, so
   "new tile" alone does not mean "my tile": claimed tiles
   (output/flow_tile_claims.json) are skipped, a busy tile matching our
   prompt extends the wait (queued Nano Banana 3 generations often outlast
   FLOWWEB_TIMEOUT), and on timeout a tile is only saved when it is the sole
   unclaimed candidate — otherwise the run fails and retries instead of
   downloading whichever sibling image happened to finish first.
"""
import sys
import os
import re
import time
import unicodedata
from typing import Optional, List

# Ensure project root is on the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config
from core.logger_config import get_logger

logger = get_logger(__name__)

# Model names as shown in Flow's model picker (screenshot/i18n verified)
FLOW_MODEL_CHOICES = ["Nano Banana 2 Lite", "Nano Banana 2.1", "Nano Banana 3"]
# Aspect ratios Flow supports in the settings aspect-ratio menu/dialog
FLOW_ASPECT_RATIOS = [
    "16:9", "4:3", "1:1", "3:4", "9:16",
    "21:9", "3:2", "2:3", "5:4", "4:5",
    "4:1", "1:4", "8:1", "1:8",
]
# Outputs-per-prompt buttons (x1 is Flow's default; we keep it unless told else)
FLOW_OUTPUT_CHOICES = ["x1", "x2", "x3", "x4"]
# Workspace key for generations started without a project title (callers that
# don't pass one). They share one self-healing Flow workspace instead of
# opening the home page (which has no prompt box and would only time out).
DEFAULT_WORKSPACE_KEY = "__flow_default_workspace__"


def _normalize_text(text: str) -> str:
    """Lowercase, collapse whitespace and strip emoji/non-ascii decorations
    ('🍌 Nano Banana 2.1' -> 'nano banana 2.1') for robust label matching."""
    if not text:
        return ""
    text = re.sub(r'[^\x00-\x7F]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip().lower()


# ── Mark + real-click helper ────────────────────────────────────────────────
# Flow's React app ignores synthetic element.click() events dispatched from
# JS (its handlers bind to the pointer-event pipeline), so JS element scans
# only MARK the chosen node and the actual click goes through Playwright's
# real input pipeline. A synthetic click remains as last-resort fallback.
_AVF_MARK = 'data-avf-click'


def _real_click_marked(page, timeout_ms: int = 8000) -> bool:
    sel = f'[{_AVF_MARK}="1"]'
    try:
        page.click(sel, timeout=timeout_ms)
        return True
    except Exception as e:
        logger.debug(f"Real click on marked element failed: {e}")
        try:
            page.evaluate(f"() => document.querySelector('{sel}')?.click()")
            return True
        except Exception:
            return False
    finally:
        try:
            page.evaluate(f"() => document.querySelector('{sel}')?.removeAttribute('{_AVF_MARK}')")
        except Exception:
            pass


def _keyboard_activate_marked(page) -> bool:
    """Focus the marked element and press Enter — native button behaviour
    fires a trusted click without moving the mouse, which sidesteps hover
    tooltips that intercept pointer clicks (e.g. Flow's credit-cost tooltip
    over the settings chip)."""
    sel = f'[{_AVF_MARK}="1"]'
    try:
        focused = page.evaluate(f"""() => {{
            const el = document.querySelector('{sel}');
            if (!el) return false;
            el.focus();
            return document.activeElement === el;
        }}""")
        if not focused:
            return False
        page.keyboard.press('Enter')
        return True
    except Exception as e:
        logger.debug(f"Keyboard activation failed: {e}")
        return False
    finally:
        try:
            page.evaluate(f"() => document.querySelector('{sel}')?.removeAttribute('{_AVF_MARK}')")
        except Exception:
            pass


# ── Per-project concurrency control (file locks, cross-process safe) ────────
# Two locks per project:
# - Generation slots: FLOW_PROJECT_CONCURRENCY slot files allow N parallel
#   generations inside one Flow project (Flow's grid handles concurrent
#   generations natively — that is what x2-x4 outputs do).
# - Settings lock (single slot): serializes the fast phase that must not race
#   between parallel workers — project creation/lookup (first run for a
#   project would otherwise create two Flow projects) and the settings
#   popover through prompt submit (Flow applies settings to future outputs,
#   so a concurrent change could land in the other worker's generation).
_HELD_LOCK_PATH: Optional[str] = None
_HELD_SETTINGS_LOCK: Optional[str] = None
# Steal after 40 min: queue-aware runs (FLOWWEB_BUSY_WAIT_EXTEND) can hold a
# slot well past 15 min, and a time-steal mid-run would let a third worker in.
_LOCK_STALE_SECONDS = 2400
_LOCK_POLL_SECONDS = 3


def _slot_lock_path(project_title: str, slot: int) -> str:
    safe = ''.join(c if c.isalnum() or c in '._-' else '_' for c in project_title)[:80]
    return os.path.join(getattr(config, 'OUTPUT_DIR', 'output'),
                        f'flow_project_lock_{safe}_slot{slot}.lock')


def _settings_lock_path(project_title: str) -> str:
    safe = ''.join(c if c.isalnum() or c in '._-' else '_' for c in project_title)[:80]
    return os.path.join(getattr(config, 'OUTPUT_DIR', 'output'),
                        f'flow_settings_lock_{safe}.lock')


def _lock_holder_dead(lock_path: str) -> bool:
    try:
        with open(lock_path, encoding='utf-8') as f:
            pid = int(f.read().split()[0])
    except Exception:
        return False
    if pid <= 0:
        return True
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return False
        except OSError:
            return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        SYNCHRONIZE = 0x00100000
        h = k32.OpenProcess(SYNCHRONIZE, False, pid)
        if not h:
            return k32.GetLastError() != 5
        res = k32.WaitForSingleObject(h, 0)
        k32.CloseHandle(h)
        return res != 0x102
    except Exception:
        return False


def _try_lock_file(lock_path: str) -> bool:
    """Atomically create a lock file (stealing it when the holder is dead)."""
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {time.time()}".encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            if _lock_holder_dead(lock_path) or (
                    time.time() - os.path.getmtime(lock_path) > _LOCK_STALE_SECONDS):
                logger.warning(f"Stealing stale Flow lock (dead holder): {lock_path}")
                os.remove(lock_path)
                return _try_lock_file(lock_path)
        except OSError:
            pass
        return False
    except OSError as e:
        logger.debug(f"Flow lock open failed ({lock_path}): {e}")
        return True  # proceed best-effort on unexpected FS errors


def _release_lock_file(lock_path: Optional[str]) -> None:
    if not lock_path:
        return
    try:
        os.remove(lock_path)
    except OSError:
        pass


def _acquire_project_lock(project_title: str, timeout: int = 600) -> bool:
    """Grab one of the project's generation slots (re-entrant aware).

    Returns True when a slot is held (or best-effort after the wait times
    out — the caller proceeds unlocked, as before)."""
    global _HELD_LOCK_PATH
    slots = max(1, int(getattr(config, 'FLOW_PROJECT_CONCURRENCY', 2)))
    deadline = time.time() + timeout
    while True:
        if _HELD_LOCK_PATH:
            return True  # already hold a slot in this process
        for slot in range(slots):
            lock_path = _slot_lock_path(project_title, slot)
            if _try_lock_file(lock_path):
                _HELD_LOCK_PATH = lock_path
                logger.info(f"Acquired Flow generation slot {slot + 1}/{slots} for '{project_title}'")
                return True
        if time.time() >= deadline:
            logger.warning(f"Flow generation slots all busy for '{project_title}'; "
                           f"proceeding unlocked after {timeout}s")
            return True
        logger.debug(f"Flow generation slots busy for '{project_title}'; waiting...")
        time.sleep(_LOCK_POLL_SECONDS)


def _release_project_lock(project_title: str) -> None:
    global _HELD_LOCK_PATH
    _release_lock_file(_HELD_LOCK_PATH)
    _HELD_LOCK_PATH = None
    logger.info(f"Released Flow generation slot for '{project_title}'")


def _acquire_settings_lock(project_title: str, timeout: int = 300) -> bool:
    """Serialize project lookup + settings application + submit between the
    project's parallel workers (single slot). Best-effort on timeout."""
    global _HELD_SETTINGS_LOCK
    if _HELD_SETTINGS_LOCK:
        return True
    deadline = time.time() + timeout
    lock_path = _settings_lock_path(project_title)
    while True:
        if _try_lock_file(lock_path):
            _HELD_SETTINGS_LOCK = lock_path
            logger.info(f"Acquired Flow settings lock for '{project_title}'")
            return True
        if time.time() >= deadline:
            logger.warning(f"Flow settings lock wait timed out for '{project_title}'; proceeding unlocked")
            return True
        time.sleep(_LOCK_POLL_SECONDS)


def _release_settings_lock(project_title: str) -> None:
    global _HELD_SETTINGS_LOCK
    _release_lock_file(_HELD_SETTINGS_LOCK)
    _HELD_SETTINGS_LOCK = None
    logger.info(f"Released Flow settings lock for '{project_title}'")


def _other_workers_active(workspace_key: str) -> bool:
    """True when another live process holds one of this workspace's generation
    slots — its tile may complete while we are waiting, so a new ready tile
    cannot simply be assumed to be ours."""
    slots = max(1, int(getattr(config, 'FLOW_PROJECT_CONCURRENCY', 2)))
    for slot in range(slots):
        lock_path = _slot_lock_path(workspace_key, slot)
        if lock_path == _HELD_LOCK_PATH or not os.path.exists(lock_path):
            continue
        try:
            with open(lock_path, encoding='utf-8') as f:
                pid = int(f.read().split()[0])
            if pid != os.getpid() and not _lock_holder_dead(pid):
                return True
        except Exception:
            return True  # unreadable lock: assume a sibling is active
    return False


# ── Project registry (project_title -> project URL) ─────────────────────────

def _registry_path() -> str:
    return os.path.join(getattr(config, 'OUTPUT_DIR', 'output'), 'flow_project_registry.json')


def _registry_get_project_url(project_title: str) -> Optional[str]:
    try:
        import json
        path = _registry_path()
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            url = data.get(project_title)
            if url and '/project' in url:
                return url
    except Exception as e:
        logger.debug(f"Flow registry read failed: {e}")
    return None


def _registry_set_project_url(project_title: str, project_url: str) -> None:
    try:
        from core import json_atomic
        path = _registry_path()
        if project_url and '/project' in project_url:
            def _set(data):
                if not isinstance(data, dict):
                    data = {}
                data[project_title] = project_url.split('?')[0]
                return data

            os.makedirs(os.path.dirname(path), exist_ok=True)
            json_atomic.update_json(path, _set, default={})
            logger.info(f"Registered Flow project: '{project_title}' -> {project_url}")
    except Exception as e:
        logger.debug(f"Flow registry write failed: {e}")


# ── Asset registry (local file name -> Flow asset reference name) ────────────
#
# Flow does not store local file names: assets appear in the list under Flow's
# own titles ('Tea stall outside school' for a generated image), so the only
# reliable lookup key is the reference name registered here. Every successful
# generation registers {src, label} for its output file; attach searches the
# asset list by that label (+ exact img-src match when available) and uploads
# only files with no registry entry.

def _asset_registry_path() -> str:
    return os.path.join(getattr(config, 'OUTPUT_DIR', 'output'), 'flow_asset_registry.json')


def _registry_register_asset(workspace_key: str, filename: str,
                             src: Optional[str], label: Optional[str]) -> None:
    try:
        from core import json_atomic
        path = _asset_registry_path()
        entry = {'label': label or '', 'src': (src or '').split('?')[0]}

        def _set(data):
            if not isinstance(data, dict):
                data = {}
            ws = data.setdefault(workspace_key, {})
            old = ws.get(filename)
            # never clobber a live-registered entry (with src) from backfill
            if old and old.get('src') and not entry['src']:
                return data
            ws[filename] = entry
            return data

        os.makedirs(os.path.dirname(path), exist_ok=True)
        json_atomic.update_json(path, _set, default={})
    except Exception as e:
        logger.debug(f"Flow asset registry write failed: {e}")


def _registry_lookup_asset(workspace_key: str, filename: str) -> Optional[dict]:
    global _ASSET_REGISTRY_BACKFILLED
    try:
        import json
        path = _asset_registry_path()
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            entry = (data.get(workspace_key) or {}).get(filename)
            if entry and (entry.get('label') or entry.get('src')):
                return entry
        # First miss per process: reconstruct entries for assets generated
        # before the registry existed from this subprocess's own log.
        if not _ASSET_REGISTRY_BACKFILLED:
            _ASSET_REGISTRY_BACKFILLED = True
            _backfill_asset_registry()
            if os.path.exists(path):
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                entry = (data.get(workspace_key) or {}).get(filename)
                if entry and (entry.get('label') or entry.get('src')):
                    return entry
    except Exception as e:
        logger.debug(f"Flow asset registry read failed: {e}")
    return None


_ASSET_REGISTRY_BACKFILLED = False

# Log signatures (formats have drifted across versions — keep them tolerant)
_LOG_RUN_START_RE = re.compile(r'Generating image \(FlowWeb subprocess\): (.+)$')
_LOG_PROMPT_RE = re.compile(r'Prompt: (.*)\.\.\.$')
_LOG_WORKSPACE_RE = re.compile(r"Flow workspace: '(.+)'$")
_LOG_DETECT_RE = re.compile(r"New Flow image detected \(.*label='(.*)'\)$")
# timeout fallback accepts the newest tile instead — also a valid detection
_LOG_FALLBACK_DETECT_RE = re.compile(r"falling back to newest candidate \(label='(.*)'\)$")
_LOG_GENERATED_RE = re.compile(r'Generated \(FlowWeb\): (.+?) \([\d,]+ bytes\)$')


def _backfill_asset_registry() -> None:
    """One-time bridge for assets generated before the registry existed:
    reconstruct (workspace, file) -> label pairs from the subprocess log.

    Parallel workers interleave their detection lines, so each 'Generated'
    line is paired with the pending detection whose label best matches that
    run's own prompt (word overlap, like the tile matcher); recency breaks
    ties, and leftover detections with no Generated line are dropped."""
    import glob as _glob
    log_dir = getattr(config, 'LOG_DIR', 'logs')
    # RotatingFileHandler: .2 oldest, .1, then the live .log — parse in
    # chronological order so newer generations overwrite older ones
    paths = [p for p in (
        os.path.join(log_dir, 'flowweb_image_subprocess.log.2'),
        os.path.join(log_dir, 'flowweb_image_subprocess.log.1'),
        os.path.join(log_dir, 'flowweb_image_subprocess.log'),
    ) if os.path.exists(p)]
    if not paths:
        return

    last_run_path = None       # most recent run-start path awaiting its prompt
    run_prompts = {}           # output_path -> prompt snippet
    pending = []               # [(label, seq)] detections awaiting pairing
    workspace = None
    seq = 0
    found = {}                 # workspace -> {filename: label}

    def word_overlap(prompt: str, label: str) -> float:
        p = set(_normalize_words(prompt))
        words = _normalize_words(label)
        if not p or not words:
            return 0.0
        return sum(1 for w in words if w in p) / len(words)

    for path in paths:
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                for line in f:
                    m = _LOG_WORKSPACE_RE.search(line)
                    if m:
                        workspace = m.group(1)
                        continue
                    m = _LOG_RUN_START_RE.search(line)
                    if m:
                        last_run_path = m.group(1).strip()
                        run_prompts.setdefault(last_run_path, None)
                        continue
                    m = _LOG_PROMPT_RE.search(line)
                    if m and last_run_path and run_prompts.get(last_run_path) is None:
                        run_prompts[last_run_path] = m.group(1)
                        continue
                    m = _LOG_DETECT_RE.search(line) or _LOG_FALLBACK_DETECT_RE.search(line)
                    if m:
                        seq += 1
                        pending.append((m.group(1), seq))
                        continue
                    m = _LOG_GENERATED_RE.search(line)
                    if m and workspace and pending:
                        out_path = m.group(1).strip()
                        prompt = run_prompts.get(out_path) or ''
                        best_i, best_key = -1, (-1.0, -1)
                        for i, (label, label_seq) in enumerate(pending):
                            overlap = word_overlap(prompt, label) if prompt else 0.5
                            key = (overlap, label_seq)
                            if key > best_key:
                                best_i, best_key = i, key
                        label = pending.pop(best_i)[0]
                        found.setdefault(workspace, {})[os.path.basename(out_path)] = label
        except OSError:
            continue

    if not found:
        return
    for ws, files in found.items():
        for filename, label in files.items():
            _registry_register_asset(ws, filename, src=None, label=label)
    logger.info(f"Flow asset registry backfill: {sum(len(v) for v in found.values())} "
                f"generation(s) recovered from logs")


# ── Tile claim registry (cross-process: which worker owns which tile) ────────
# With FLOW_PROJECT_CONCURRENCY > 1 every worker's poll sees every new tile in
# the shared project grid. output/flow_tile_claims.json records which process
# claimed which tile src, so a worker never downloads a tile its sibling
# already took (and never saves an image the true owner is still waiting for).
# Claims are stolen when the holder dies or after _CLAIM_STALE_SECONDS.

_CLAIM_STALE_SECONDS = 1800


def _tile_claims_path() -> str:
    return os.path.join(getattr(config, 'OUTPUT_DIR', 'output'), 'flow_tile_claims.json')


def _try_claim_tile(src_prefix: str, output_path: Optional[str],
                    workspace_key: str) -> bool:
    """Atomically register src -> this process. Returns False when a live
    process still holds the claim (that tile is theirs — keep waiting).
    Best-effort: registry errors never block a generation."""
    if not src_prefix:
        return True
    outcome = {'claimed': True}
    try:
        from core import json_atomic
        path = _tile_claims_path()

        def _claim(data):
            if not isinstance(data, dict):
                data = {}
            now = time.time()
            # Prune dead weight (finished tombstones older than the window)
            for k in [k for k, v in data.items()
                      if not isinstance(v, dict) or now - v.get('ts', 0) > _CLAIM_STALE_SECONDS]:
                del data[k]
            old = data.get(src_prefix)
            if (old and isinstance(old, dict) and old.get('pid') != os.getpid()
                    and now - old.get('ts', 0) < _CLAIM_STALE_SECONDS
                    and not _lock_holder_dead(int(old.get('pid') or 0))):
                outcome['claimed'] = False
                return json_atomic.NO_WRITE  # sibling's live claim
            data[src_prefix] = {'pid': os.getpid(), 'ts': now,
                                'out': output_path or '', 'ws': workspace_key}
            return data

        os.makedirs(os.path.dirname(path), exist_ok=True)
        json_atomic.update_json(path, _claim, default={})
        return outcome['claimed']
    except Exception as e:
        logger.debug(f"Tile claim failed ({src_prefix}): {e}")
        return True


def _tile_claimed_by_other(src_prefix: str) -> bool:
    """True when another live process has claimed this tile recently."""
    if not src_prefix:
        return False
    try:
        import json
        path = _tile_claims_path()
        if not os.path.exists(path):
            return False
        with open(path, encoding='utf-8') as f:
            entry = (json.load(f) or {}).get(src_prefix)
        if not isinstance(entry, dict) or entry.get('pid') == os.getpid():
            return False
        if time.time() - entry.get('ts', 0) >= _CLAIM_STALE_SECONDS:
            return False
        return not _lock_holder_dead(int(entry.get('pid') or 0))
    except Exception:
        return False


# ── Browser helpers ──────────────────────────────────────────────────────────

def _create_browser_context(playwright_instance, profile_dir=None):
    """Persistent browser context sharing the GeminiWeb Google-login profile."""
    chrome_profile = profile_dir or getattr(config, 'GEMINIWEB_CHROME_PROFILE', None)
    if not chrome_profile:
        chrome_profile = os.path.join(getattr(config, 'OUTPUT_DIR', 'output'), 'chrome_profile')
    os.makedirs(chrome_profile, exist_ok=True)

    browser_type_name = getattr(config, 'PLAYWRIGHT_BROWSER', 'chromium').lower()
    channel = getattr(config, 'PLAYWRIGHT_CHANNEL', 'chrome')

    if browser_type_name == "firefox":
        browser_type = playwright_instance.firefox
        channel = None
    elif browser_type_name == "webkit":
        browser_type = playwright_instance.webkit
        channel = None
    else:
        browser_type = playwright_instance.chromium
        valid_chromium_channels = ["chrome", "chrome-beta", "chrome-dev", "chrome-canary",
                                   "msedge", "msedge-beta", "msedge-dev", "msedge-canary"]
        if channel not in valid_chromium_channels:
            channel = None

    logger.info(f"Using browser: {browser_type_name}, channel: {channel}, profile: {chrome_profile}")

    if browser_type_name == "chromium":
        launch_args = [
            '--disable-blink-features=AutomationControlled',
            '--disable-session-crashed-bubble',
            '--no-first-run',
            '--no-default-browser-check',
        ]
    else:
        launch_args = []

    context = browser_type.launch_persistent_context(
        user_data_dir=chrome_profile,
        headless=False,
        channel=channel if channel else None,
        args=launch_args,
        viewport={'width': 1440, 'height': 960},
        ignore_default_args=['--enable-automation'],
        accept_downloads=True,
    )
    return context


def _dismiss_overlays(page):
    """Best-effort dismissal of promo banners / intro dialogs that block the
    prompt bar (announcement carousel, 'Nano Banana Pro' intro, cookie consent)."""
    dismiss_texts = ["Try now", "Got it", "Accept all", "I agree", "Accept", "Continue", "OK"]
    for sel in (
        'button[aria-label*="Dismiss" i]',
        'button[aria-label*="Close" i]',
    ):
        try:
            for btn in page.query_selector_all(sel)[:3]:
                if btn.is_visible():
                    btn.click()
                    time.sleep(1)
        except Exception:
            continue
    for text in dismiss_texts:
        try:
            for btn in page.query_selector_all(f'button:has-text("{text}")')[:3]:
                if btn.is_visible():
                    btn.click()
                    time.sleep(1)
                    break
        except Exception:
            continue


def _wait_for_prompt_box(page, timeout_s: int = 20):
    """Wait until the project prompt bar (Slate contenteditable) is usable."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            box = page.query_selector('div[contenteditable="true"][data-slate-editor="true"], '
                                      'div[role="textbox"][contenteditable="true"], '
                                      'div[contenteditable="true"]')
            if box and box.is_visible():
                return box
        except Exception:
            pass
        time.sleep(1)
    return None


def _open_project_by_url(page, project_url: str) -> bool:
    """Navigate to a registered project URL and verify it actually loaded."""
    try:
        page.goto(project_url, wait_until='domcontentloaded', timeout=45000)
        time.sleep(6)
        if _wait_for_prompt_box(page, timeout_s=15):
            return True
        logger.debug(f"Registered Flow project URL did not load a project: {project_url}")
    except Exception as e:
        logger.debug(f"Failed to open Flow project URL {project_url}: {e}")
    return False


# ── Flow home page navigation (post-2026-12 redesign) ────────────────────────
# The home page is the unified prompt page ("Hi ...! What should we create?");
# projects live under its "Projects" tab pill (role=tab, home-tab-pill class).

def _in_flow_app(page) -> bool:
    """True when the browser shows the logged-in Flow app (not the /about
    landing page and not a Google sign-in wall)."""
    try:
        url = page.url or ''
        if 'accounts.google.com' in url:
            return False
        if 'flow.google.com' not in url:
            return False
        if '/about' in url:
            # Logged-in users can still reach the marketing page; the app is
            # one "Create with Google Flow" click away.
            try:
                btn = page.locator('button:has-text("Create with Google Flow")').first
                if btn.is_visible(timeout=3000):
                    btn.click()
                    time.sleep(8)
            except Exception:
                pass
            url = page.url or ''
            return ('flow.google.com' in url and 'accounts.google.com' not in url
                    and '/about' not in url)
        return True
    except Exception:
        return False


def _login_lost_message() -> str:
    profile = getattr(config, 'GEMINIWEB_CHROME_PROFILE', 'output profile')
    return ("Google login is missing in the Flow browser profile. Open the "
            f"automation browser once and sign in (profile: {profile}); "
            "the session persists for later runs.")


def _go_to_projects_tab(page, timeout_s: int = 15) -> bool:
    """From the Flow home page, switch to the 'Projects' tab so project cards
    and the 'New project' button are rendered."""
    if page.locator('a[href*="/project"], .projects-grid-new-project-button').count():
        return True  # already on the projects grid
    try:
        tab = page.locator('button[role="tab"]:has-text("Projects")').first
        if not tab.is_visible(timeout=8000):
            raise RuntimeError("Projects tab pill not visible")
        tab.click()
    except Exception as e:
        logger.debug(f"Projects tab click failed: {e}")
        # Fallback: the tab label text
        try:
            page.get_by_text("Projects", exact=True).first.click()
        except Exception as e2:
            logger.warning(f"Could not open the Flow Projects tab ({e}/{e2})")
            return False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if page.locator('.projects-grid-new-project-button, a[href*="/project"]').count():
                return True
        except Exception:
            pass
        time.sleep(1)
    logger.warning("Projects grid did not render after opening the Projects tab")
    return False


def _open_existing_project_card(page, project_title: str) -> bool:
    """On the Flow home page's Projects tab, find the project card titled
    project_title and click it (requirement: open existing projects by
    clicking). Cards are a[href*="/project"] anchors with the title text."""
    target = _normalize_text(project_title)
    if not target:
        return False

    if not _go_to_projects_tab(page):
        return False

    candidates = page.locator('a[href*="/project"]')
    try:
        count = candidates.count()
    except Exception:
        count = 0
    if not count:
        # Fallback: case-insensitive has-text scan
        candidates = page.locator(f':has-text("{project_title}")')
        try:
            count = candidates.count()
        except Exception:
            count = 0

    for i in range(min(count, 15)):
        try:
            el = candidates.nth(i)
            if not el.is_visible():
                continue
            text = _normalize_text(el.inner_text() or '')
            if text and target not in text and text not in target:
                continue
            logger.info(f"Found existing Flow project card for '{project_title}'. Clicking...")
            el.click()
            time.sleep(5)
            if _wait_for_prompt_box(page, timeout_s=20):
                if '/project' in page.url:
                    _registry_set_project_url(project_title, page.url)
                return True
            # Click did not open a project; continue with next candidate
        except Exception as e:
            logger.debug(f"Project card candidate {i} failed: {e}")
            continue
    return False


def _create_new_project(page, project_title: str) -> bool:
    """Click 'New project' on the Flow home page's Projects tab and wait for
    the project editor. The project is renamed to project_title (Flow
    defaults to names like 'Oct 16 - 12:57') and the URL registered under
    project_title."""
    logger.info("Creating a new Flow project...")
    if not _go_to_projects_tab(page):
        return False

    clicked = False
    for sel in (
        '.projects-grid-new-project-button',
        'button:has-text("New project")',
        'a:has-text("New project")',
        'div[role="button"]:has-text("New project")',
        ':text("New project")',
    ):
        try:
            loc = page.locator(sel).first
            if loc.is_visible():
                loc.click()
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        logger.error("'New project' button not found on the Flow Projects tab")
        return False

    # Wait for the project editor to open (URL gains /project/<id>)
    try:
        page.wait_for_url('**/project/**', timeout=30000)
    except Exception:
        pass
    time.sleep(4)

    if _wait_for_prompt_box(page, timeout_s=25):
        if '/project' in page.url:
            _registry_set_project_url(project_title, page.url)
        _rename_flow_project(page, project_title)
        return True
    logger.error("New Flow project did not open a prompt box")
    return False


# Flow's header project-name input (top-left corner). New projects default to
# timestamp names like 'Oct 16 - 12:57'. In the 2026-12 UI the name is text;
# renaming goes through the header 'More options for the project' menu ->
# 'Rename' dialog.
_PROJECT_NAME_INPUT_SEL = 'input[aria-label="Editable text"]'
_PROJECT_OPTIONS_SEL = 'button[aria-label="More options for the project"]'
_AUTO_NAME_RE = re.compile(r'^[a-z]{3} \d{1,2} - \d{1,2}:\d{2}$', re.IGNORECASE)


def _read_project_name(page) -> Optional[str]:
    try:
        value = page.evaluate("""(sel) => {
            const el = document.querySelector(sel);
            return el ? el.value : null;
        }""", _PROJECT_NAME_INPUT_SEL)
        return (value or '').strip() or None
    except Exception:
        return None


def _close_rename_dialog(page) -> None:
    for _ in range(2):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        time.sleep(0.8)
    _close_stray_overlays(page, max_presses=2)


def _open_rename_dialog(page) -> Optional[str]:
    """Open the header project menu's 'Rename' dialog. Returns the current
    project name from the dialog input (None when unavailable). The dialog is
    left open for the caller to fill."""
    try:
        btn = page.locator(_PROJECT_OPTIONS_SEL).first
        if not btn.is_visible(timeout=6000):
            return None
        btn.click()
        time.sleep(1.2)
        item = page.locator(
            '[role="menuitem"]:has-text("Rename"), '
            '.cdk-overlay-container button:has-text("Rename"), '
            '.mat-mdc-menu-panel :text("Rename")'
        ).first
        if not item.is_visible(timeout=5000):
            page.keyboard.press("Escape")
            return None
        item.click()
        time.sleep(1.5)
        for sel in ('[role="dialog"] input[type="text"]', '[role="dialog"] input',
                    '.cdk-overlay-pane input', 'dialog input', _PROJECT_NAME_INPUT_SEL):
            try:
                inp = page.locator(sel).first
                if inp.is_visible(timeout=2500):
                    return (inp.input_value() or '').strip() or ''
            except Exception:
                continue
        page.keyboard.press("Escape")
    except Exception as e:
        logger.debug(f"Rename dialog open failed: {e}")
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
    return None


def _rename_flow_project(page, project_title: str, only_auto_names: bool = False) -> bool:
    """Set the Flow project name to project_title.

    Two UIs are supported: the legacy header input (input[aria-label='Editable
    text']) and the 2026-12 flow (header 'More options for the project' menu
    -> 'Rename' dialog). only_auto_names=True only renames when the current
    name is one of Flow's auto-generated timestamp names ('Oct 16 - 12:57'),
    so user-chosen names are never overwritten on later runs."""
    if not project_title:
        return False

    # ── Legacy header-input path ──
    current = _read_project_name(page)
    if current is not None:
        try:
            if current == project_title:
                logger.debug(f"Flow project already named '{project_title}'")
                return True
            if only_auto_names and not _AUTO_NAME_RE.match(current):
                logger.debug(f"Keeping user-set Flow project name '{current}'")
                return False
            loc = page.locator(_PROJECT_NAME_INPUT_SEL).first
            loc.wait_for(state='visible', timeout=8000)
            loc.click()
            loc.fill(project_title)
            page.keyboard.press('Enter')
            time.sleep(1.5)
            try:
                box = page.query_selector('div[contenteditable="true"]')
                if box:
                    box.click(position={"x": 5, "y": 5})
            except Exception:
                page.keyboard.press('Escape')
            time.sleep(1)
            verified = _read_project_name(page)
            if verified == project_title:
                logger.info(f"Renamed Flow project to '{project_title}'")
                return True
            logger.warning(f"Flow project rename did not verify (shows '{verified}')")
            return False
        except Exception as e:
            logger.debug(f"Legacy project rename failed: {e}")

    # ── 2026-12 path: header menu -> Rename dialog ──
    current = _open_rename_dialog(page)
    if current is None:
        logger.debug("No rename surface found; skipping rename")
        return False
    try:
        if (current or '').strip() == project_title:
            logger.debug(f"Flow project already named '{project_title}'")
            return True
        if only_auto_names and not _AUTO_NAME_RE.match(current or ''):
            logger.debug(f"Keeping user-set Flow project name '{current}'")
            return False

        inp = page.locator('[role="dialog"] input, .cdk-overlay-pane input, '
                           'dialog input').first
        inp.click(timeout=5000)
        inp.fill(project_title)
        time.sleep(0.3)
        page.keyboard.press('Enter')
        time.sleep(1.2)
        # The dialog may stay open behind a confirm button
        for text in ("Save", "Confirm", "Rename", "Done", "OK"):
            try:
                b = page.locator(f'[role="dialog"] button:has-text("{text}"), '
                                 f'.cdk-overlay-pane button:has-text("{text}")').first
                if b.is_visible(timeout=1500):
                    b.click()
                    time.sleep(1)
                    break
            except Exception:
                continue
    except Exception as e:
        logger.debug(f"Dialog rename failed: {e}")
    finally:
        _close_rename_dialog(page)

    # Verify by reopening the dialog and reading the input value
    verified = _open_rename_dialog(page)
    ok = verified is not None and (verified or '').strip() == project_title
    if verified is not None:
        _close_rename_dialog(page)
    if ok:
        logger.info(f"Renamed Flow project to '{project_title}'")
    else:
        logger.warning(f"Flow project rename did not verify (shows '{verified}')")
    return ok


def _ensure_flow_project(page, project_title: str) -> bool:
    """1. Open registered project URL. 2. Click the existing project card on
    the home page's Projects tab. 3. Create a new project. Returns True when
    a project with a usable prompt bar is open. Empty titles share
    DEFAULT_WORKSPACE_KEY."""
    flow_url = getattr(config, 'FLOWWEB_URL', 'https://flow.google.com/')
    project_title = project_title or DEFAULT_WORKSPACE_KEY

    saved_url = _registry_get_project_url(project_title)
    if saved_url and _open_project_by_url(page, saved_url):
        logger.info(f"Opened registered Flow project for '{project_title}' (skipped home)")
        # Heal workspaces created before renaming existed (auto timestamp names)
        _rename_flow_project(page, project_title, only_auto_names=True)
        return True
    if saved_url:
        logger.info(f"Registered Flow project for '{project_title}' is gone; searching home page")

    logger.info(f"Navigating to {flow_url}")
    page.goto(flow_url, wait_until='domcontentloaded', timeout=45000)
    time.sleep(6)
    _dismiss_overlays(page)

    if not _in_flow_app(page):
        logger.error(_login_lost_message())
        return False

    if _open_existing_project_card(page, project_title):
        logger.info(f"Opened existing Flow project '{project_title}' by clicking its card")
        return True

    return _create_new_project(page, project_title)


# ── Flow Agent mode (per-project toggle) ─────────────────────────────────────
# Flow projects open with the "Flow Agent" ON by default: the prompt bar
# becomes the agent chat and a side panel shows the conversation, while the
# classic settings chip disappears — generations would then follow the
# agent's own Image/Video defaults instead of the requested ones. Closing the
# side panel (aria 'Close', right_panel_close) and switching the agent off
# (button[aria-label="Flow Agent"]) restores the classic prompt bar.

_AGENT_SWITCH_SEL = 'button[aria-label="Flow Agent"]'
_AGENT_PANEL_CLOSE_SEL = 'button.right_panel_close, button[aria-label="Close"][class*="right_panel"]'
_SETTINGS_CHIP_SEL = 'button.settings-trigger-button, button[aria-label="Settings trigger" i]'


def _agent_panel_open(page) -> bool:
    try:
        return page.locator(_AGENT_PANEL_CLOSE_SEL).first.is_visible(timeout=2000)
    except Exception:
        return False


def _close_agent_panel(page) -> bool:
    if not _agent_panel_open(page):
        return False
    try:
        page.locator(_AGENT_PANEL_CLOSE_SEL).first.click(timeout=8000)
        time.sleep(2)
        logger.info("Closed the Flow Agent side panel")
        return True
    except Exception as e:
        logger.debug(f"Agent panel close failed: {e}")
        return False


def _agent_switch_on(page) -> Optional[bool]:
    """True/False when the Flow Agent toggle is rendered (pressed state),
    None when it is absent (agent panel open hides the prompt bar)."""
    try:
        btn = page.locator(_AGENT_SWITCH_SEL).first
        if not btn.is_visible(timeout=3000):
            return None
        if btn.get_attribute('aria-pressed') is not None:
            return btn.get_attribute('aria-pressed') == 'true'
        cls = btn.get_attribute('class') or ''
        if 'checked' in cls:
            return True
        icon = (btn.inner_text() or '').strip().lower()
        return 'spark_off' not in icon and 'spark' in icon
    except Exception:
        return None


def _ensure_agent_off(page, attempts: int = 2) -> bool:
    """Leave the project in classic mode: agent side panel closed and the
    Flow Agent switch OFF, so the 'settings trigger' chip (and with it the
    settings popover) is available. Returns True when the settings chip is
    visible afterwards."""
    for attempt in range(attempts):
        _close_agent_panel(page)
        state = _agent_switch_on(page)
        if state:
            try:
                page.locator(_AGENT_SWITCH_SEL).first.click(timeout=8000)
                logger.info("Switched the Flow Agent OFF (classic prompt mode)")
                time.sleep(2.5)
            except Exception as e:
                logger.warning(f"Flow Agent switch click failed: {e}")
        # Success criterion: the classic settings chip is back in the prompt bar
        try:
            if page.locator(_SETTINGS_CHIP_SEL).first.is_visible(timeout=8000):
                return True
        except Exception:
            pass
        time.sleep(1.5)
    # The chip is how every later phase finds its controls; without it the
    # run cannot honour the requested settings.
    chip = False
    try:
        chip = page.locator(_SETTINGS_CHIP_SEL).first.is_visible(timeout=3000)
    except Exception:
        pass
    if not chip:
        logger.warning("Flow settings chip not visible after agent-off enforcement; "
                       "settings may stay at project defaults")
    return chip


# ── Settings popover ─────────────────────────────────────────────────────────

_OPEN_SETTINGS_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  // The settings chip lives in the prompt bar (aria-label 'Settings trigger')
  // and shows the model name plus the outputs count ('Nano Banana 2.1 x1').
  const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
  const matches = buttons.filter(b => {
    if (!b.offsetParent && b.getClientRects().length === 0) return false; // not rendered
    const t = norm(b.textContent);
    const aria = norm(b.getAttribute('aria-label') || '');
    if (aria.includes('settings trigger') || aria === 'settings') return true;
    if (/\bnano banana\b/.test(t) || /\bveo\b/.test(t)) return true;
    if (/\bx[1-4]\b/.test(t) && t.length <= 24) return true;
    return false;
  });
  if (!matches.length) return false;
  // Prefer the last match (prompt-bar chip) over any lookalike elsewhere;
  // mark it — the real click happens through Playwright's input pipeline.
  matches[matches.length - 1].setAttribute('data-avf-click', '1');
  return true;
}"""

_SETTINGS_OPEN_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  // The settings popover ALWAYS renders inside the CDK overlay container.
  // Page-wide heuristics false-positive on the editor behind it (the header
  // 'Images' filter segment plus any video tile footer look exactly like the
  // popover's Image/Video tabs) — that made this check pass while the popover
  // was never open, so no setting was ever applied.
  const oc = document.querySelector('.cdk-overlay-container');
  if (!oc) return false;
  const visible = Array.from(oc.querySelectorAll('button, div[role="button"], div[role="radio"]'))
    .filter(e => e.offsetParent && e.getClientRects().length > 0);
  if (!visible.length) return false;
  const labels = Array.from(oc.querySelectorAll('div, span, h2, h3, label'))
    .filter(e => e.offsetParent && e.getClientRects().length > 0)
    .map(e => norm(e.textContent));
  if (labels.some(t => t.includes('aspect ratio') || t.includes('outputs per prompt'))) return true;
  // The popover renders no section labels — detect it by its controls:
  // aspect-ratio chips, outputs x1-x4 buttons, Image/Video tabs, or the
  // credit line that only this popover shows.
  if (labels.some(t => t.includes('generating will use'))) return true;
  const btns = visible.map(e => norm(e.textContent));
  const endsWithAny = (list) => btns.some(t => list.some(w => t === w || t.endsWith(w)));
  const hasArTrigger = visible.some(e =>
    (e.classList && e.classList.contains('aspect-ratio-menu-trigger')) ||
    norm(e.getAttribute('aria-label') || '').startsWith('aspect ratio'));
  const arCount = ['16:9', '4:3', '1:1', '3:4', '9:16'].filter(ar => btns.some(t => t === ar || t.endsWith(ar))).length;
  const outCount = ['x1', 'x2', 'x3', 'x4'].filter(x => btns.includes(x)).length;
  const hasTabs = endsWithAny(['image']) && endsWithAny(['video']);
  return hasArTrigger || arCount >= 3 || outCount >= 3 || hasTabs;
}"""


def _settings_popover_open(page) -> bool:
    try:
        return page.evaluate(_SETTINGS_OPEN_JS)
    except Exception:
        return False


def _open_settings_popover(page, attempts: int = 3) -> bool:
    """Open the settings popover from the prompt-bar chip. Returns True when
    the popover content (aspect ratio / outputs labels) is visible. The chip
    carries a hover tooltip that intercepts pointer clicks, so the marked
    chip is activated via keyboard (focus + Enter) first."""
    if _settings_popover_open(page):
        return True
    for attempt in range(attempts):
        try:
            if not page.evaluate(_OPEN_SETTINGS_JS):
                logger.debug("Settings chip not found in prompt bar")
            else:
                if not _keyboard_activate_marked(page):
                    _real_click_marked(page)
            time.sleep(2)
            if _settings_popover_open(page):
                return True
        except Exception as e:
            logger.debug(f"Open settings attempt {attempt + 1} failed: {e}")
        time.sleep(1.5)
    return False


def _close_settings_popover(page):
    try:
        page.keyboard.press("Escape")
        time.sleep(1)
        # Click elsewhere to be sure (popover may ignore Escape)
        if _settings_popover_open(page):
            try:
                box = page.query_selector('div[contenteditable="true"]')
                if box:
                    box.click(position={"x": 5, "y": 5})
            except Exception:
                pass
            time.sleep(1)
            if _settings_popover_open(page):
                page.keyboard.press("Escape")
    except Exception:
        pass


# Element-state scan for the popover controls. Returns buttons with their
# labels plus selected-state hints so each setting is only clicked when its
# value actually differs ("already selected -> don't change; save time").
# The scan is scoped to the open CDK overlay when one is up: the project
# editor's header filter segments (All media / Images / Characters / Scenes)
# carry the same 'image'/'video' texts as the popover's tabs, and an
# unscoped scan used to mark the header button instead — closing the popover.
_POPOVER_CONTROLS_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  // Strict overlay scoping: when the popover is not open there is nothing to
  // scan — page-wide results (header filter segments, tile footers) only
  // produced phantom controls that closed the popover or clicked the page.
  const oc = document.querySelector('.cdk-overlay-container');
  if (!oc) return [];
  const nodes = Array.from(oc.querySelectorAll('button, div[role="button"], div[role="radio"], div[role="menuitemradio"], [aria-pressed], [role="option"], [role="menuitem"]'));
  return nodes
    .filter(e => e.offsetParent && e.getClientRects().length > 0)
    .map(e => {
      const cls = (e.className && e.className.baseVal !== undefined) ? e.className.baseVal : (e.className || '');
      // Selected-state styling (mat-button-toggle-checked) sits on the
      // mat-button-toggle wrapper, not on the inner button.
      let parent = e.parentElement, pcls = '';
      for (let i = 0; i < 2 && parent; i++) {
        pcls += ' ' + String(parent.className || '').toLowerCase();
        parent = parent.parentElement;
      }
      return {
        text: norm(e.textContent).slice(0, 80),
        aria: norm(e.getAttribute('aria-label') || ''),
        haspopup: norm(e.getAttribute('aria-haspopup') || ''),
        pressed: e.getAttribute('aria-pressed'),
        checked: e.getAttribute('aria-checked'),
        state: e.getAttribute('data-state') || '',
        cls: String(cls).toLowerCase(),
        pcls: pcls.trim(),
      };
    });
}"""


def _selected_hint(ctrl) -> bool:
    """Heuristic: is this toggle/chip currently selected/active?"""
    if ctrl.get('pressed') == 'true' or ctrl.get('checked') == 'true':
        return True
    if ctrl.get('state') == 'checked' or ctrl.get('state') == 'active':
        return True
    cls = (ctrl.get('cls', '') + ' ' + ctrl.get('pcls', ''))
    return any(marker in cls for marker in ('selected', 'active', 'checked', 'bg-white', 'bg-primary'))


def _control_text_matches(ctrl: dict, wanted: str) -> bool:
    """Exact or suffix match — mat-button-toggle text carries icon ligature
    prefixes concatenated WITHOUT a space ('crop_16_916:9', 'imageimage'),
    so 'endswith(wanted)' is the reliable matcher."""
    text = ctrl.get('text') or ''
    return text == wanted or text.endswith(wanted)


def _find_control(controls, predicate):
    matches = [c for c in controls if predicate(c)]
    return matches[0] if matches else None


_CLICK_MARKED_BY_TEXT_JS = r"""(wanted) => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  // Strict overlay scoping (see _POPOVER_CONTROLS_JS): header filter segments
  // share the popover tabs' texts and must never be clicked instead.
  const oc = document.querySelector('.cdk-overlay-container');
  if (!oc) return false;
  const nodes = Array.from(oc.querySelectorAll('button, div[role="button"], div[role="radio"], [role="menuitemradio"]'));
  const vis = nodes.filter(e => e.offsetParent && e.getClientRects().length > 0);
  // Suffix match: mat-button-toggle text carries concatenated icon ligature
  // prefixes ('crop_16_916:9'); outputs are exact ('x1').
  const match = vis.find(e => {
    const t = norm(e.textContent);
    return t === wanted || t.endsWith(wanted);
  });
  if (!match) return false;
  match.setAttribute('data-avf-click', '1');
  return true;
}"""


def _click_popover_button(page, ctrl) -> bool:
    """Click a scanned popover control by its visible text (suffix-tolerant)
    through the real input pipeline."""
    wanted = (ctrl.get('text') or '').strip()
    if not wanted:
        return False
    try:
        if not page.evaluate(_CLICK_MARKED_BY_TEXT_JS, wanted):
            logger.debug(f"Popover control '{wanted}' not found for click")
            return False
        return _real_click_marked(page, timeout_ms=5000)
    except Exception as e:
        logger.debug(f"Click popover control '{wanted}' failed: {e}")
        return False


def _log_agent_state(page):
    """Sanity log inside the settings popover: the Flow Agent was enforced
    off before this point — confirm the switch (or its absence) agrees."""
    try:
        btn = page.locator(_AGENT_SWITCH_SEL).first
        if btn.is_visible(timeout=2000):
            state = btn.get_attribute('aria-pressed')
            if state == 'true':
                logger.warning("Flow Agent switch is ON inside settings phase "
                               "(settings popover may not be reachable)")
            else:
                logger.info(f"Flow Agent is off (aria-pressed={state}) — classic prompt mode")
            return
    except Exception:
        pass
    logger.info("Flow Agent switch not visible (classic prompt bar)")


def _select_media_type_image(page, controls) -> bool:
    """Make sure the Image tab (not Video) is active in the popover."""
    def is_tab(c):
        return (_control_text_matches(c, 'image') or _control_text_matches(c, 'video'))

    image_ctrl = _find_control(controls, lambda c: _control_text_matches(c, 'image'))
    video_ctrl = _find_control(controls, lambda c: _control_text_matches(c, 'video'))
    if image_ctrl is None:
        logger.debug("Image/Video tabs not found in settings popover")
        return True  # nothing to do; Image may be the only mode available

    if _selected_hint(image_ctrl):
        logger.info("Flow media type already 'Image'; skipping")
        return True
    if not video_ctrl or not _selected_hint(video_ctrl):
        # Image state unreadable AND Video not provably active — clicking an
        # unknown tab used to close the settings popover and lose every other
        # setting. Leave the tabs untouched (Image is Flow's default).
        logger.debug("Media type state unclear; leaving Image/Video tabs untouched")
        return True
    logger.info("Selecting Flow media type: Image")
    if _click_popover_button(page, image_ctrl):
        time.sleep(1.5)
        if video_ctrl and _selected_hint(video_ctrl):
            logger.warning("Image tab click did not register")
        return True
    return False


_ASPECT_RATIO_TOKEN_RE = re.compile(r'(?<!\d)(\d+:\d+)(?!\d)')

_MARK_ASPECT_RATIO_TRIGGER_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  const vis = (e) => !!(e && (e.offsetParent || e.getClientRects().length > 0));
  // The trigger lives inside the settings popover (open overlay) — never
  // fall back to page-wide scanning (the editor has no such controls, but
  // strictness keeps stray clicks impossible).
  const oc = document.querySelector('.cdk-overlay-container');
  if (!oc) return false;
  const byAttr = Array.from(oc.querySelectorAll(
    'button.aspect-ratio-menu-trigger, button[aria-label^="Aspect ratio" i], [role="button"][aria-label^="Aspect ratio" i]'
  )).find(vis);
  if (byAttr) {
    byAttr.setAttribute('data-avf-click', '1');
    return true;
  }
  const ratioRe = /(^|[^0-9])\d+:\d+($|[^0-9])/;
  const fallback = Array.from(oc.querySelectorAll('button, [role="button"]'))
    .filter(vis)
    .find(e => {
      const t = norm(e.textContent);
      return (e.getAttribute('aria-haspopup') === 'menu' || t.includes('arrow_drop_down')) && ratioRe.test(t);
    });
  if (!fallback) return false;
  fallback.setAttribute('data-avf-click', '1');
  return true;
}"""

_MARK_ASPECT_RATIO_MENU_ITEM_JS = r"""(wanted) => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  const vis = (e) => !!(e && (e.offsetParent || e.getClientRects().length > 0));
  const esc = wanted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const ratioRe = new RegExp('(^|[^0-9])' + esc + '($|[^0-9])');
  const isTrigger = (e) =>
    (e.classList && e.classList.contains('aspect-ratio-menu-trigger')) ||
    norm(e.getAttribute('aria-label') || '').startsWith('aspect ratio');
  const matches = (e) => {
    if (!vis(e) || isTrigger(e)) return false;
    const t = norm(e.textContent);
    const aria = norm(e.getAttribute('aria-label') || '');
    return ratioRe.test(t) || ratioRe.test(aria);
  };
  // The ratio menu panel opens inside the CDK overlay container
  const oc = document.querySelector('.cdk-overlay-container');
  const root = oc || document;
  const selectors = [
    '.aspect-ratio-menu-panel button, .aspect-ratio-menu-panel [role="menuitemradio"], .aspect-ratio-menu-panel [role="menuitem"], .aspect-ratio-menu-panel [role="option"]',
    '[role="menu"] [role="menuitemradio"], [role="menu"] [role="menuitem"], [role="menu"] button, [role="listbox"] [role="option"], [role="dialog"] button, .mat-mdc-menu-panel button',
  ];
  for (const sel of selectors) {
    const hit = Array.from(root.querySelectorAll(sel)).find(matches);
    if (hit) {
      hit.setAttribute('data-avf-click', '1');
      return true;
    }
  }
  return false;
}"""


def _extract_aspect_ratio(text: str) -> Optional[str]:
    """Extract an aspect-ratio token like '16:9' from a trigger label or aria
    ('Aspect ratio: 16:9', '16:9arrow_drop_down', '9:16 Stories')."""
    if not text:
        return None
    m = _ASPECT_RATIO_TOKEN_RE.search(text)
    return m.group(1) if m else None


def _find_aspect_ratio_trigger(controls: List[dict]) -> Optional[dict]:
    """Find the aspect-ratio click-dialog/menu trigger button in Flow's
    settings popover (button.aspect-ratio-menu-trigger / aria 'Aspect ratio: ...')."""
    for c in controls:
        cls = c.get('cls') or ''
        aria = c.get('aria') or ''
        if 'aspect-ratio-menu-trigger' in cls or aria.startswith('aspect ratio'):
            return c
    for c in controls:
        text = c.get('text') or ''
        if (c.get('haspopup') == 'menu' or 'arrow_drop_down' in text) and _extract_aspect_ratio(text):
            return c
    return None


def _select_aspect_ratio(page, aspect_ratio: str) -> bool:
    if not aspect_ratio:
        aspect_ratio = getattr(config, 'IMAGE_ASPECT_RATIO', '16:9')
    ar = aspect_ratio.strip()
    if ar not in FLOW_ASPECT_RATIOS:
        logger.warning(f"Aspect ratio '{ar}' not offered by Flow {FLOW_ASPECT_RATIOS}; using 16:9")
        ar = "16:9"

    controls = page.evaluate(_POPOVER_CONTROLS_JS) or []

    # Current Flow UI: aspect ratio is a menu/dialog trigger button inside the
    # settings popover ('Aspect ratio: 16:9' -> opens .aspect-ratio-menu-panel).
    trigger = _find_aspect_ratio_trigger(controls)
    if trigger is not None:
        current = (
            _extract_aspect_ratio(trigger.get('aria') or '')
            or _extract_aspect_ratio(trigger.get('text') or '')
        )
        if current == ar:
            logger.info(f"Flow aspect ratio already {ar}; skipping")
            return True

        logger.info(f"Switching Flow aspect ratio from '{current or trigger.get('text')}' to '{ar}'")
        if page.evaluate(_MARK_ASPECT_RATIO_TRIGGER_JS):
            clicked_trigger = _real_click_marked(page, timeout_ms=5000)
        else:
            clicked_trigger = _click_popover_button(page, trigger)
        if not clicked_trigger:
            logger.warning("Failed to open Flow aspect ratio dialog/menu")
            return False
        time.sleep(1.2)

        if not page.evaluate(_MARK_ASPECT_RATIO_MENU_ITEM_JS, ar):
            logger.warning(f"Aspect ratio option '{ar}' not found in Flow aspect ratio dialog/menu")
            page.keyboard.press("Escape")
            time.sleep(0.5)
            return False
        if not _real_click_marked(page, timeout_ms=5000):
            logger.warning(f"Failed to click aspect ratio option '{ar}'")
            page.keyboard.press("Escape")
            time.sleep(0.5)
            return False
        time.sleep(1.0)

        controls_after = page.evaluate(_POPOVER_CONTROLS_JS) or []
        trigger_after = _find_aspect_ratio_trigger(controls_after)
        after_ar = (
            _extract_aspect_ratio(trigger_after.get('aria') or '')
            or _extract_aspect_ratio(trigger_after.get('text') or '')
        ) if trigger_after else None
        if after_ar == ar:
            logger.info(f"Flow aspect ratio set to {ar}")
            return True
        logger.warning(f"Flow aspect ratio switch did not verify (trigger shows '{after_ar or '?'}')")
        return True

    # Legacy Flow UI fallback: inline aspect-ratio toggle buttons in the popover
    target = _find_control(controls, lambda c: _control_text_matches(c, ar))
    if target is None:
        logger.warning(f"Aspect ratio button '{ar}' not found in popover")
        return False
    if _selected_hint(target):
        logger.info(f"Flow aspect ratio already {ar}; skipping")
        return True
    logger.info(f"Setting Flow aspect ratio: {ar}")
    if not _click_popover_button(page, target):
        return False
    time.sleep(1)
    return True


def _find_model_trigger(controls: List[dict]) -> Optional[dict]:
    """Find the settings popover's model dropdown trigger. The popover button
    carries aria-label 'Select model family'; the prompt-bar settings chip
    ('settings trigger') also embeds the current model name in its text and
    must never be mistaken for the dropdown."""
    for c in controls:
        if 'select model family' in (c.get('aria') or ''):
            return c
    for c in controls:
        if 'settings trigger' in (c.get('aria') or '') or \
                'settings-trigger-button' in (c.get('cls') or ''):
            continue
        if any(_normalize_text(name) in (c.get('text') or '') for name in FLOW_MODEL_CHOICES):
            return c
    return None


def _select_model(page, model: str) -> bool:
    """Open the model dropdown and pick the requested model — only when the
    current selection differs (trigger already shows the model name)."""
    desired = model or getattr(config, 'FLOW_IMAGE_MODEL', 'Nano Banana 3')
    desired_n = _normalize_text(desired)

    controls = page.evaluate(_POPOVER_CONTROLS_JS) or []
    # The dropdown trigger carries the current model name
    trigger = _find_model_trigger(controls)
    if trigger is None:
        logger.warning("Flow model dropdown not found in popover")
        return False

    current_text = trigger['text']
    if desired_n in current_text:
        logger.info(f"Flow model already '{desired}'; skipping")
        return True

    logger.info(f"Switching Flow model from '{current_text}' to '{desired}'")
    if not _click_popover_button(page, trigger):
        return False
    time.sleep(1.5)

    # Menu items appear after opening the dropdown — mark a match and click
    # through the real input pipeline. Strictly scoped to the CDK overlay
    # container, where both the settings popover and the model menu render.
    menu = page.evaluate(r"""(desired) => {
      const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
      const wanted = norm(desired);
      const oc = document.querySelector('.cdk-overlay-container');
      if (!oc) return false;
      const nodes = Array.from(oc.querySelectorAll('[role="menuitem"], [role="option"], [role="menu"] button, [role="listbox"] > *'));
      const vis = nodes.filter(e => e.offsetParent && e.getClientRects().length > 0);
      let exact = null, partial = null;
      for (const e of vis) {
        const t = norm(e.textContent);
        if (!t) continue;
        if (t === wanted) { exact = e; break; }
        if (!partial && t.includes(wanted)) partial = e;
      }
      const target = exact || partial;
      if (!target) return false;
      target.setAttribute('data-avf-click', '1');
      return true;
    }""", desired)
    if not menu:
        logger.warning(f"Flow model menu item '{desired}' not found")
        page.keyboard.press("Escape")
        return False
    _real_click_marked(page)
    time.sleep(1.5)

    # Verify the trigger now shows the requested model
    controls = page.evaluate(_POPOVER_CONTROLS_JS) or []
    trigger = _find_model_trigger(controls)
    if trigger and desired_n in trigger['text']:
        logger.info(f"Flow model set to '{desired}'")
        return True
    logger.warning(f"Flow model switch did not verify (trigger shows '{trigger['text'] if trigger else '?'}')")
    return True  # proceed anyway; wrong model still generates an image


def _select_outputs(page, outputs: str) -> bool:
    desired = (outputs or getattr(config, 'FLOW_IMAGE_OUTPUTS', 'x1')).strip().lower()
    if desired not in FLOW_OUTPUT_CHOICES:
        logger.warning(f"Outputs '{outputs}' invalid; using x1")
        desired = "x1"

    controls = page.evaluate(_POPOVER_CONTROLS_JS) or []
    target = _find_control(controls, lambda c: c['text'] == desired)
    if target is None:
        logger.debug(f"Outputs button '{desired}' not found (may match via regex scan)")
        # Fallback: any control matching \bx[1-4]\b
        target = _find_control(controls, lambda c: re.fullmatch(r'x[1-4]', c['text'] or '') is not None)
    if target is None:
        logger.warning("Outputs controls not found in popover")
        return False
    if _selected_hint(target):
        logger.info(f"Flow outputs already {desired}; skipping")
        return True
    logger.info(f"Setting Flow outputs: {desired}")
    if not _click_popover_button(page, target):
        return False
    time.sleep(1)
    return True


def _apply_image_settings(page, aspect_ratio: Optional[str], model: Optional[str], outputs: Optional[str]) -> None:
    """Open the settings popover and align Image-mode settings with the
    request. Settings already showing the requested value are never clicked."""
    if not _open_settings_popover(page):
        logger.warning("Could not open Flow settings popover; using project defaults "
                       "(aspect ratio/model may differ from request)")
        return

    try:
        _log_agent_state(page)
        controls = page.evaluate(_POPOVER_CONTROLS_JS) or []
        _select_media_type_image(page, controls)
        _select_aspect_ratio(page, aspect_ratio)
        _select_model(page, model)
        _select_outputs(page, outputs)
    except Exception as e:
        logger.warning(f"Error applying Flow settings: {e}")
    finally:
        _close_settings_popover(page)


# ── Reference image (ingredient) attach ──────────────────────────────────────
#
# The '+' button (add-menu-trigger, aria 'Add ingredients to the prompt box')
# opens Flow's add-media panel: a project selector, category tabs (All /
# Style / Images / Videos / Voices / Characters / Avatars / Uploads), a
# 'Search assets' box (input.search-input), a sort dropdown, an 'Upload
# media' button and the asset list (button[role=option] cards labelled by
# Flow's own reference names). Interactions verified live 2026-12:
#   - Clicking an asset option SELECTS it (row highlights, detail pane with
#     an 'Add to prompt' button opens); clicking 'Add to prompt' ATTACHES it
#     as an ingredient chip (img[alt="Ingredient image"]) and closes the
#     panel. Rarely the option click attaches directly — a fast path covers
#     that state.
#   - 'Upload media' opens a file chooser; Flow then shows an 'Uploading
#     image...' modal whose CDK backdrop intercepts every other control —
#     that modal is awaited (and dismissed + retried when stuck) before
#     anything else is clicked. Leaving it open is what used to freeze the
#     whole attach phase.
# Ingredient chips do NOT survive a page reload, so each run starts clean.
#
# Reuse rule: reference images (character sheets) are shared by every shot of
# a project, and Flow does not store local file names — assets are listed
# under Flow's own reference names. Before uploading, the asset registry is
# consulted and the panel's 'Search assets' box filters by the registered
# reference name (the option itself is matched by img-src first, label
# second). Only files with no registry entry are uploaded — a fresh upload
# auto-attaches its ingredient chip.

# Ingredient chips render inside the editor's 'leading-items' span; the img
# alt kept the 'Ingredient image' label in the 2026-12 UI — both are matched.
_INGREDIENT_CHIP_SEL = ('img[alt="Ingredient image"], '
                        '.leading-items img, [class*="ingredient"] img')

_ADD_MEDIA_BUTTON_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  const buttons = Array.from(document.querySelectorAll('button, div[role="button"]'));
  // Preferred: the prompt bar's add-ingredients trigger (2026-12 UI)
  let cands = buttons.filter(b => {
    if (!b.offsetParent) return false;
    const aria = norm(b.getAttribute('aria-label') || '');
    if (aria.includes('add ingredients') || b.classList.contains('add-menu-trigger')) return true;
  });
  if (!cands.length) {
    cands = buttons.filter(b => {
      if (!b.offsetParent) return false;
      const aria = norm(b.getAttribute('aria-label') || '');
      const t = norm(b.textContent);
      if (aria.includes('ingredient') || aria.includes('upload') || aria.includes('add media')) return true;
      return t === '+' || t === 'add';
    });
  }
  if (!cands.length) return false;
  cands[cands.length - 1].setAttribute('data-avf-click', '1');
  return true;
}"""

_ADD_PANEL_OPEN_JS = r"""() => {
  const oc = document.querySelector('.cdk-overlay-container');
  if (!oc) return false;
  if (oc.querySelector('flow-add-menu-popover-content, cdk-virtual-scroll-viewport')) return true;
  // 2026-12 panel: search box + asset option cards inside the overlay
  return !!oc.querySelector('input.search-input, button[role="option"], .asset-item');
}"""

_ANY_OVERLAY_JS = r"""() => {
  const vis = (e) => !!(e && (e.offsetParent || e.getClientRects().length));
  if (vis(document.querySelector('.cdk-overlay-backdrop-showing'))) return true;
  return Array.from(document.querySelectorAll(
      '[role="menu"], [role="dialog"], dialog, .cdk-overlay-pane')).some(vis);
}"""

_UPLOAD_DIALOG_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  for (const dlg of document.querySelectorAll('[role="dialog"], dialog')) {
    if (!dlg.offsetParent && dlg.getClientRects().length === 0) continue;
    if (/uploading|processing/.test(norm(dlg.textContent))) return true;
  }
  return false;
}"""

_DISMISS_UPLOAD_DIALOG_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  for (const dlg of document.querySelectorAll('[role="dialog"], dialog')) {
    if (!dlg.offsetParent) continue;
    if (!/uploading|processing/.test(norm(dlg.textContent))) continue;
    const btns = Array.from(dlg.querySelectorAll('button')).filter(b => b.offsetParent);
    const close = btns.find(b => /close|dismiss|cancel/.test(norm(b.getAttribute('aria-label') || '')));
    const target = close || btns[0];
    if (!target) return false;
    target.setAttribute('data-avf-click', '1');
    return true;
  }
  return false;
}"""

_MARK_UPLOAD_MEDIA_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  // Button text carries the material icon ligature prefix: 'uploadUpload media'
  const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent);
  const m = btns.find(b => {
    const t = norm(b.textContent);
    return t === 'upload media' || t.endsWith('upload media') ||
           norm(b.getAttribute('aria-label') || '').includes('upload');
  });
  if (!m) return false;
  m.setAttribute('data-avf-click', '1');
  return true;
}"""

_ADD_TO_PROMPT_JS = r"""() => {
  const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
  const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent);
  // Prefer the detail-pane's confirm button; label carries icon ligatures
  const m = btns.find(b => {
    const t = norm(b.textContent);
    return t === 'add to prompt' || t.endsWith('add to prompt');
  });
  if (!m) return false;
  m.setAttribute('data-avf-click', '1');
  return true;
}"""

# Option lookup for assets GENERATED by Flow (they are listed under Flow's
# prompt-derived title, not the local file name): exact img-src match first
# (the /asb/ id is stable between the grid tile and the asset list), then a
# label match tolerant of Flow's '…' truncation (labels come from tile
# aria-labels and asset-list spans, both truncated at ~40 chars). The list is
# matched anywhere inside the overlay container — virtual-scroll viewport or
# plain pane (the 2026-12 panel renders button.asset-item options).
_FIND_ASSET_OPTION_BY_KEY_JS = r"""(args) => {
  const [label, srcId] = args;
  const norm = (s) => (s || '').trim();
  const stripEllipsis = (s) => s.endsWith('…') ? s.slice(0, -1) : s;
  const labelMatches = (span) => {
    if (!label || !span) return false;
    if (span === label) return true;
    const a = stripEllipsis(span), b = stripEllipsis(label);
    return a.length >= 8 && b.length >= 8 && (a.startsWith(b) || b.startsWith(a));
  };
  const scope = document.querySelector('.cdk-overlay-container') || document;
  const viewports = Array.from(scope.querySelectorAll('cdk-virtual-scroll-viewport'));
  if (!viewports.length) viewports.push(scope);
  for (const vp of viewports) {
    let bySrc = null, byLabel = null;
    for (const b of vp.querySelectorAll('button[role="option"], button.asset-item')) {
      const img = b.querySelector('img');
      const isrc = img ? ((img.currentSrc || img.getAttribute('src') || '').split('?')[0]) : '';
      if (srcId && isrc === srcId) { bySrc = b; break; }
      if (!byLabel) {
        const spans = Array.from(b.querySelectorAll('span')).map(s => norm(s.textContent));
        if (spans.some(labelMatches)) byLabel = b;
      }
    }
    const hit = bySrc || byLabel;
    if (hit) return hit;
  }
  return null;
}"""


def _upload_dialog_visible(page) -> bool:
    try:
        return bool(page.evaluate(_UPLOAD_DIALOG_JS))
    except Exception:
        return False


def _dismiss_upload_dialog(page) -> None:
    try:
        if page.evaluate(_DISMISS_UPLOAD_DIALOG_JS):
            _real_click_marked(page, timeout_ms=4000)
            time.sleep(1.5)
            return
    except Exception:
        pass
    try:
        page.keyboard.press("Escape")
        time.sleep(1)
    except Exception:
        pass


def _wait_upload_dialog_gone(page, timeout_s: int = 90, dismiss_after_s: int = 60) -> bool:
    """Wait for Flow's 'Uploading image...' modal to finish. Its backdrop
    blocks all other controls, so nothing may be clicked while it is up. A
    dialog stuck beyond dismiss_after_s is dismissed and False is returned so
    the caller retries the attach."""
    start = time.time()
    seen = False
    while True:
        if not _upload_dialog_visible(page):
            if seen:
                time.sleep(1)  # confirm it stayed gone
                if _upload_dialog_visible(page):
                    continue
            return True
        seen = True
        elapsed = time.time() - start
        if elapsed >= dismiss_after_s:
            logger.warning(f"Flow 'Uploading image...' dialog stuck for {int(elapsed)}s; dismissing")
            _dismiss_upload_dialog(page)
            return not _upload_dialog_visible(page)
        if elapsed >= timeout_s:
            return False
        time.sleep(1.5)


def _close_stray_overlays(page, max_presses: int = 3) -> None:
    """Escape leftover menus/popovers. Their CDK backdrop intercepts pointer
    events and is what blocked the '+' button when a previous popover or a
    stuck dialog was left open."""
    for _ in range(max_presses):
        try:
            if not page.evaluate(_ANY_OVERLAY_JS):
                return
            page.keyboard.press("Escape")
        except Exception:
            return
        time.sleep(1.2)


def _add_panel_open(page) -> bool:
    try:
        return bool(page.evaluate(_ADD_PANEL_OPEN_JS))
    except Exception:
        return False


def _open_add_media_panel(page) -> bool:
    if _add_panel_open(page):
        return True
    try:
        if not page.evaluate(_ADD_MEDIA_BUTTON_JS):
            logger.warning("Flow '+' (add media) button not found in the prompt bar")
            return False
    except Exception:
        return False
    _real_click_marked(page, timeout_ms=6000)  # synthetic-click fallback built in
    deadline = time.time() + 8
    while time.time() < deadline:
        if _add_panel_open(page):
            return True
        time.sleep(0.5)
    return False


def _ingredient_chip_count(page) -> int:
    try:
        return page.locator(_INGREDIENT_CHIP_SEL).count()
    except Exception:
        return 0


def _wait_chip_added(page, before: int, timeout_s: int = 12) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if _ingredient_chip_count(page) > before:
            return True
        time.sleep(1)
    return False


def _search_assets(page, query: str) -> bool:
    """Filter the asset list through the panel's 'Search assets' box — the
    reliable way to reach assets beyond the rendered window. Called with a
    registered reference name (label), never a file name.
    NEVER press Enter afterwards: Flow clears the results (verified live)."""
    selectors = ('input[aria-label="Search assets"]',
                 '.cdk-overlay-container input.search-input')
    for sel in selectors:
        try:
            inp = page.locator(sel).first
            if not inp.is_visible():
                continue
            inp.click(timeout=5000)
            time.sleep(0.3)
            page.keyboard.press("Control+A")
            page.keyboard.type(query, delay=25)
            return True
        except Exception as e:
            logger.debug(f"Asset search via {sel} failed: {e}")
    logger.debug("'Search assets' box not visible")
    return False


def _clear_asset_search(page) -> None:
    """Reset the 'Search assets' filter so the panel shows the full list."""
    for sel in ('input[aria-label="Search assets"]',
                '.cdk-overlay-container input.search-input'):
        try:
            inp = page.locator(sel).first
            if inp.is_visible():
                inp.click(timeout=3000)
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                time.sleep(1)
                return
        except Exception:
            continue


def _click_add_to_prompt(page) -> bool:
    """Click the panel's 'Add to prompt' confirm button (only meaningful
    after an option has been selected — with no selection it just closes the
    panel)."""
    try:
        if not page.evaluate(_ADD_TO_PROMPT_JS):
            logger.debug("'Add to prompt' button not found in the add-media panel")
            return False
        return _real_click_marked(page, timeout_ms=6000)
    except Exception as e:
        logger.debug(f"'Add to prompt' click failed: {e}")
        return False


def _upload_media_file(page, ref_path: str) -> bool:
    """Upload through the panel's 'Upload media' button → native file chooser,
    then wait out the 'Uploading image...' modal. Returns True when the upload
    itself completed (attaching the chip is verified by the caller)."""
    try:
        with page.expect_file_chooser(timeout=8000) as fc_info:
            if not page.evaluate(_MARK_UPLOAD_MEDIA_JS):
                raise RuntimeError("'Upload media' button not found in the add-media panel")
            if not _real_click_marked(page, timeout_ms=6000):
                raise RuntimeError("'Upload media' button click failed")
        fc_info.value.set_files(ref_path)
    except Exception as e:
        logger.debug(f"File-chooser upload failed: {e}")
        # Flow materializes a hidden file input only inside the open panel —
        # set it directly when present (never wait on a global selector; the
        # input does not exist before this point and would burn 30s).
        try:
            inp = page.query_selector('input[type="file"]')
            if not inp:
                logger.debug("No file input present in the add-media panel")
                return False
            inp.set_input_files(ref_path)
        except Exception as e2:
            logger.debug(f"Direct file input upload failed: {e2}")
            return False

    # The upload modal appears asynchronously; give it a moment to show up,
    # then wait for it to finish (stuck -> dismissed -> caller retries).
    start = time.time()
    seen = False
    while time.time() - start < 8:
        if _upload_dialog_visible(page):
            seen = True
            break
        time.sleep(0.75)
    if not seen:
        logger.debug("Flow upload modal never appeared (fast or failed upload)")
        return True  # the caller's chip/asset checks decide the outcome
    return _wait_upload_dialog_gone(page)


def _attach_registered_asset(page, reg: dict, chips_before: int) -> bool:
    """Attach an asset that was GENERATED in Flow (registry entry with the
    tile label and optional img-src): search the panel by label, then match
    the option exactly (src first, label second)."""
    label = (reg.get('label') or '').strip()
    if label.endswith('…'):
        label = label[:-1].strip()
    src_id = (reg.get('src') or '').split('?')[0]
    if not label and not src_id:
        return False
    try:
        if not _search_assets(page, label[:80] if label else ''):
            return False
        deadline = time.time() + 8
        el = None
        while time.time() < deadline:
            try:
                handle = page.evaluate_handle(_FIND_ASSET_OPTION_BY_KEY_JS, [label, src_id])
                el = handle.as_element()
                if el:
                    break
            except Exception:
                pass
            time.sleep(1)
        if not el:
            return False
        try:
            el.scroll_into_view_if_needed()
        except Exception:
            pass
        el.click(timeout=6000)
        if _wait_chip_added(page, chips_before, timeout_s=4):
            return True
        return _click_add_to_prompt(page) and _wait_chip_added(page, chips_before, timeout_s=12)
    except Exception as e:
        logger.debug(f"Registered-asset attach failed: {e}")
        return False
    finally:
        _clear_asset_search(page)


def _attach_ingredient(page, ref_path: str, deadline: float,
                       workspace_key: str = None) -> bool:
    """Attach one reference image as a Flow ingredient. Flow's asset list
    does not keep local file names, so an existing asset is found only by
    its registered reference name (asset registry label + img-src); files
    with no registry entry are uploaded. Retries within the deadline (a
    dismissed stuck upload counts as an attempt)."""
    filename = os.path.basename(ref_path)
    while time.time() < deadline:
        if page.is_closed():
            return False
        # A stuck 'Uploading image...' modal or a leftover popover backdrop
        # blocks every control — clear the deck before each attempt.
        if not _wait_upload_dialog_gone(page):
            continue
        _close_stray_overlays(page)
        before = _ingredient_chip_count(page)

        if not _open_add_media_panel(page):
            logger.debug(f"Flow add-media panel did not open for '{filename}'; retrying")
            time.sleep(1)
            continue

        # Known asset: search the panel by its registered reference name
        # (never by file name — Flow does not store those)
        if workspace_key:
            reg = _registry_lookup_asset(workspace_key, filename)
            if reg and _attach_registered_asset(page, reg, before):
                logger.info(f"Reused Flow asset for '{filename}' "
                            f"(label='{reg.get('label')}')")
                return True

        # No registry entry — upload it (search filter cleared so the panel
        # is in its default state); a fresh upload auto-attaches the chip
        _clear_asset_search(page)
        if _upload_media_file(page, ref_path):
            if _wait_chip_added(page, before, timeout_s=10):
                logger.info(f"Reference image uploaded and attached: {ref_path}")
                return True
        time.sleep(1)
    return False


def _upload_reference_images(page, ref_paths: List[str],
                             workspace_key: str = None) -> bool:
    """Attach reference images as Flow ingredients. Assets already in Flow
    are reused via the asset registry (matched by their registered
    reference name); files with no registry entry are uploaded. Returns True
    when every ingredient is attached (or none requested)."""
    if not ref_paths:
        return True

    for ref_path in ref_paths:
        if not ref_path or not os.path.exists(ref_path):
            logger.error(f"Reference image not found: {ref_path}")
            return False
        logger.info(f"Attaching reference image: {ref_path}")
        if not _attach_ingredient(page, ref_path, time.time() + 150,
                                  workspace_key=workspace_key):
            logger.error(f"ABORTING: mandatory reference image {ref_path} failed to attach")
            return False

    _close_stray_overlays(page)
    return True


# ── Prompt + submit + completion ─────────────────────────────────────────────

def _inject_prompt(page, input_element, prompt: str) -> bool:
    """Type the prompt into Flow's ProseMirror editor (focus, select-all,
    insert). Playwright's actionability click can time out on the prompt bar,
    so a JS focus fallback keeps the flow alive."""
    min_chars = max(10, len(prompt) // 2)
    try:
        input_element.scroll_into_view_if_needed()
        try:
            input_element.click(timeout=8000)
        except Exception as e:
            logger.debug(f"Prompt box click timed out ({e}); focusing via JS")
            page.evaluate("(el) => el.focus()", input_element)
        time.sleep(0.4)
        page.keyboard.press('Control+A')
        page.keyboard.press('Delete')
        time.sleep(0.1)
        page.keyboard.insert_text(prompt)
        time.sleep(0.4)
        actual = (input_element.inner_text() or '').strip()
        if len(actual) >= min_chars:
            logger.info("Prompt injected via keyboard.insert_text()")
            return True
        logger.debug(f"insert_text left {len(actual)} chars; trying type()")
        page.keyboard.press('Control+A')
        page.keyboard.press('Delete')
        page.keyboard.type(prompt, delay=10)
        time.sleep(0.3)
        actual = (input_element.inner_text() or '').strip()
        if len(actual) >= min_chars:
            logger.info("Prompt injected via keyboard.type()")
            return True
    except Exception as e:
        logger.debug(f"Prompt injection failed: {e}")
    logger.error("All prompt injection attempts failed")
    return False


def _submit_prompt(page) -> bool:
    """Click the submit (arrow) button — aria-label 'Start generation'; falls
    back to Enter. The click goes through Playwright's real input pipeline
    (Flow ignores synthetic JS clicks)."""
    submit_js = r"""() => {
      const norm = (s) => (s || '').replace(/[^\x00-\x7F]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
      const buttons = Array.from(document.querySelectorAll('button'));
      const enabled = buttons.filter(b => b.offsetParent && !b.disabled);
      // 1. Arrow-forward icon button (the round submit arrow)
      let match = enabled.filter(b => (b.querySelector('i, span, mat-icon, svg')?.textContent || '').toLowerCase().includes('arrow_forward')
                                     || norm(b.getAttribute('aria-label')).includes('arrow forward'));
      // 2. Generate/Start-generation labelled buttons
      if (!match.length) match = enabled.filter(b => {
        const hay = norm(b.textContent) + ' ' + norm(b.getAttribute('aria-label'));
        return /generate|start generation|^send$|submit/.test(hay) && !hay.includes('project');
      });
      if (!match.length) return false;
      match[match.length - 1].setAttribute('data-avf-click', '1');
      return true;
    }"""
    try:
        if page.evaluate(submit_js) and _real_click_marked(page):
            logger.info("Clicked Flow submit button")
            return True
    except Exception as e:
        logger.debug(f"Submit button click failed: {e}")
    try:
        page.keyboard.press('Enter')
        logger.info("Submitted prompt with Enter key")
        return True
    except Exception:
        return False


# Snapshot of currently rendered generated images, used to detect the NEW
# tile after submitting. Prioritizes Flow's alt label ('Generated image'),
# falls back to large hosted images.
_SNAPSHOT_JS = r"""() => {
  // Generated tiles are large <img> elements (alt 'Tile displaying a user's
  // image', src https://flow.google.com/asb/...). Icons/avatars are tiny.
  const imgs = Array.from(document.querySelectorAll('img'));
  return imgs
    .filter(im => {
      const src = im.src || '';
      if (!src.startsWith('http')) return false;
      return im.naturalWidth >= 200;
    })
    .map(im => ({src: im.src, w: im.naturalWidth}));
}"""

# Locator for freshly rendered images (runs repeatedly). Returns TWO lists:
# - ready: new tiles whose src was NOT in the pre-submit snapshot and which
#   are done generating (no percentage counter still running inside).
# - busy: new tiles that are still generating (progress %, a 'Queued'/
#   'Generating…' status text, or shimmer/skeleton classes) — including
#   labelled placeholders that do not contain an <img> yet. Queued models
#   (Nano Banana 3 under heavy load) can sit in this state past
#   FLOWWEB_TIMEOUT; knowing our tile is still coming keeps the worker from
#   giving up and grabbing a sibling worker's finished image instead.
# With FLOW_PROJECT_CONCURRENCY > 1, several prompts generate side by side
# and the tile label (derived from the prompt) is what attributes each tile
# to its own worker.
_NEW_IMAGE_JS = r"""(knownSrcs) => {
  const norm = (s) => (s || '').split('?')[0];
  const known = new Set((knownSrcs || []).map(x => norm(typeof x === 'string' ? x : x.src)));
  const pctRe = /^\d+\s*%$/;
  const waitRe = /^(queued|pending|generating|creating|processing)\W*$/i;
  const controlLabelRe = /(open image|reuse prompt|expand prompt|more options|download|favorite|trash|delete|rename|settings|agent|add ingredients|start generation|add to prompt|upload media|search assets|all media)/i;
  const ready = [];
  const busy = [];
  const seen = new Set();
  const visible = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const busyText = (el) => Array.from(el.querySelectorAll('span, div')).some(e => {
    const t = (e.textContent || '').trim();
    if (pctRe.test(t)) return visible(e) && parseInt(t) < 100;
    return waitRe.test(t) && visible(e);
  });
  const busyClass = (el) => /shimmer|skeleton|spinner|loading/.test(String(el.className || '').toLowerCase());
  const imgs = Array.from(document.querySelectorAll('img')).reverse();
  for (const im of imgs) {
    const src = im.src || '';
    const key = norm(src);
    if (!src.startsWith('http') || known.has(key) || seen.has(key)) continue;
    if (im.naturalWidth < 200) continue;
    // Walk up to the tile: check for an active progress indicator and grab
    // the tile label (Flow derives it from the generation prompt).
    let tile = im;
    let isBusy = false;
    let label = '';
    for (let i = 0; i < 8 && tile; i++) {
      if (!label) {
        const aria = tile.getAttribute && tile.getAttribute('aria-label');
        if (aria && aria.length > 3 && !controlLabelRe.test(aria)) label = aria;
      }
      if (busyText(tile) || busyClass(tile)) { isBusy = true; break; }
      tile = tile.parentElement;
    }
    seen.add(key);
    (isBusy ? busy : ready).push({src: src, w: im.naturalWidth, h: im.naturalHeight, label: label});
  }
  // Placeholders before the <img> exists (a queued generation can render no
  // image at all): large labelled containers showing progress/waiting state
  // and no finished image inside. Control chrome (buttons/links carrying
  // aria-labels like 'Open image in editor' or 'Reuse prompt') is excluded —
  // those labels previously polluted attribution and made the timeout
  // fallback "adopt" a control instead of the real generation tile.
  const isControl = (el) => {
    const tag = el.tagName;
    if (tag === 'BUTTON' || tag === 'A' || tag === 'INPUT' || tag === 'MAT-ICON') return true;
    if ((el.getAttribute('role') || '') === 'button') return true;
    if (typeof el.closest === 'function' && el.closest('button, a, [role="button"]')) return true;
    return false;
  };
  const phSeen = new Set();
  for (const el of document.querySelectorAll('[aria-label]')) {
    const label = (el.getAttribute('aria-label') || '').trim();
    if (!label || label.length <= 3 || phSeen.has(label)) continue;
    if (controlLabelRe.test(label) || isControl(el)) continue;
    if (!visible(el) || el.getBoundingClientRect().width < 120) continue;
    if (busyClass(el) || busyText(el)) {
      const bigImg = Array.from(el.querySelectorAll('img')).some(im => im.naturalWidth >= 200);
      if (!bigImg) { phSeen.add(label); busy.push({src: '', w: 0, h: 0, label: label}); }
    }
  }
  // Failed generations render an error card ('Failed — You've reached your
  // usage limit ... You have not been charged for this generation') instead
  // of an image tile. One phrase occurrence per card: counting them lets the
  // waiter detect a NEW failure (count > pre-submit count) and give up fast.
  const failedMatches = (document.body.innerText || '').match(/reached your usage limit/gi);
  return {ready: ready, busy: busy, failedCount: failedMatches ? failedMatches.length : 0};
}"""


def _normalize_words(text: str) -> List[str]:
    """Lowercase word tokens for fuzzy tile-label matching."""
    if not text:
        return []
    return [w for w in re.sub(r'[^a-z0-9]+', ' ', text.lower()).split() if len(w) > 1]


# Tile labels are Flow's own English summaries of the prompt. A prompt with
# non-Latin script (e.g. an Urdu scene location embedded in a background-sheet
# prompt) shares zero words with that label, so the wait would run to its full
# timeout and the newest-tile fallback could save a parallel worker's image.
# One LLM call renders such prompts into the English keywords Flow's label is
# likely to use. English prompts skip this entirely (direct word matching) —
# including ones that merely contain typographic punctuation (em-dashes,
# curly quotes, ellipses); only non-Latin *letters* trigger the LLM call.
_LABEL_HINTS_CACHE: dict = {}


def _has_non_latin_script(text: str) -> bool:
    """True when text contains letters outside the Latin script (Urdu, CJK,
    Devanagari, ...). Typographic punctuation in English prompts (em-dash
    '—', curly quotes '“”', ellipsis '…', curly apostrophe) does NOT count —
    those are punctuation, not letters, so English prompts keep skipping the
    label-hints LLM call."""
    for ch in text or "":
        if ch.isascii():
            continue
        if (unicodedata.category(ch).startswith('L')
                and 'LATIN' not in unicodedata.name(ch, '')):
            return True
    return False


def _label_hints_for_prompt(prompt: str) -> Optional[str]:
    """English keyword rendering of a non-Latin-script prompt. Returns None
    for English prompts (even with fancy punctuation) and on any LLM failure
    (callers then match on the prompt's own words, as before)."""
    if prompt in _LABEL_HINTS_CACHE:
        return _LABEL_HINTS_CACHE[prompt]
    hints = None
    if _has_non_latin_script(prompt):
        try:
            from core.llm_engine import get_provider
            instruction = (
                "An image app will caption a generated image in English. Given "
                "this image-generation prompt, reply with ONLY the short English "
                "caption phrase and keywords the app would use for the image - "
                "translate any non-English parts, keep proper nouns, no commentary:\n"
                + prompt)
            raw = (get_provider().ask(instruction) or '').strip()
            first_line = raw.splitlines()[0].strip().strip('"') if raw else ''
            if 3 <= len(first_line) <= 300:
                hints = first_line
                logger.info(f"Non-ASCII prompt; label hints for tile matching: {hints!r}")
        except Exception as e:
            logger.warning(f"Label-hint LLM call failed ({e}); matching on prompt words only")
    _LABEL_HINTS_CACHE[prompt] = hints
    return hints


def _score_candidate(candidate: dict, prompt: str) -> float:
    """Fraction of the tile label's words that appear in our prompt. Flow
    shortens tile labels to a prompt fragment, so the correct tile scores
    near 1.0 while another shot's tile shares almost no words."""
    label_words = _normalize_words(candidate.get('label') or '')
    if not label_words:
        return 0.0
    prompt_words = set(_normalize_words(prompt))
    if not prompt_words:
        return 0.0
    hits = sum(1 for w in label_words if w in prompt_words)
    return hits / len(label_words)


# Sheet-prompt boilerplate that Flow's tile-label summaries recycle for EVERY
# generation ('Character reference sheet creation', '… character reference …').
# Words from this set cannot attribute a tile: with parallel sheets every
# prompt contains them, so a label made only of these scores 0.67-0.75 for
# all workers and whoever polls first downloads a sibling's sheet.
_TILE_GENERIC_WORDS = frozenset(
    'character reference sheet creation object landscape view views grid '
    'professional image create'.split())


def _has_distinctive_label_match(label: str, prompt: str, hints: Optional[str] = None) -> bool:
    """True when at least one label word that matched the prompt is NOT sheet
    boilerplate — i.e. the label carries character/object-specific evidence."""
    matched = [w for w in _normalize_words(label) if w in set(_normalize_words(prompt))]
    if any(w not in _TILE_GENERIC_WORDS for w in matched):
        return True
    if hints:
        matched = [w for w in _normalize_words(label) if w in set(_normalize_words(hints))]
        if any(w not in _TILE_GENERIC_WORDS for w in matched):
            return True
    return False


def _pick_own_candidate(candidates: List[dict], prompt: str,
                        hints: Optional[str] = None) -> Optional[dict]:
    """Best prompt-matching candidate, or None when nothing matches well
    enough (it is probably another worker's tile — keep waiting). Non-ASCII
    prompts additionally score against their English label hints."""
    if not candidates:
        return None
    scored = sorted(
        ((_score_candidate(c, prompt), c) for c in candidates),
        key=lambda pair: pair[0], reverse=True)
    best_score, best = scored[0]
    if best_score < 0.5 and hints:
        best_score, best = max(
            ((_score_candidate(c, hints), c) for c in candidates),
            key=lambda pair: pair[0])
    if best_score < 0.5:
        logger.debug(f"Best new-tile score {best_score:.2f} too low "
                     f"(label={best.get('label')!r}); likely another worker's tile")
        return None
    # Generic-label guard: a label whose matched words are ALL boilerplate
    # ('character reference sheet …') fits every concurrent sheet prompt —
    # claiming it would download whichever sibling generated first.
    if not _has_distinctive_label_match(best.get('label') or '', prompt, hints):
        logger.debug(f"Generic-label match rejected (score {best_score:.2f}, "
                     f"label={best.get('label')!r}); no character-specific words")
        return None
    return best


def _wait_for_new_image(page, known_srcs: List[dict], prompt: str, timeout_s: int,
                        hints: Optional[str] = None,
                        workspace_key: str = DEFAULT_WORKSPACE_KEY,
                        output_path: Optional[str] = None,
                        failed_before: int = 0) -> Optional[dict]:
    """Poll until OUR image has rendered — never download a sibling's.

    Per poll (page.evaluate -> {ready: [...], busy: [...], failedCount: n}):
    0. A NEW 'usage limit' failure card (failedCount grew past the pre-submit
       snapshot) means Flow refused the generation — abort immediately with a
       clear reason instead of waiting out the full timeout and retrying into
       the same wall (the account was not charged).
    1. Ready tiles already claimed by a live sibling are skipped.
    2. Ours = label word-matches our prompt (or its English hints) at >= 0.5,
       stable across two consecutive polls — then atomically claimed. Losing
       the claim race means the tile was a sibling's; keep waiting.
    3. No prompt match but we are the workspace's only active worker: the
       single new ready tile must be ours, generic label or not.

    A busy tile (progress %, 'Queued', shimmer) whose label matches our
    prompt keeps the wait alive past FLOWWEB_TIMEOUT — rolling up to
    FLOWWEB_BUSY_WAIT_EXTEND extra seconds — because heavily queued models
    (Nano Banana 3) routinely exceed the nominal timeout, and an early give-up
    used to end in the timeout fallback downloading whichever sibling tile
    happened to finish first.

    Timeout: a tile is saved only when it is the single unclaimed ready tile
    (or no sibling worker is active at all); with several unclaimed candidates
    we return None so the caller retries, rather than risk saving the wrong
    image."""
    extend = max(0, int(getattr(config, 'FLOWWEB_BUSY_WAIT_EXTEND', 240)))
    logger.info(f"Waiting up to {timeout_s}s (+{extend}s while our tile is still "
                f"generating) for Flow to render the image...")
    deadline = time.time() + timeout_s
    max_deadline = deadline + extend
    stable_src = None
    stable_count = 0
    extended = False
    ready_first_seen = {}          # tile src prefix -> wall clock first seen
    prev_own_placeholder = False   # our full-prompt queued tile was visible
    placeholder_gone_at = None     # when it started rendering (vanished)

    def _poll():
        try:
            res = page.evaluate(_NEW_IMAGE_JS, known_srcs) or {}
        except Exception as e:
            logger.debug(f"New-image poll error (will retry): {e}")
            return [], [], 0
        ready = [c for c in (res.get('ready') or [])
                 if not _tile_claimed_by_other((c.get('src') or '').split('?')[0])]
        return ready, (res.get('busy') or []), int(res.get('failedCount') or 0)

    def _match_score(c: dict) -> float:
        s = _score_candidate(c, prompt)
        if hints:
            s = max(s, _score_candidate(c, hints))
        return s

    while True:
        if page.is_closed():
            return None
        ready, busy, failed_now = _poll()
        now = time.time()
        for c in ready:
            sp = (c.get('src') or '').split('?')[0]
            if sp and sp not in ready_first_seen:
                ready_first_seen[sp] = now
        # Our queued tile carries the FULL prompt as its label (score ~1.0 for
        # us, ~0.8 for a sibling's). When it vanishes, our generation just
        # started rendering its final tile.
        own_placeholder = any((not b.get('src')) and _score_candidate(b, prompt) >= 0.95
                              for b in busy)
        if prev_own_placeholder and not own_placeholder and placeholder_gone_at is None:
            placeholder_gone_at = now
            logger.debug("Our queued tile started rendering (full-prompt placeholder "
                         "gone); watching for our result tile")
        elif own_placeholder:
            placeholder_gone_at = None
        prev_own_placeholder = own_placeholder
        if failed_now > failed_before:
            logger.error(
                f"Flow refused the generation: a 'usage limit reached' failure card "
                f"appeared (count {failed_before} -> {failed_now}). You were not "
                f"charged; the plan's quota for this model is exhausted — try a "
                f"cheaper model (e.g. Nano Banana 2.1), wait for the quota to "
                f"reset, or upgrade the plan.")
            return {'failed': True, 'label': 'usage limit reached', 'src': '', 'w': 0, 'h': 0}
        chosen = _pick_own_candidate(ready, prompt, hints)
        reason = 'prompt-match'
        if not chosen and len(ready) == 1 and not _other_workers_active(workspace_key):
            chosen = ready[0]  # sole generation in this workspace: it must be ours
            reason = 'sole-candidate'
        if chosen:
            if chosen.get('src') == stable_src:
                stable_count += 1
            else:
                stable_src = chosen.get('src')
                stable_count = 1
            if stable_count >= 2:  # same candidate across two consecutive polls
                if reason == 'prompt-match':
                    match_info = f"prompt-match {_score_candidate(chosen, prompt):.2f}"
                    if hints:
                        match_info += f", hint-match {_score_candidate(chosen, hints):.2f}"
                else:
                    match_info = "sole candidate in workspace"
                logger.info(f"New Flow image detected ({chosen.get('w')}x{chosen.get('h')}, "
                            f"{match_info}, label={chosen.get('label')!r})")
                if _try_claim_tile((chosen.get('src') or '').split('?')[0],
                                   output_path, workspace_key):
                    return chosen
                # A sibling claimed this tile first — it was theirs; keep waiting
                logger.debug(f"Tile {chosen.get('src')!r} already claimed by a sibling; "
                             f"it is not ours")
                stable_src, stable_count = None, 0
        else:
            stable_src, stable_count = None, 0
            if ready:
                logger.debug(f"{len(ready)} new ready tile(s) but none matches our prompt yet")
        # Placeholder-transition attribution: with parallel sheets Flow often
        # summarizes every tile generically ('Character reference sheet
        # creation'), which no prompt can claim. Our own queued tile carried
        # the full prompt, so when it disappeared and exactly ONE new tile
        # appeared, that tile is ours.
        if (not chosen and placeholder_gone_at is not None
                and now - placeholder_gone_at <= 10):
            fresh = [c for c in ready
                     if ready_first_seen.get((c.get('src') or '').split('?')[0], 0)
                     >= placeholder_gone_at - 3]
            if len(fresh) == 1:
                cand = fresh[0]
                logger.info(f"New Flow image detected ({cand.get('w')}x{cand.get('h')}, "
                            f"placeholder-transition, label={cand.get('label')!r})")
                if _try_claim_tile((cand.get('src') or '').split('?')[0],
                                   output_path, workspace_key):
                    return cand
                logger.debug("Transition tile already claimed by a sibling")
            elif len(fresh) > 1:
                logger.debug(f"{len(fresh)} tiles appeared around our placeholder "
                             f"transition; too ambiguous to attribute")
            placeholder_gone_at = None  # one-shot per queued tile
        if busy:
            best_busy = max(busy, key=_match_score)
            # Extend ONLY when the nominal timeout has actually expired while
            # our tile is still generating (queued Nano Banana 3 runs). The
            # old pre-expiry assignment (deadline = min(max, now+60)) replaced
            # the full FLOWWEB_TIMEOUT with a rolling 60s window: the queued
            # placeholder matched right after submit, and when it vanished the
            # stale 60s deadline expired — runs gave up after ~90 seconds.
            if (_match_score(best_busy) >= 0.5
                    and time.time() >= deadline and time.time() < max_deadline):
                deadline = min(max_deadline, time.time() + 60)
                if not extended:
                    extended = True
                    logger.info(f"Our tile is still generating "
                                f"(label={best_busy.get('label')!r}); extending the wait "
                                f"(queued generations often outlast FLOWWEB_TIMEOUT)")
            elif _match_score(best_busy) < 0.5:
                logger.debug(f"{len(busy)} busy tile(s) but none matches our prompt")
        if time.time() >= deadline:
            break
        time.sleep(3)

    # Timeout fallback. The old behaviour grabbed the NEWEST tile regardless
    # of ownership — that is how parallel workers downloaded each other's
    # images when a queued generation outlasted the timeout. Now the newest
    # candidate is only saved when it is unambiguous; otherwise this run
    # fails (upstream retries) and leaves the sibling's image alone.
    ready, _, _ = _poll()
    if ready:
        chosen = _pick_own_candidate(ready, prompt, hints) or (
            ready[0] if (len(ready) == 1 or not _other_workers_active(workspace_key))
            else None)
        if chosen and _try_claim_tile((chosen.get('src') or '').split('?')[0],
                                      output_path, workspace_key):
            logger.warning(f"Timed out waiting for a prompt-matching tile; "
                           f"falling back to newest candidate (label={chosen.get('label')!r})")
            return chosen
    logger.warning(f"Flow image generation timed out after {timeout_s}s without an "
                   f"attributable tile; not saving another worker's image")
    return None


def _ensure_png(path: str) -> str:
    """Convert a downloaded image to PNG in place when it isn't one (Flow
    serves webp). Falls back to the original file if conversion is
    unavailable."""
    try:
        with open(path, 'rb') as f:
            magic = f.read(8)
        if magic.startswith(b'\x89PNG'):
            return path
        import cv2
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            logger.warning(f"Could not decode {path} for PNG conversion; keeping original")
            return path
        png_path = os.path.splitext(path)[0] + '.png'
        if png_path != path and os.path.exists(png_path):
            os.remove(png_path)
        cv2.imwrite(png_path, img)
        if png_path != path:
            os.remove(path)
        logger.debug(f"Converted {os.path.basename(path)} to PNG")
        return png_path
    except Exception as e:
        logger.warning(f"PNG conversion failed for {path}: {e}")
        return path


def _download_new_image(page, image_info: dict, output_path: str) -> Optional[str]:
    """Download the generated image: native download action first (tile
    toolbar / More-options menu), then an authenticated fetch of the tile's
    same-origin source URL, then element screenshot. Non-PNG results (Flow
    serves webp) are converted to PNG."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    target_src = image_info['src'].split('?')[0]

    # JS: mark the download control of the tile that owns srcPrefix. Looks
    # for a direct download button, then a 'Download' item under the tile's
    # 'More options' menu (hover-only toolbar).
    _MARK_DOWNLOAD_JS = r"""(srcPrefix) => {
      const imgs = Array.from(document.querySelectorAll('img')).reverse();
      const img = imgs.find(im => (im.src || '').split('?')[0] === srcPrefix);
      if (!img) return 'no-img';
      let tile = img;
      for (let i = 0; i < 8 && tile; i++) {
        const btns = Array.from(tile.querySelectorAll('button'));
        const direct = btns.find(b => /download/i.test((b.getAttribute('aria-label') || '') + ' ' + (b.textContent || '')));
        if (direct) { direct.setAttribute('data-avf-click', '1'); return 'direct'; }
        const more = btns.find(b => (b.getAttribute('aria-label') || '') === 'More options');
        if (more) { more.setAttribute('data-avf-click', '1'); return 'more'; }
        tile = tile.parentElement;
      }
      return 'no-button';
    }"""

    _MARK_MENU_DOWNLOAD_JS = r"""() => {
      const items = Array.from(document.querySelectorAll('[role="menuitem"], .cdk-overlay-container button, [role="menu"] button'))
        .filter(e => e.offsetParent);
      const hit = items.find(e => /download/i.test((e.textContent || '') + ' ' + (e.getAttribute('aria-label') || '')));
      if (!hit) return false;
      hit.setAttribute('data-avf-click', '1');
      return true;
    }"""

    # ── Strategy 1: hover the tile (reveals the toolbar) and use the native
    #    download action, capturing the browser download. ───────────────────
    try:
        handle = page.evaluate_handle("""(srcPrefix) => {
          const imgs = Array.from(document.querySelectorAll('img')).reverse();
          return imgs.find(im => (im.src || '').split('?')[0] === srcPrefix) || null;
        }""", target_src)
        el = handle.as_element()
        if el:
            el.scroll_into_view_if_needed()
            el.hover(timeout=5000)
            time.sleep(1.2)
            kind = page.evaluate(_MARK_DOWNLOAD_JS, target_src)
            logger.debug(f"Download strategy-1 scan: {kind}")
            if kind in ('direct', 'more'):
                with page.expect_download(timeout=20000) as dl_info:
                    _real_click_marked(page, timeout_ms=6000)
                    if kind == 'more':
                        time.sleep(1.5)
                        if page.evaluate(_MARK_MENU_DOWNLOAD_JS):
                            _real_click_marked(page, timeout_ms=6000)
                        else:
                            page.keyboard.press("Escape")
                            raise RuntimeError("no download item in More options menu")
                download = dl_info.value
                download.save_as(output_path)
                if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                    logger.info(f"Downloaded via Flow download action: {output_path}")
                    return _ensure_png(output_path)
    except Exception as e:
        logger.debug(f"Native download failed: {e}")
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

    # ── Strategy 2: authenticated fetch of the image source ────────────────
    try:
        src = image_info['src']
        if src.startswith('blob:'):
            # In-page extraction: fetch the blob inside the page and convert
            # to a data URL (blob: URLs are not reachable from Python).
            data_url = page.evaluate("""async (blobUrl) => {
                try {
                    const response = await fetch(blobUrl);
                    const blob = await response.blob();
                    return await new Promise((resolve, reject) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.onerror = reject;
                        reader.readAsDataURL(blob);
                    });
                } catch (e) { return null; }
            }""", src)
            if data_url and ',' in data_url:
                import base64
                _, data = data_url.split(',', 1)
                image_bytes = base64.b64decode(data)
                if len(image_bytes) > 10000:
                    with open(output_path, 'wb') as f:
                        f.write(image_bytes)
                    logger.info(f"Extracted blob image in-page: {output_path} ({len(image_bytes):,} bytes)")
                    return _ensure_png(output_path)
            logger.debug("In-page blob extraction failed")
        else:
            # googleusercontent thumbs carry size suffixes (=s960 / =w..-h..);
            # =s0 requests the original resolution. Flow's own /asb/ URLs are
            # same-origin signed links that fetch directly.
            full = re.sub(r'=(s\d+|w\d+-h\d+|w\d+)(-[a-z]+)*$', '=s0', src)
            response = page.request.get(full, timeout=60000)
            if response.status == 200:
                body = response.body()
                ctype = (response.headers or {}).get('content-type', '')
                if len(body) > 10000 and ('image' in ctype or not ctype):
                    with open(output_path, 'wb') as f:
                        f.write(body)
                    logger.info(f"Downloaded via authenticated fetch: {output_path} ({len(body):,} bytes)")
                    return _ensure_png(output_path)
                logger.debug(f"Fetch body unusable (type={ctype}, size={len(body)})")
            else:
                logger.debug(f"Authenticated fetch failed: HTTP {response.status}")
    except Exception as e:
        logger.debug(f"Authenticated fetch error: {e}")

    # ── Strategy 3: element screenshot (lossy last resort) ─────────────────
    try:
        handle = page.evaluate_handle("""(srcPrefix) => {
          const imgs = Array.from(document.querySelectorAll('img')).reverse();
          return imgs.find(im => (im.src || '').split('?')[0] === srcPrefix) || null;
        }""", image_info['src'].split('?')[0])
        el = handle.as_element()
        if el:
            el.scroll_into_view_if_needed()
            el.screenshot(path=output_path)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                logger.warning(f"Saved element screenshot fallback: {output_path}")
                return output_path
    except Exception as e:
        logger.debug(f"Element screenshot fallback failed: {e}")

    return None


def _snapshot_images(page) -> List[dict]:
    try:
        return page.evaluate(_SNAPSHOT_JS) or []
    except Exception:
        return []


# Counts visible 'reached your usage limit' failure cards. Snapshotted before
# submit so only a NEW failure card (count increase) aborts the wait — old
# failed tiles from previous runs stay in the grid.
_COUNT_FAILED_TILES_JS = r"""() => {
  const m = (document.body.innerText || '').match(/reached your usage limit/gi);
  return m ? m.length : 0;
}"""


def _count_failed_tiles(page) -> int:
    try:
        return int(page.evaluate(_COUNT_FAILED_TILES_JS) or 0)
    except Exception:
        return 0


def run(prompt: str, output_path: str, aspect_ratio: str = None, project_title: str = None,
        reference_image_path: List[str] = None, profile_dir: str = None,
        model: str = None, outputs: str = None) -> Optional[str]:
    """Main entry point — run Playwright and generate one image on Flow."""
    from playwright.sync_api import sync_playwright

    timeout = getattr(config, 'FLOWWEB_TIMEOUT', 300)
    workspace_key = project_title or DEFAULT_WORKSPACE_KEY
    logger.info(f"Generating image (FlowWeb subprocess): {output_path}")
    logger.debug(f"  Prompt: {prompt[:100]}...")
    logger.debug(f"  Aspect ratio: {aspect_ratio or config.IMAGE_ASPECT_RATIO} | model: {model or config.FLOW_IMAGE_MODEL} | outputs: {outputs or config.FLOW_IMAGE_OUTPUTS}")
    logger.info(f"Flow workspace: '{workspace_key}'")

    # Tile labels are English; a non-ASCII prompt can only be attributed via
    # translated keywords. Computed before lock acquisition so the LLM call
    # doesn't serialize against sibling workers.
    hints = _label_hints_for_prompt(prompt)

    _acquire_project_lock(workspace_key)

    with sync_playwright() as playwright_instance:
        context = _create_browser_context(playwright_instance, profile_dir)
        page = context.pages[0] if context.pages else context.new_page()
        known: List[dict] = []
        try:
            # ── Serialized phase (per workspace): project lookup/creation, the
            # settings popover and prompt submit must not race between this
            # workspace's parallel workers — Flow applies settings to future
            # outputs, and a first run would otherwise create two projects.
            _acquire_settings_lock(workspace_key)
            try:
                if not _ensure_flow_project(page, workspace_key):
                    logger.error("Could not open or create a Flow project")
                    diag = output_path.replace('.png', '_project_diagnostic.png')
                    try:
                        page.screenshot(path=diag, full_page=False)
                        logger.info(f"Diagnostic screenshot saved: {diag}")
                    except Exception:
                        pass
                    return None

                _dismiss_overlays(page)
                # New Flow projects default to the Flow Agent (chat prompt
                # bar, no settings chip). Return the project to classic mode
                # so the requested settings can actually be applied.
                _ensure_agent_off(page)
                _apply_image_settings(page, aspect_ratio, model, outputs)
                # A leftover popover/agent-panel backdrop intercepts prompt-bar
                # clicks (observed live) — clear the deck before typing.
                _close_stray_overlays(page)

                refs = [r for r in (reference_image_path or []) if r]
                if not _upload_reference_images(page, refs, workspace_key):
                    diag = output_path.replace('.png', '_upload_diagnostic.png')
                    try:
                        page.screenshot(path=diag, full_page=False)
                        logger.info(f"Upload failure diagnostic screenshot saved: {diag}")
                    except Exception:
                        pass
                    return None

                # Locate the prompt box and send the prompt
                input_element = _wait_for_prompt_box(page, 20)
                if not input_element:
                    logger.error("Could not find the Flow prompt box")
                    return None

                known = _snapshot_images(page)
                failed_before = _count_failed_tiles(page)
                if failed_before:
                    logger.debug(f"{failed_before} existing 'usage limit' failure "
                                 f"card(s) in the project grid before submit")
                logger.info(f"Pre-submit snapshot: {len(known)} existing generated image(s)")

                if not _inject_prompt(page, input_element, prompt):
                    return None
                time.sleep(0.5)

                if not _submit_prompt(page):
                    logger.error("Could not submit the prompt")
                    return None
            finally:
                # End the serialized phase; generation + download run in
                # parallel with this workspace's other workers now.
                _release_settings_lock(workspace_key)

            image_info = _wait_for_new_image(page, known, prompt, timeout, hints,
                                             workspace_key=workspace_key,
                                             output_path=output_path,
                                             failed_before=failed_before)
            if image_info and image_info.get('failed'):
                diag = output_path.replace('.png', '_failure_diagnostic.png')
                try:
                    page.screenshot(path=diag, full_page=False)
                    logger.info(f"Failure screenshot saved: {diag}")
                except Exception:
                    pass
                # None, but do NOT let upstream hammer retries pointlessly?
                # Retries remain config-driven; the quota window may reset.
                logger.error("Generation rejected by Flow (usage limit) — not charged")
                return None
            if not image_info:
                diag = output_path.replace('.png', '_diagnostic.png')
                try:
                    page.screenshot(path=diag, full_page=False)
                    logger.info(f"Diagnostic screenshot saved: {diag}")
                except Exception:
                    pass
                logger.error("No new Flow image was generated")
                return None

            time.sleep(3)  # let the tile settle / full-res URL attach
            result = _download_new_image(page, image_info, output_path)
            if result:
                size = os.path.getsize(result)
                logger.info(f"Generated (FlowWeb): {result} ({size:,} bytes)")
                # Register the Flow asset link so future attaches find this
                # generated image by label/src instead of re-uploading it
                _registry_register_asset(workspace_key, os.path.basename(result),
                                         image_info.get('src'), image_info.get('label'))
                return result

            diag = output_path.replace('.png', '_download_diagnostic.png')
            try:
                page.screenshot(path=diag, full_page=False)
                logger.info(f"Download failure diagnostic screenshot saved: {diag}")
            except Exception:
                pass
            logger.error("Failed to download the generated Flow image")
            return None

        finally:
            _release_project_lock(workspace_key)
            try:
                page.close()
            except Exception:
                pass
            try:
                context.close()
            except Exception:
                pass


if __name__ == "__main__":
    import argparse
    try:
        import logging as _logging
        from logging.handlers import RotatingFileHandler
        _log_dir = getattr(config, 'LOG_DIR', 'logs')
        os.makedirs(_log_dir, exist_ok=True)
        _fh = RotatingFileHandler(
            os.path.join(_log_dir, 'flowweb_image_subprocess.log'),
            maxBytes=2000000, backupCount=2, encoding='utf-8')
        _fh.setLevel(_logging.DEBUG)
        _fh.setFormatter(_logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s():%(lineno)d | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'))
        _logging.getLogger().addHandler(_fh)
        _logging.getLogger().setLevel(_logging.DEBUG)
    except Exception:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt")
    parser.add_argument("output_path")
    parser.add_argument("--aspect-ratio", default=None)
    parser.add_argument("--project-title", default=None)
    parser.add_argument("--reference-image", action="append", default=[])
    parser.add_argument("--profile-dir", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--outputs", default=None)
    args = parser.parse_args()

    result = run(args.prompt, args.output_path, args.aspect_ratio, args.project_title,
                 args.reference_image, args.profile_dir, args.model, args.outputs)
    if result:
        print(f"SUCCESS:{result}")
        sys.exit(0)
    else:
        print("FAILED")
        sys.exit(1)
