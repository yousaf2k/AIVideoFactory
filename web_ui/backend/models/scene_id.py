"""Shared scene_id typing for Pydantic models.

scene_id is an opaque text label ('1', '2', ... for new projects; legacy
projects store plain 0-based numbers). Models coerce incoming ints to str
so every join against story.json can compare plain strings.
"""
from typing import Optional

from pydantic import field_validator


def coerce_scene_id(v) -> Optional[str]:
    """Coerce a scene_id to its text form; None stays None."""
    if v is None:
        return v
    return str(v)


def scene_id_validator(field_name: str):
    """field_validator (mode='before') coercing a scene_id field to str."""
    return field_validator(field_name, mode='before')(coerce_scene_id)


def coerce_scene_id_list(v) -> Optional[list]:
    """Coerce a list of scene_ids to their text forms; None stays None."""
    if v is None:
        return v
    if isinstance(v, (int, str)):
        # Tolerate a bare id passed where a list is expected
        return [coerce_scene_id(v)]
    return [coerce_scene_id(item) for item in v]
