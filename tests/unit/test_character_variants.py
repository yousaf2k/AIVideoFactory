"""
Unit tests for character sheet variants: multiple reference sheets per
character, auto-assigned per scene via variants[].scenes, with a manual
per-shot override (shot['character_variants']).

Covers:
- sync_shot_video_refs (r2v): scene routing, per-shot override winning over
  the scene default, unknown-variant fallback to the base sheet, idempotency
- sync_character_asset_refs (i2v twin): same routing
- build_characters_block: variant lines surface in the STORY CHARACTERS block
"""
import json
import os
import sys

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core.project_manager import ProjectManager
from core.shot_planner import build_characters_block


@pytest.fixture
def projects_dir(tmp_path):
    d = tmp_path / "projects"
    d.mkdir()
    return str(d)


def _make_project(pm, projects_dir, project_id, vgt="r2v"):
    pm.create_project("test idea", project_id=project_id, video_generation_type=vgt)
    pdir = os.path.join(projects_dir, project_id)
    os.makedirs(os.path.join(pdir, "images"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "backgrounds"), exist_ok=True)
    os.makedirs(os.path.join(pdir, "references"), exist_ok=True)
    return pdir


def _touch(projects_dir, project_id, media_dir, filename):
    path = os.path.join(projects_dir, project_id, media_dir, filename)
    with open(path, "wb") as f:
        f.write(b"x")
    return f"output/projects/{project_id}/{media_dir}/{filename}"


def _write_story(projects_dir, project_id, story):
    with open(os.path.join(projects_dir, project_id, "story.json"), "w", encoding="utf-8") as f:
        json.dump(story, f)


def _write_shots(projects_dir, project_id, shots):
    with open(os.path.join(projects_dir, project_id, "shots.json"), "w", encoding="utf-8") as f:
        json.dump(shots, f)


