"""
Per-workflow Steps overrides.

A small machine-specific JSON file (``workflow_steps.json`` next to ``.env``)
stores the last Steps value the user chose per workflow, keyed by generation
category (video/image/music/soundfx/tts) and workflow registry key. The
workflow JSON files themselves are never modified, so the reset action can
always restore the value baked into the workflow's nodes. Workflows without a
saved entry simply run their baked-in steps.
"""
import os
from typing import Any, Dict, Optional

import config
from core.json_atomic import read_json, update_json
from core.logger_config import get_logger
from core.workflow_loader import inject_steps

logger = get_logger(__name__)

STEPS_MIN = 1
STEPS_MAX = 200


def steps_file_path() -> str:
    """Path of the per-workflow steps override file (machine-specific)."""
    return os.path.join(config.PROJECT_ROOT, "workflow_steps.json")


def _read_store() -> Dict[str, Any]:
    data = read_json(steps_file_path(), default={})
    return data if isinstance(data, dict) else {}


def _normalize_steps(value) -> Optional[int]:
    """Clamp to a usable integer step count (None passes through)."""
    if value is None:
        return None
    try:
        steps = int(value)
    except (TypeError, ValueError):
        return None
    return max(STEPS_MIN, min(STEPS_MAX, steps))


def get_saved_steps(category: str, workflow_key: str) -> Optional[int]:
    """Return the persisted steps override for a workflow, or None."""
    category_store = _read_store().get(category)
    if not isinstance(category_store, dict):
        return None
    return _normalize_steps(category_store.get(workflow_key))


def set_saved_steps(category: str, workflow_key: str, steps: Optional[int]) -> Optional[int]:
    """Persist (or, with None, clear) a workflow's steps override.

    Returns the value actually stored after normalization.
    """
    def modify(store):
        if not isinstance(store, dict):
            store = {}
        category_store = store.setdefault(category, {})
        if not isinstance(category_store, dict):
            category_store = {}
            store[category] = category_store
        if steps is None:
            category_store.pop(workflow_key, None)
            if not category_store:
                store.pop(category, None)
        else:
            category_store[workflow_key] = _normalize_steps(steps)
        return store

    update_json(steps_file_path(), modify, default={})
    return get_saved_steps(category, workflow_key)


def apply_saved_steps(workflow: Dict[str, Any], workflow_config: Optional[dict],
                      category: str, workflow_key: str) -> bool:
    """Inject the saved steps override (if any) into a compiled workflow.

    Returns True when a value was written. Without a saved entry the workflow
    keeps its baked-in steps; a saved value with no discoverable steps node
    only logs a warning.
    """
    saved = get_saved_steps(category, workflow_key)
    if saved is None:
        return False
    targets = (workflow_config or {}).get("steps_targets")
    if not targets:
        logger.warning(f"[STEPS] Saved steps {saved} for {category}/{workflow_key} but the workflow has no steps node")
        return False
    if inject_steps(workflow, targets, saved):
        logger.info(f"[STEPS] {category}/{workflow_key}: steps {saved}")
        return True
    logger.warning(f"[STEPS] Could not apply saved steps {saved} to {category}/{workflow_key}")
    return False
