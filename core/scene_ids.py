"""Scene-id helpers shared by the pipeline and the web backend.

scene_id is an opaque text label: it is assigned once when a story is
created ('1', '2', ... for new projects; legacy projects keep their stored
0-based numbers) and never renumbered afterwards. Consumers join by value
(str comparisons) and derive file names via scene_file_tag, so a saved
project's ids always match its media files.
"""


def scene_file_tag(scene_id):
    """File-name-safe tag for a scene_id.

    Numeric ids zero-pad to three digits so file ordering matches scene
    order; anything else passes through unchanged:
        0 -> '000'   '1' -> '001'   12 -> '012'   'A' -> 'A'
    """
    try:
        return str(int(str(scene_id).strip())).zfill(3)
    except (TypeError, ValueError):
        return str(scene_id) if scene_id is not None else ""


def next_scene_id(scenes):
    """Next free numeric scene_id (as str) above every existing numeric id.

    Non-numeric labels ('A', ...) don't influence the numeric counter, so
    mixing them with '1', '2', ... stays collision-free.
    """
    top = 0
    for scene in scenes or []:
        if not isinstance(scene, dict):
            continue
        try:
            top = max(top, int(str(scene.get('scene_id')).strip()))
        except (TypeError, ValueError):
            continue
    return str(top + 1)


def scene_id_sort_key(scene_id):
    """Sort key ordering numeric scene_ids numerically, labels after, last."""
    try:
        return (0, int(str(scene_id).strip()), '')
    except (TypeError, ValueError):
        return (1, 0, str(scene_id) if scene_id is not None else '')