def _read_shots(projects_dir, project_id):
    with open(os.path.join(projects_dir, project_id, "shots.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def variant_project(projects_dir):
    """r2v project: Rin has a base sheet + a 'battle-worn' variant on scene 1."""
    pm = ProjectManager(projects_dir=projects_dir)
    pid = "project_variants"
    _make_project(pm, projects_dir, pid, vgt="r2v")

    base_sheet = _touch(projects_dir, pid, "images", "shot_000_character_001.png")
    variant_sheet = _touch(projects_dir, pid, "images", "shot_000_var_battle_worn_001.png")
    bg0 = _touch(projects_dir, pid, "backgrounds", "background_000_001.png")
    bg1 = _touch(projects_dir, pid, "backgrounds", "background_001_001.png")

    _write_story(projects_dir, pid, {
        "characters": [{
            "name": "Rin",
            "character_reference_image_path": base_sheet,
            "variants": [{
                "name": "battle-worn",
                "image_prompt": "soot-streaked jacket, torn sleeve",
                "reference_image_path": variant_sheet,
                "scenes": [1],
            }],
        }],
        "props": [],
        "scenes": [
            {"scene_id": 0, "location": "rooftops", "background_image_path": bg0},
            {"scene_id": 1, "location": "battlefield", "background_image_path": bg1},
        ],
    })
    _write_shots(projects_dir, pid, [
        {"index": 1, "scene_id": 0, "characters": ["Rin"]},                # base (no variant for scene 0)
        {"index": 2, "scene_id": 1, "characters": ["Rin"]},                # variant (auto by scene)
        {"index": 3, "scene_id": 0, "characters": ["Rin"],                # manual override wins over scene default
         "character_variants": {"Rin": "battle-worn"}},
        {"index": 4, "scene_id": 1, "characters": ["Rin"],                # unknown variant -> base fallback
         "character_variants": {"Rin": "no-such-variant"}},
    ])
    return pm, pid, base_sheet, variant_sheet, bg0, bg1


class TestSyncVariantRouting:
    def test_scene_routing_and_override(self, variant_project, projects_dir):
        pm, pid, base_sheet, variant_sheet, bg0, bg1 = variant_project
        assert pm.sync_shot_video_refs(pid) == 4
        shots = _read_shots(projects_dir, pid)
        # scene 0, no override -> base sheet
        assert shots[0]["reference_asset_ids"] == [
            f"p/{pid}/images/shot_000_character_001.png",
            f"p/{pid}/backgrounds/background_000_001.png",
        ]
        # scene 1 -> variant replaces the base sheet in the same slot
        assert shots[1]["reference_asset_ids"] == [
            f"p/{pid}/images/shot_000_var_battle_worn_001.png",
            f"p/{pid}/backgrounds/background_001_001.png",
        ]
        # manual override wins even though scene 0 has no scene default
        assert shots[2]["reference_asset_ids"] == [
            f"p/{pid}/images/shot_000_var_battle_worn_001.png",
            f"p/{pid}/backgrounds/background_000_001.png",
        ]
        # unknown override name -> base fallback
        assert shots[3]["reference_asset_ids"] == [
            f"p/{pid}/images/shot_000_character_001.png",
            f"p/{pid}/backgrounds/background_001_001.png",
        ]

    def test_idempotent_with_variants(self, variant_project):
        pm, pid, *_ = variant_project
        assert pm.sync_shot_video_refs(pid) == 4
        assert pm.sync_shot_video_refs(pid) == 0

    def test_regen_swap(self, variant_project, projects_dir):
        """Regenerating a variant sheet swaps the attached ref in place."""
        pm, pid, *_ = variant_project
        pm.sync_shot_video_refs(pid)
        new_sheet = _touch(projects_dir, pid, "images", "shot_000_var_battle_worn_002.png")

        def regen(story):
            story["characters"][0]["variants"][0]["reference_image_path"] = new_sheet
        pm.update_story_safely(pid, regen)

        assert pm.sync_shot_video_refs(pid) >= 1
        shots = _read_shots(projects_dir, pid)
        assert shots[1]["reference_asset_ids"][0] == f"p/{pid}/images/shot_000_var_battle_worn_002.png"

    def test_i2v_twin_routing(self, projects_dir):
        pm = ProjectManager(projects_dir=projects_dir)
        pid = "project_variants_i2v"
        _make_project(pm, projects_dir, pid, vgt="i2v")

        base_sheet = _touch(projects_dir, pid, "images", "shot_000_character_001.png")
        variant_sheet = _touch(projects_dir, pid, "images", "shot_000_var_armed_001.png")

        _write_story(projects_dir, pid, {
            "characters": [{
                "name": "Rin",
                "character_reference_image_path": base_sheet,
                "variants": [{"name": "armed", "reference_image_path": variant_sheet, "scenes": [1]}],
            }],
            "props": [],
            "scenes": [
                {"scene_id": 0, "location": "a", "background_image_path": None},
                {"scene_id": 1, "location": "b", "background_image_path": None},
            ],
        })
        _write_shots(projects_dir, pid, [
            {"index": 1, "scene_id": 0, "characters": ["Rin"]},
            {"index": 2, "scene_id": 1, "characters": ["Rin"]},
        ])
        assert pm.sync_character_asset_refs(pid) == 2
        shots = _read_shots(projects_dir, pid)
        assert shots[0]["reference_asset_ids"] == [f"p/{pid}/images/shot_000_character_001.png"]
        assert shots[1]["reference_asset_ids"] == [f"p/{pid}/images/shot_000_var_armed_001.png"]


class TestCharactersBlockVariants:
    def test_variant_lines_in_block(self):
        block = build_characters_block([{
            "name": "Rin",
            "image_prompt": "young courier",
            "variants": [
                {"name": "battle-worn", "image_prompt": "soot-streaked jacket", "scenes": [7, 8]},
                {"name": "no-scenes", "image_prompt": "", "scenes": []},
            ],
        }])
        assert "- Rin: young courier" in block
        assert "variant 'battle-worn' (scenes 7, 8): soot-streaked jacket" in block
        # entries without a scene list render without the scene note
        assert "variant 'no-scenes'" in block
        assert "'no-scenes' (" not in block

    def test_no_variants_no_lines(self):
        block = build_characters_block([{"name": "Rin", "image_prompt": "courier"}])
        assert "variant" not in block
