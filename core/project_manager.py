"""
Project Manager - Tracks progress and enables crash recovery
Saves all outputs (story, shots, images) and tracks completion status
"""
import json
import os
import re
import time
from datetime import datetime
import contextlib
from core.logger_config import get_logger
from core import json_atomic
from core.character_matching import (
    canonicalize_name_list,
    resolve_character_name,
)
import config


# Get logger for project management
logger = get_logger(__name__)


def _name_in_prompt(name, prompt, prompt_lower=None):
    """True when the character name appears in the prompt.

    Full-name matching is a case-insensitive substring. The single-word
    fallback (e.g. 'Jamshed' for 'Inspector Jamshed') requires the word to be
    capitalized in the prompt — proper noun — so 'rich shadow detail' does not
    attach The Shadow to every moody-lit shot. Prompts written entirely in
    lowercase fall back to a case-insensitive whole-word match."""
    if prompt_lower is None:
        prompt_lower = (prompt or '').lower()
    name_lower = name.lower()
    if name_lower in prompt_lower:
        return True
    # Strip punctuation per word — display names carry qualifiers like
    # "(White Snake)" and a bare "(white" would build an invalid regex
    words = [re.sub(r"\W", "", w) for w in name_lower.split()]
    words = [w for w in words if len(w) >= 4]
    if not words or not prompt:
        return False
    if not any(c.isupper() for c in prompt):
        return any(re.search(rf"\b{re.escape(w)}\b", prompt_lower) for w in words)
    return any(re.search(rf"\b{w.capitalize()}\b", prompt) for w in words)


# VFX words mark light/mist/aura descriptions in <Prop or VFX> sections —
# not tangible objects, so no reference sheet can be generated for them.
# Deliberately excludes object-ish words like "beam"/"ray" ("from the beam",
# "iron beam" are locations/props, not effects).
_VFX_HINT_RE = re.compile(
    r"\b(glow\w*|light\w*|mist\w*|fog|sparkl\w*|haze|shadow\w*|dust|"
    r"smoke|reflection\w*|particle\w*|aura|bokeh)\b", re.I)
# Quantity-led descriptions ("Dozens of glowing oil lanterns drifting...") are
# ambient plural effects covering the scene, not a single referenceable object
_PROP_QUANTITY_WORDS = {
    "dozens", "hundreds", "thousands", "several", "many", "few", "couple",
    "countless", "swarm", "cluster", "bunch", "handful", "tons", "myriad",
}
# Material/craft adjectives distinguish prop variants ("paper lantern" vs
# "tin lantern") — containment merging must NOT merge across them
_PROP_MATERIAL_WORDS = {
    "paper", "tin", "brass", "bronze", "copper", "iron", "steel", "wooden",
    "wood", "carved", "glass", "golden", "gold", "silver", "crystal",
    "porcelain", "ceramic", "leather", "silk", "velvet", "painted", "ornate",
    "weathered", "rusted", "wicker", "bamboo", "clay", "stone", "marble",
}
# Filler words dropped when deriving a prop name from its description
_PROP_NAME_STOPWORDS = {
    "a", "an", "the", "and", "or", "its", "his", "her", "their", "on", "in",
    "at", "of", "to", "for", "with", "small", "tiny", "little", "large",
    "big", "single", "one", "warm", "cold", "hot", "bright", "dim", "soft",
    "gentle", "faint", "glowing", "floating", "drifting", "bobbing", "old",
}


def _significant_words(name):
    """Lowercase significant words of a prop name (possessive 's removed)."""
    cleaned = re.sub(r"[’']s\b", "", (name or "").strip(), flags=re.I)
    return [w.lower() for w in re.findall(
        r"[A-Za-zÀ-ÿ\u0400-\u04FF\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF"
        r"\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", cleaned)
        if len(w) > 1 or not w.lower().startswith("s")]


def _props_merge_compatible(name_a, name_b):
    """True when two prop names denote the same object for merging.

    One name's significant words must fully contain the other's, and the
    difference must not include a material/craft adjective ("paper" vs "tin"
    lanterns are different props even though both contain "lantern").
    """
    a, b = set(_significant_words(name_a)), set(_significant_words(name_b))
    if not a or not b:
        return False
    smaller, larger = (a, b) if a <= b else (b, a) if b <= a else (None, None)
    if smaller is None:
        return False
    return not (larger - smaller) & {w for w in _PROP_MATERIAL_WORDS}


# <Prop> sections of a singularity video prompt. Most models number the tags
# following the <Subject N> convention (<Prop 1>, <Prop 2>, …); the template's
# unnumbered <Prop> and the legacy combined <Prop or VFX> are equally valid.
# retention_analysis lines ("<Prop 1> (Shot 1): …") don't match — the ">" is
# not directly followed by the colon there.
_PROP_TAG_RE = re.compile(r"<Prop(?:\s+\d+)?>:\s*([^\n<]+)")
_PROP_OR_VFX_TAG_RE = re.compile(r"<Prop or VFX>:\s*([^\n<]+)")
# The capture stops at the next "<", so trailing slot references are left
# dangling on the description ("…; cite " from "; cite <Picture 4>",
# "… appearance inherited from " from "inherited from <Picture 3>") — strip them.
_PROP_SLOT_SUFFIX_RE = re.compile(
    r"[;,]?\s*(?:[\w\s]*?inheri\w+\s+from|cite[sd]?|referen\w+)\s*$", re.I)


def _prop_section_texts(video_prompt):
    """Cleaned texts of all <Prop N>/<Prop> / legacy <Prop or VFX> sections of
    a video prompt (citation and inheritance suffixes stripped, no filtering).
    Used both to derive prop candidates and to fill missing prompts on
    planner-named props."""
    sections = _PROP_TAG_RE.findall(video_prompt or "")
    sections += _PROP_OR_VFX_TAG_RE.findall(video_prompt or "")
    out = []
    for raw in sections:
        desc = raw.strip()
        if not desc:
            continue
        desc = _PROP_SLOT_SUFFIX_RE.sub("", desc).strip(" ;,.")
        if desc:
            out.append(desc)
    return out


def _prop_candidates_from_video_prompt(video_prompt):
    """Extract (name, description) prop candidates from a singularity-format
    video prompt's prop sections.

    The planner sometimes defines props only here (leaving shot['props']
    empty), which leaves the <Picture N> slot the section inherits from
    without an attached reference. Numbered (<Prop 1>…) and unnumbered <Prop>
    tags are both parsed; <VFX> sections are never harvested. The legacy
    combined <Prop or VFX> tag is still parsed but filtered heuristically —
    VFX-only descriptions (glows, mists, light rays) and quantity-led ambient
    effects are skipped.
    """
    out = []
    seen_names = set()
    for desc in _prop_section_texts(video_prompt):
        # Name = the head noun phrase before the first clause boundary
        head = re.split(
            r"\bwith\b|\bthat\b|\bwhich\b|\bwhose\b|\binherited\b|\bcasting\b|"
            r"\bhovering\b|\bdrifting\b|,|;|—", desc, flags=re.I)[0]
        words = [w for w in re.findall(
            r"[A-Za-zÀ-ÿ\u0400-\u04FF\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", head)
            if w.lower() not in _PROP_NAME_STOPWORDS and len(w) > 1]
        if not words:
            continue
        # Quantity-led head ("Dozens of ...") = ambient plural effect
        if words[0].lower() in _PROP_QUANTITY_WORDS:
            continue
        # VFX descriptions (lantern glow, mist...) are not attachable props
        if any(_VFX_HINT_RE.search(w) for w in words):
            continue
        # English noun phrases end with the head noun — keep it. A 4-word
        # head keeps all words ("Tall Wooden Grandfather Clock"); longer
        # heads trail into prepositional phrases, so stay on the first three.
        name_words = words[:4] if len(words) == 4 else words[:3]
        name = " ".join(name_words).title()
        if name in seen_names:
            continue
        seen_names.add(name)
        out.append((name, desc))
    return out


class ProjectManager:
    # Single lock guarding all JSON read-modify-write transactions of one
    # project (shots.json, meta, story.json) so multi-file updates stay atomic.
    PROJECT_LOCK_NAME = ".project_lock"
    # Per-shot user settings (shots_settings.json): authored in the UI, never
    # by the LLM, keyed by shot id. Merged onto the shot dicts by _load_shots
    # and stripped again by _save_shots, so this file stays their only home.
    SHOT_SETTINGS_FILENAME = "shots_settings.json"
    # Known settings and their defaults. A stored value equal to its default
    # is dropped, so the file only lists shots with non-default settings.
    SHOT_SETTINGS_DEFAULTS = {"shotbookmark": False}

    def __init__(self, projects_dir=None):
        if projects_dir is None:
            # Import here to avoid circular dependencies
            import config
            self.projects_dir = getattr(config, 'ABS_PROJECTS_DIR', "output/projects")
        else:
            self.projects_dir = projects_dir

        os.makedirs(self.projects_dir, exist_ok=True)

    def _project_lock_path(self, project_id: str) -> str:
        project_dir = os.path.join(self.projects_dir, project_id)
        os.makedirs(project_dir, exist_ok=True)
        return os.path.join(project_dir, self.PROJECT_LOCK_NAME)

    @contextlib.contextmanager
    def lock_project(self, project_id: str, timeout: int = 30):
        """
        File-based lock to prevent concurrent read-modify-write collisions on a
        project's JSON files. Re-entrant within a process/thread and safe
        across processes (atomic directory creation, stale-lock recovery).
        """
        with json_atomic.file_lock(self._project_lock_path(project_id), timeout=timeout):
            yield

    def update_shots_safely(self, project_id: str, modify_func):
        """
        Atomically loads, modifies, and saves shots.json with explicit file locking.

        The shot list is always re-read from disk inside the lock — never taken
        from an in-memory snapshot — so concurrent writers cannot overwrite
        each other's updates.

        Args:
            project_id: The ID of the project.
            modify_func: A callable that accepts a list of shot dictionaries or None and updates in-place.
        """
        with self.lock_project(project_id):
            shots = self._load_shots(project_id)
            modify_func(shots)
            self._save_shots(project_id, shots)
            return shots

    def update_meta_safely(self, project_id: str, modify_func):
        """
        Atomically loads, modifies, and saves project metadata with explicit file locking.

        Args:
            project_id: The ID of the project.
            modify_func: A callable that accepts a metadata dictionary and updates it in-place.
        """
        with self.lock_project(project_id):
            meta = self.load_project(project_id)
            if not meta:
                logger.warning(f"Metadata not found for project: {project_id}")
                return None
            modify_func(meta)
            self._save_meta(project_id, meta)
            return meta

    def update_story_safely(self, project_id: str, modify_func):
        """
        Atomically loads, modifies, and saves story.json with explicit file locking.

        The story is always re-read from disk inside the lock, so writers that
        ran to completion while this generation was in flight (e.g. a parallel
        character-image completion) are never overwritten by a stale snapshot.

        Args:
            project_id: The ID of the project.
            modify_func: A callable that accepts the parsed story dict and updates it in-place.

        Returns:
            The updated story dict, or None if story.json is missing/corrupt.
        """
        story_path = os.path.join(self.get_project_dir(project_id), "story.json")
        with self.lock_project(project_id):
            if not os.path.exists(story_path):
                logger.warning(f"Story file not found for locked update: {story_path}")
                return None
            story = json_atomic.read_json(story_path, default=None)
            if story is None:
                logger.error(f"Malformed story.json for project: {project_id}")
                return None
            modify_func(story)
            json_atomic.atomic_write_json(story_path, story, indent=4)
            return story

    def _shot_settings_path(self, project_id: str) -> str:
        return os.path.join(self.get_project_dir(project_id), self.SHOT_SETTINGS_FILENAME)

    def _load_shot_settings(self, project_id: str) -> dict:
        """shots_settings.json as {shot_id: {setting: value}}; {} when missing or corrupt."""
        data = json_atomic.read_json(self._shot_settings_path(project_id), default={})
        if not isinstance(data, dict):
            logger.error(f"Malformed {self.SHOT_SETTINGS_FILENAME} for project: {project_id}")
            return {}
        return {shot_id: entry for shot_id, entry in data.items() if isinstance(entry, dict)}

    def _write_shot_settings(self, project_id: str, settings: dict) -> None:
        """Write shots_settings.json; an empty table removes the file instead."""
        path = self._shot_settings_path(project_id)
        if settings:
            json_atomic.atomic_write_json(path, settings)
        elif os.path.exists(path):
            os.remove(path)

    @staticmethod
    def _drop_orphaned_settings(settings: dict, shots: list) -> None:
        """Remove entries whose shot is no longer in ``shots`` (in place)."""
        live_ids = {str(s.get('id')) for s in shots if isinstance(s, dict) and s.get('id')}
        for shot_id in [sid for sid in settings if sid not in live_ids]:
            del settings[shot_id]

    @classmethod
    def _carried_shot_settings(cls, shots: list) -> dict:
        """Settings table carried by ``shots``: the merged copies _load_shots
        puts on shot dicts, with default-valued ones dropped."""
        table = {}
        for shot in shots:
            if not isinstance(shot, dict) or not shot.get('id'):
                continue
            entry = {field: shot[field] for field, default in cls.SHOT_SETTINGS_DEFAULTS.items()
                     if field in shot and shot[field] != default}
            if entry:
                table[str(shot['id'])] = entry
        return table

    def _sync_shot_settings(self, project_id: str, shots: list, replace: bool = False) -> None:
        """
        Bring shots_settings.json in line with ``shots``. Best effort: this is
        housekeeping after a shots.json write, so a failure must never fail
        that write.

        Entries whose shot is gone are dropped. They are not harmless:
        sequential planners re-issue ids ('shot_001'), so a re-planned shot
        would inherit its predecessor's settings — and since the id matches,
        that case needs ``replace``: the table is then rebuilt from the
        settings the incoming shot dicts carry (see _load_shots), which is
        what a (re-)planning save wants. Planner output carries none, so a
        replaced shot starts clean even under a re-issued id, while shots kept
        from the loaded list (scene re-plan) keep theirs.
        """
        path = self._shot_settings_path(project_id)
        if not replace and not os.path.exists(path):
            return
        try:
            with self.lock_project(project_id):
                current = self._load_shot_settings(project_id)
                if replace:
                    target = self._carried_shot_settings(shots)
                else:
                    target = current
                    self._drop_orphaned_settings(target, shots)
                if target != current or (not target and os.path.exists(path)):
                    self._write_shot_settings(project_id, target)
        except Exception as e:
            logger.warning(f"Could not sync shot settings for project {project_id}: {e}")

    def update_shot_settings_safely(self, project_id: str, shot_id=None, shot_index=None, settings: dict = None):
        """
        Atomically update one shot's user settings in shots_settings.json.

        The shot list and the settings file are re-read inside the lock; the
        shot is located by id, falling back to its 1-based index. A shot that
        still has no id gets one (persisted to shots.json) so its settings
        survive reorders. Only known settings (SHOT_SETTINGS_DEFAULTS) are
        stored; a value equal to its default is removed, and a table left
        empty removes the file.

        Returns the shot's settings after the update, or None if the shot was
        not found.
        """
        with self.lock_project(project_id):
            shots = self._load_shots(project_id)
            target = self._find_shot(shots, shot_id, shot_index)
            if target is None:
                return None

            if not target.get('id'):
                import uuid
                target['id'] = str(uuid.uuid4())[:8]
                self._save_shots(project_id, shots)

            table = self._load_shot_settings(project_id)
            self._drop_orphaned_settings(table, shots)
            shot_id = str(target['id'])
            entry = {f: v for f, v in table.get(shot_id, {}).items() if f in self.SHOT_SETTINGS_DEFAULTS}
            for field, default in self.SHOT_SETTINGS_DEFAULTS.items():
                if settings and settings.get(field) is not None:
                    if settings[field] == default:
                        entry.pop(field, None)
                    else:
                        entry[field] = settings[field]
            if entry:
                table[shot_id] = entry
            else:
                table.pop(shot_id, None)
            self._write_shot_settings(project_id, table)
            return dict(entry)

    def sync_character_asset_refs(self, project_id: str) -> int:
        """
        Attach each character's reference image to that character's shots as a
        project-media asset reference (reference_asset_ids), so image generation
        consumes asset references directly instead of resolving references from
        character objects at generation time.

        A shot is matched to characters explicitly (shot['characters'] name list,
        else character_name). Shot names are matched tolerantly against the
        story cast — the story names characters with display qualifiers
        ("Chi She (Red Snake)") while shots usually carry the short form
        ("Chi She"), so exact equality would drop most matches. Resolved names
        are canonicalized back onto shot['characters'] (story display names),
        so the UI and later syncs match exactly. When the shot carries no
        character attribution at all, the character names are matched against
        the shot's image_prompt — the same matching the old generation-time
        lookup used, but done once at attach time where the result is visible
        and editable per shot. Prompt-discovered names are also persisted on
        shot['characters'] so the UI can show them.

        Only standard (non-FLFI2V) shots are touched — FLFI2V shots resolve
        then/now references from the character separately. Refs the sync
        attached earlier are tracked per shot (synced_character_asset_refs) and
        replaced on the next sync, so regenerating a character image swaps the
        attached refs instead of accumulating old versions; a manually attached
        ref that equals the character's current reference image is adopted into
        that tracking, while other user-attached refs are never touched. The
        character refs are appended after user refs (order = priority, first is
        primary). Idempotent.

        For i2v projects the owning scene's background image is also attached
        after the character refs (tracked alongside them) — i2v references feed
        image generation only, and videos consume the generated shot image, so
        the background never reaches video generation. Skipped for t2v, which
        generates no first-frame images at all.

        Returns the number of shots updated.
        """
        story = self.get_story(project_id)
        meta = self.load_project(project_id) or {}
        # In r2v projects sync_shot_video_refs owns reference attachment under
        # synced_video_ref_asset_refs; delegating prevents callers from
        # attaching a second copy under synced_character_asset_refs and leaving
        # stale r2v refs behind.
        if (meta.get('video_generation_type') or 'i2v') == 'r2v':
            return self.sync_shot_video_refs(project_id)
        attach_backgrounds = (meta.get('video_generation_type') or 'i2v') == 'i2v'
        scenes = (story or {}).get('scenes') or []
        characters = (story or {}).get('characters') or []
        if not characters and not attach_backgrounds:
            return 0

        # lowercased name -> display name, and lowercased name -> asset ref
        # (only for characters that actually have a usable reference image)
        display_names = {}
        refs_by_name = {}
        variant_refs_by_name = {}
        for char in characters:
            name = (char.get('name') or '').strip()
            if not name:
                continue
            display_names[name.lower()] = name
            ref_path = char.get('character_reference_image_path')
            if ref_path:
                asset_ref = self._project_media_asset_ref(project_id, self.relativize_path(ref_path))
                if asset_ref:
                    refs_by_name[name.lower()] = asset_ref
            variant_entries = []
            for v in char.get('variants') or []:
                if not isinstance(v, dict):
                    continue
                v_name = (v.get('name') or '').strip()
                v_path = v.get('reference_image_path')
                if not v_name or not v_path:
                    continue
                asset_ref = self._project_media_asset_ref(project_id, self.relativize_path(v_path))
                if asset_ref:
                    variant_entries.append((v_name, {str(s) for s in (v.get('scenes') or [])}, asset_ref))
            if variant_entries:
                variant_refs_by_name[name.lower()] = variant_entries
        if not display_names and not attach_backgrounds:
            return 0
        cast_names = list(display_names.values())

        def pick_variant_ref(display, shot):
            """Mirror of sync_shot_video_refs' variant pick: per-shot manual
            override wins, then the variant whose scene list contains this
            shot's scene, else None (caller falls back to the base sheet)."""
            lower = display.lower()
            overrides = shot.get('character_variants') or {}
            wanted = overrides.get(display)
            for v_name, _scenes, ref in (variant_refs_by_name.get(lower) or []):
                if wanted and v_name == wanted:
                    return ref
            if wanted:
                return None
            scene_id = shot.get('scene_id')
            for v_name, v_scenes, ref in (variant_refs_by_name.get(lower) or []):
                if scene_id is not None and str(scene_id) in v_scenes:
                    return ref
            return None

        # Owning-scene background refs (i2v only) — keyed str(scene_id)
        bg_ref = {}
        if attach_backgrounds:
            for scene in scenes:
                sid = scene.get('scene_id')
                path = scene.get('background_image_path')
                if sid is not None and path:
                    asset_ref = self._project_media_asset_ref(project_id, self.relativize_path(path))
                    if asset_ref:
                        bg_ref[str(sid)] = asset_ref

        def explicit_shot_names(shot):
            raw = [n for n in (shot.get('characters') or []) if (n or '').strip()]
            if not raw:
                cn = (shot.get('character_name') or '').strip()
                raw = [cn] if cn else []
            resolved = []
            for n in raw:
                display = resolve_character_name(n, cast_names)
                if display and display not in resolved:
                    resolved.append(display)
            return resolved

        def prompt_matched_names(shot):
            if shot.get('characters') or (shot.get('character_name') or '').strip():
                return []
            prompt = shot.get('image_prompt') or ''
            if not prompt:
                return []
            prompt_lower = prompt.lower()
            return [name for lower, name in display_names.items()
                    if _name_in_prompt(name, prompt, prompt_lower)]

        updated = 0

        def modify(shots):
            nonlocal updated
            for shot in shots:
                if shot.get('is_flfi2v'):
                    continue
                explicit = explicit_shot_names(shot)
                matched = explicit or prompt_matched_names(shot)
                prompt_matched = [] if explicit else matched
                matched_refs = []
                for display in matched:
                    ref = pick_variant_ref(display, shot) or refs_by_name.get(display.lower())
                    if ref and ref not in matched_refs:
                        matched_refs.append(ref)

                # i2v: attach the owning scene's background after the character
                # refs (characters stay primary) — tracked alongside them so a
                # regenerated background replaces the attached one on the next
                # sync, exactly like character sheets.
                if attach_backgrounds:
                    scene_bg = bg_ref.get(str(shot.get('scene_id')))
                    if scene_bg and scene_bg not in matched_refs:
                        matched_refs.append(scene_bg)

                # Persist discovered attribution (prompt matching) so the UI and
                # later syncs can use it — never overwrite existing attribution;
                # explicit attribution gets canonicalized to story display names
                # (e.g. 'Chi She' -> 'Chi She (Red Snake)') so chips and refs
                # line up with the story cast
                original_characters = shot.get('characters')
                if prompt_matched and not original_characters:
                    shot['characters'] = list(prompt_matched)
                elif explicit and original_characters:
                    canonical, _ = canonicalize_name_list(
                        shot.get('characters') or [], cast_names)
                    if canonical != original_characters:
                        shot['characters'] = canonical

                original_refs = shot.get('reference_asset_ids') or []
                synced = shot.get('synced_character_asset_refs') or []
                # Drop only stale synced refs — still-current ones keep their
                # position (re-appending would change which ref is primary)
                stale = [r for r in synced if r not in matched_refs]
                refs = [r for r in original_refs if r not in stale]
                for ref in matched_refs:
                    if ref not in refs:
                        refs.append(ref)
                if (refs == original_refs and synced == matched_refs
                        and shot.get('characters') == original_characters):
                    continue
                shot['reference_asset_ids'] = refs
                shot['synced_character_asset_refs'] = matched_refs
                updated += 1

        self.update_shots_safely(project_id, modify)
        if updated:
            logger.info(f"Attached character asset references to {updated} shot(s) in project {project_id}")
        return updated

    def sync_shot_video_refs(self, project_id: str) -> int:
        """
        Attach reference images to each shot of an r2v project for
        reference-to-video generation, in priority order:

            1. character sheets of shot['characters'] (fallback: character_name)
            2. background reference — the shot's own generated image when one
               exists (a composed frame beats the raw sheet), else the owning
               scene's background sheet
            3. prop sheets of shot['props']

        Character and prop names resolve tolerantly against the story cast —
        story display names carry qualifiers ("Chi She (Red Snake)") that shot
        names usually drop ("Chi She") — and resolve to the story spelling on
        shot['characters'] / shot['props'].

        Only runs when the project's video_generation_type is 'r2v' (in r2v
        projects this supersedes sync_character_asset_refs, so the character
        ref is never attached twice under two tracking keys). Refs attached by
        earlier syncs are tracked per shot (synced_video_ref_asset_refs) and
        replaced on the next sync, so regenerating a sheet swaps the attached
        ref instead of accumulating old versions. User-attached refs are never
        touched. Idempotent.

        Returns the number of shots updated.
        """
        meta = self.load_project(project_id)
        if (meta or {}).get('video_generation_type') != 'r2v':
            return 0

        story = self.get_story(project_id) or {}
        characters = story.get('characters') or []
        props = story.get('props') or []
        scenes = story.get('scenes') or []

        char_ref = {}
        char_variant_refs = {}
        char_names = set()
        for char in characters:
            name = (char.get('name') or '').strip()
            if not name:
                continue
            char_names.add(name)
            path = char.get('character_reference_image_path')
            if path:
                ref = self._project_media_asset_ref(project_id, self.relativize_path(path))
                if ref:
                    char_ref[name] = ref
            # Alternate sheets (outfits, weapon states): kept per variant so the
            # per-shot pick can swap the base sheet without adding a slot
            variant_entries = []
            for v in char.get('variants') or []:
                if not isinstance(v, dict):
                    continue
                v_name = (v.get('name') or '').strip()
                v_path = v.get('reference_image_path')
                if not v_name or not v_path:
                    continue
                v_ref = self._project_media_asset_ref(project_id, self.relativize_path(v_path))
                if v_ref:
                    variant_entries.append((v_name, {str(s) for s in (v.get('scenes') or [])}, v_ref))
            if variant_entries:
                char_variant_refs[name] = variant_entries

        def pick_character_ref(display, shot):
            """Resolve one shot character to its sheet ref: a manual per-shot
            override (shot['character_variants']) wins, then the variant whose
            scene list contains this shot's scene, then the base sheet."""
            overrides = shot.get('character_variants') or {}
            wanted = overrides.get(display)
            for v_name, _scenes, v_ref in (char_variant_refs.get(display) or []):
                if wanted and v_name == wanted:
                    return v_ref
            if not wanted:
                scene_id = shot.get('scene_id')
                for v_name, v_scenes, v_ref in (char_variant_refs.get(display) or []):
                    if scene_id is not None and str(scene_id) in v_scenes:
                        return v_ref
            return char_ref.get(display)

        prop_ref = {}
        prop_names = set()
        for prop in props:
            name = (prop.get('name') or '').strip()
            if not name:
                continue
            prop_names.add(name)
            path = prop.get('reference_image_path')
            if path:
                ref = self._project_media_asset_ref(project_id, self.relativize_path(path))
                if ref:
                    prop_ref[name] = ref

        bg_ref = {}
        for scene in scenes:
            sid = scene.get('scene_id')
            path = scene.get('background_image_path')
            if sid is not None and path:
                ref = self._project_media_asset_ref(project_id, self.relativize_path(path))
                if ref:
                    bg_ref[str(sid)] = ref

        updated = 0

        def modify(shots):
            nonlocal updated
            for shot in shots:
                if shot.get('is_flfi2v'):
                    continue

                # Priority fill: characters -> background -> props (D2 order).
                # Shot names resolve tolerantly against the story cast (story
                # display names carry qualifiers shots drop) and are
                # canonicalized to the story spelling for the same reason as
                # the character-only sync.
                refs = []
                names_changed = False

                shot_characters = shot.get('characters')
                if not shot_characters:
                    name = (shot.get('character_name') or '').strip()
                    shot_characters = [name] if name else []
                resolved_characters = []
                for name in shot_characters:
                    name = (name or '').strip()
                    display = resolve_character_name(name, char_names) if name else None
                    if display:
                        resolved_characters.append(display)
                        ref = pick_character_ref(display, shot)
                        if ref and ref not in refs:
                            refs.append(ref)
                if resolved_characters and shot.get('characters'):
                    canonical, _ = canonicalize_name_list(
                        shot.get('characters') or [], sorted(char_names))
                    if canonical and canonical != shot.get('characters'):
                        shot['characters'] = canonical
                        names_changed = True
                elif not shot_characters:
                    # No explicit attribution: fall back to matching the cast
                    # against the image prompt (same discovery the character
                    # sync uses) and persist it so the UI chips and later
                    # syncs see it.
                    prompt = shot.get('image_prompt') or ''
                    if prompt:
                        prompt_matched = []
                        for display in char_names:
                            if char_ref.get(display) and _name_in_prompt(display, prompt):
                                if display not in prompt_matched:
                                    prompt_matched.append(display)
                        if prompt_matched:
                            shot['characters'] = prompt_matched
                            names_changed = True
                            for display in prompt_matched:
                                ref = pick_character_ref(display, shot)
                                if ref and ref not in refs:
                                    refs.append(ref)

                # Background reference: prefer the shot's own generated image
                # when one exists — a composed, project-consistent frame is a
                # stronger video reference than the raw background sheet — and
                # fall back to the owning scene's background sheet otherwise.
                bg_ref_entry = None
                image_path = shot.get('image_path')
                if image_path and os.path.isfile(image_path):
                    bg_ref_entry = self._project_media_asset_ref(
                        project_id, self.relativize_path(image_path))
                if not bg_ref_entry:
                    bg_ref_entry = bg_ref.get(str(shot.get('scene_id')))
                if bg_ref_entry and bg_ref_entry not in refs:
                    refs.append(bg_ref_entry)

                shot_props = [n for n in (shot.get('props') or []) if (n or '').strip()]
                resolved_props = []
                for name in shot_props:
                    display = resolve_character_name(name, prop_names) if name else None
                    if display:
                        resolved_props.append(display)
                        ref = prop_ref.get(display)
                        if ref and ref not in refs:
                            refs.append(ref)
                if resolved_props and shot.get('props'):
                    canonical_props, _ = canonicalize_name_list(
                        shot.get('props') or [], sorted(prop_names))
                    if canonical_props and canonical_props != shot.get('props'):
                        shot['props'] = canonical_props
                        names_changed = True
                elif not shot_props:
                    # No explicit props: match prop names against the image
                    # prompt and persist the discovery (props only attach when
                    # a reference sheet exists, same as explicit attribution)
                    prompt = shot.get('image_prompt') or ''
                    if prompt:
                        prompt_matched_props = []
                        for display in prop_names:
                            if prop_ref.get(display) and _name_in_prompt(display, prompt):
                                if display not in prompt_matched_props:
                                    prompt_matched_props.append(display)
                        if prompt_matched_props:
                            shot['props'] = prompt_matched_props
                            names_changed = True
                            for display in prompt_matched_props:
                                ref = prop_ref.get(display)
                                if ref and ref not in refs:
                                    refs.append(ref)

                original_refs = shot.get('reference_asset_ids') or []
                synced = shot.get('synced_video_ref_asset_refs') or []
                # Keep user-attached refs (position preserved), drop stale synced ones
                user_refs = [r for r in original_refs if r not in synced]
                # Dedupe while preserving order: a ref attached under another
                # tracking key (e.g. by the character-only sync) can coincide
                # with one this sync attaches, and must not appear twice
                seen = set()
                new_refs = [r for r in (user_refs + refs)
                            if not (r in seen or seen.add(r))]
                if new_refs == original_refs and synced == refs and not names_changed:
                    continue
                shot['reference_asset_ids'] = new_refs
                shot['synced_video_ref_asset_refs'] = refs
                updated += 1

        self.update_shots_safely(project_id, modify)
        if updated:
            logger.info(f"Synced r2v video reference attachments on {updated} shot(s) in project {project_id}")
        return updated

    def sync_story_props(self, project_id: str) -> int:
        """
        Merge prop names referenced by shots into story.props, and harvest
        prop definitions from singularity video prompts.

        Story directors never emit props — only shots directors do (per-shot
        `props` name lists) — but every prop consumer (reference sheets,
        r2v reference sync, agent tools, the edit-story UI) reads story.props.
        This merges the shot-level names into the story cast of props so those
        consumers see them.

        Shots may also define props only inside their video prompt's
        <Prop or VFX> section (leaving shot['props'] empty and the section's
        <Picture N> slot without a reference). Those sections are harvested:
        tangible objects become story props (named from the description head,
        image_prompt set to the description) and are added to the shot's
        props list; VFX-only descriptions (glows, mists, light rays) are
        skipped.

        Existing story.props entries are preserved as-is (their prompts and
        reference sheets survive re-plans); new names are appended in
        first-seen shot order. Names resolving tolerantly to an existing
        entry are skipped, so re-runs are idempotent. Props are never
        removed — user-added props that no shot references stay.

        Returns the number of props added.
        """
        story = self.get_story(project_id) or {}
        shots = self.get_shots(project_id) or []

        existing = story.get('props') or []
        existing_names = [(p.get('name') or '').strip() for p in existing
                          if isinstance(p, dict) and (p.get('name') or '').strip()]

        merged = list(existing)
        added = 0
        # per-shot canonical names to add to shot['props']: {shot_key: [names]}
        shot_additions = {}

        def ensure_prop(raw, image_prompt=None):
            """Resolve a prop name against the story cast, creating a new
            story prop when nothing matches. Returns the canonical name."""
            nonlocal added
            name = (raw or '').strip()
            if not name:
                return None
            display = resolve_character_name(name, existing_names)
            if display:
                return display
            # Containment merge: "Fresh Marigold Garlands" reuses an existing
            # "Marigold Garlands" prop instead of duplicating it — unless the
            # difference is a material adjective ("paper"/"tin" lanterns are
            # genuinely different objects)
            for existing in existing_names:
                if _props_merge_compatible(name, existing):
                    return existing
            existing_names.append(name)
            merged.append({'name': name, **({'image_prompt': image_prompt} if image_prompt else {})})
            added += 1
            return name

        for shot in shots:
            shot_existing = [(n or '').strip() for n in (shot.get('props') or []) if (n or '').strip()]
            additions = []

            def add_to_shot(canonical):
                """Queue a canonical prop name for the shot unless the shot
                already lists it (tolerantly)."""
                if canonical and not resolve_character_name(canonical, shot_existing):
                    additions.append(canonical)
                    shot_existing.append(canonical)

            # Explicit planner-assigned props
            for raw in (shot.get('props') or []):
                add_to_shot(ensure_prop(raw))
            # Harvested <Prop>/<Prop or VFX> sections (r2v singularity format).
            # A section that describes a prop the shot already lists is the
            # SAME object — skip it, never recreate a duplicate.
            for name, desc in _prop_candidates_from_video_prompt(shot.get('video_prompt') or ''):
                desc_words = set(_significant_words(desc))
                if any(set(_significant_words(existing)) <= desc_words
                       for existing in shot_existing):
                    continue
                add_to_shot(ensure_prop(name, desc))
            if additions:
                shot_additions[shot.get('id') or shot.get('index')] = additions

        if added:
            def apply_props(current_story):
                current = current_story.get('props') or []
                current_names = [(p.get('name') or '').strip() for p in current
                                 if isinstance(p, dict) and (p.get('name') or '').strip()]
                for prop in merged:
                    if not resolve_character_name(prop.get('name', ''), current_names):
                        current.append(prop)
                        current_names.append(prop.get('name', ''))
                current_story['props'] = current

            self.update_story_safely(project_id, apply_props)

        if shot_additions:
            def apply_shot_props(current_shots):
                for shot in current_shots:
                    additions = shot_additions.get(shot.get('id') or shot.get('index'))
                    if not additions:
                        continue
                    current_list = shot.get('props') or []
                    current_keys = [norm for n in current_list
                                    if (norm := (n or '').strip())]
                    for canonical in additions:
                        if not resolve_character_name(canonical, current_keys):
                            current_list.append(canonical)
                            current_keys.append(canonical)
                    shot['props'] = current_list

            self.update_shots_safely(project_id, apply_shot_props)

        # Fill empty prompts on story props from matching prop-section
        # descriptions in the shots' video prompts. Planner-named props
        # ('glowing oil lanterns') often have a full description in a
        # <Prop>/<Prop or VFX> section that the name-based merge can't see.
        section_texts = []
        for shot in shots:
            section_texts.extend(_prop_section_texts(shot.get('video_prompt') or ''))
        if section_texts:
            section_word_sets = [set(_significant_words(d)) for d in section_texts]

            def apply_prompt_fills(current_story):
                for prop in current_story.get('props') or []:
                    if (prop.get('image_prompt') or '').strip():
                        continue
                    prop_words = set(_significant_words(prop.get('name', '')))
                    if not prop_words:
                        continue
                    best, best_score = None, 0.0
                    for desc, desc_words in zip(section_texts, section_word_sets):
                        # Every word of the prop name must appear in the
                        # description; prefer the most specific (shortest
                        # relative) match
                        if prop_words <= desc_words:
                            score = len(desc_words & prop_words) / len(desc_words)
                            if score > best_score:
                                best, best_score = desc, score
                    if best:
                        prop['image_prompt'] = best

            self.update_story_safely(project_id, apply_prompt_fills)

        if added or shot_additions:
            logger.info(
                f"Added {added} prop(s) to story.props"
                + (f" and harvested prop tags on {len(shot_additions)} shot(s)" if shot_additions else "")
                + f" in project {project_id}")
        return added

    @staticmethod
    def _project_media_asset_ref(project_id: str, rel_path: str):
        """Convert 'output/projects/{pid}/{media_dir}/{filename}' into the
        'p/{pid}/{media_dir}/{filename}' asset reference, or None when the path
        is not project media in a supported media dir."""
        p = (rel_path or '').replace('\\', '/')
        prefix = f"output/projects/{project_id}/"
        if not p.startswith(prefix):
            return None
        rest = p[len(prefix):]
        media_dir, _, filename = rest.partition('/')
        if not filename or media_dir not in ("images", "references", "backgrounds", "audio", "videos", "music"):
            return None
        return f"p/{project_id}/{rest}"

    def append_shot_media_paths(self, project_id: str, paths, shot_id: str = None,
                                shot_index: int = None, list_field: str = 'image_paths'):
        """
        Append media paths (image/video variations) to a shot's path list.

        The dedupe-and-append happens inside the lock against the FRESH list
        from disk, so concurrent generations adding variations to the same shot
        never drop each other's entries (unlike passing a full list captured
        earlier from a stale snapshot).
        """
        if not paths:
            return

        def modify_shot(shots):
            target_shot = self._find_shot(shots, shot_id, shot_index)
            if not target_shot:
                logger.warning(f"append_shot_media_paths: could not find shot ID={shot_id}, Index={shot_index}")
                return
            path_list = target_shot.get(list_field)
            if not isinstance(path_list, list):
                path_list = []
                target_shot[list_field] = path_list
            existing_abs = {config.resolve_path(p) for p in path_list if p}
            for p in paths:
                if not p:
                    continue
                abs_p = config.resolve_path(p)
                if abs_p not in existing_abs:
                    path_list.append(abs_p)
                    existing_abs.add(abs_p)

        self.update_shots_safely(project_id, modify_shot)

    @staticmethod
    def _find_shot(shots, shot_id=None, shot_index=None):
        """Locate a shot dict by ID (preferred), falling back to 1-based index. Returns None if not found."""
        if shot_id:
            for s in shots:
                if s.get('id') == shot_id:
                    return s
        if shot_index is not None:
            if 0 <= shot_index - 1 < len(shots):
                return shots[shot_index - 1]
        return None

    def update_shot_metadata(self, project_id: str, updates: dict, shot_id: str = None, shot_index: int = None):
        """
        Update metadata for a specific shot using ID (preferred) or index.
        Race-proof: shots.json AND the meta stats are updated under ONE lock,
        with the shot list re-read fresh from disk (never an in-memory snapshot).
        """
        with self.lock_project(project_id):
            shots = self._load_shots(project_id)
            target_shot = self._find_shot(shots, shot_id, shot_index)

            if target_shot:
                # Apply updates
                for key, value in updates.items():
                    target_shot[key] = value

                # Special handling for path lists (image_paths, video_paths)
                # Map specific path fields to their corresponding variation lists
                path_to_list_map = {
                    'image_path': 'image_paths',
                    'then_image_path': 'image_paths',
                    'now_image_path': 'image_paths',
                    'video_path': 'video_paths',
                    'meeting_video_path': 'video_paths',
                    'departure_video_path': 'video_paths'
                }

                for update_key, list_key in path_to_list_map.items():
                    if update_key in updates:
                        path = updates[update_key]
                        if path:
                            # Normalize path to absolute for reliable comparison
                            # (_load_shots ensures existing list items are also absolute)
                            abs_path = config.resolve_path(path)

                            if list_key not in target_shot:
                                target_shot[list_key] = []

                            # Check for existence using absolute path
                            if abs_path not in target_shot[list_key]:
                                target_shot[list_key].append(abs_path)
            else:
                logger.warning(f"Could not find shot to update: ID={shot_id}, Index={shot_index}")

            self._save_shots(project_id, shots)

            # Update metadata stats from the SAME transaction (fresh meta read)
            meta = self.load_project(project_id)
            if meta:
                try:
                    meta.setdefault('stats', {})
                    meta['stats']['images_generated'] = sum(1 for s in shots if s.get('image_generated', False))
                    meta['stats']['videos_rendered'] = sum(1 for s in shots if s.get('video_rendered', False))
                    self._save_meta(project_id, meta)
                except Exception as e:
                    logger.error(f"Failed to update metadata stats in locked block: {e}")
        return True  # Best effort

    def get_latest_project(self):
        """Get the most recent incomplete project, or None if all complete"""
        projects = []

        for item in os.listdir(self.projects_dir):
            item_path = os.path.join(self.projects_dir, item)

            # Check if it's a directory (project folder) and not a backup
            if os.path.isdir(item_path) and "_backup_" not in item:
                meta_file = f"{item}_meta.json"
                meta_path = os.path.join(item_path, meta_file)

                if os.path.exists(meta_path):
                    try:
                        with open(meta_path, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                            projects.append({
                                'file': meta_file,
                                'meta': meta,
                                'timestamp': meta.get('timestamp', ''),
                                'completed': meta.get('completed', False)
                            })
                    except:
                        pass

        if not projects:
            return None

        # Sort by timestamp descending, get most recent
        projects.sort(key=lambda x: x['timestamp'], reverse=True)
        latest = projects[0]

        # Only return if incomplete
        if not latest['completed']:
            return latest['meta']
        return None

    def create_project(self, idea, project_id=None, story_director="default", shots_director="default", total_duration=None, aspect_ratio="16:9", prompt_mode="video", video_generation_type=None, r2v_mode=None, max_shot_duration=None):
        """Create a new project

        Args:
            idea: The video idea/prompt
            project_id: Optional project ID. If not provided, generates timestamp-based ID
            story_director: Story generation director
            shots_director: Shots prompt director
            total_duration: Target video length in seconds
            aspect_ratio: Video aspect ratio ("16:9" or "9:16")
            prompt_mode: Default prompt style for video generation ("video" or "motion")
            video_generation_type: Visual input strategy — "i2v" (image to video,
                today's pipeline), "r2v" (reference to video) or "t2v" (text to video).
                Defaults to "i2v".
            r2v_mode: Prompt mode for r2v projects — "singularity" (MiniMax H3
                Singularity enhanced full-reference format) or "standard".
                Anything else (including None) stores as "standard".
            max_shot_duration: Optional cap on a single shot's planned duration in
                seconds (1-15). None leaves the planner's default range in effect.
        """
        if project_id is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            project_id = f"project_{timestamp}"
        else:
            # Extract timestamp from project_id for consistency
            timestamp = project_id.replace("project_", "")

        logger.info(f"Creating new project: {project_id}")
        logger.debug(f"  Idea: {idea[:100]}...")

        project_dir = os.path.join(self.projects_dir, project_id)
        os.makedirs(project_dir, exist_ok=True)

        if video_generation_type not in ("t2v", "i2v", "r2v", None):
            logger.warning(f"Unknown video_generation_type {video_generation_type!r}; defaulting to i2v")
            video_generation_type = None

        from core.shot_planner import normalize_r2v_mode
        if r2v_mode is not None and str(r2v_mode).lower() not in ("standard", "singularity"):
            logger.warning(f"Unknown r2v_mode {r2v_mode!r}; defaulting to standard")
            r2v_mode = None
        # Only meaningful on r2v projects; stored normalized so the web UI and
        # CLI read one spelling (absent key = standard, pre-Singularity projects)
        r2v_mode = normalize_r2v_mode(r2v_mode) if (video_generation_type or 'i2v') == 'r2v' else None

        meta = {
            'project_id': project_id,
            'timestamp': timestamp,
            'idea': idea,
            'story_director': story_director,
            'shots_director': shots_director,
            'prompt_mode': prompt_mode,
            'video_generation_type': video_generation_type or 'i2v',
            'r2v_mode': r2v_mode,
            'total_duration': total_duration,
            'max_shot_duration': max_shot_duration,
            'aspect_ratio': aspect_ratio,
            'started_at': datetime.now().isoformat(),
            'completed': False,
            'steps': {
                'story': False,
                'scene_graph': False,
                'shots': False,
                'images': False,
                'videos': False,
                'narration': False
            },
            'stats': {
                'total_shots': 0,
                'images_generated': 0,
                'videos_rendered': 0,
                'narration_generated': False
            }
        }

        self._save_meta(project_id, meta)
        logger.info(f"Project created: {project_id}")
        return project_id, meta

    def load_project(self, project_id):
        """Load an existing project"""
        logger.debug(f"Loading project: {project_id}")
        meta_path = os.path.join(self.projects_dir, project_id, f"{project_id}_meta.json")
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError, Exception) as e:
            logger.error(f"Failed to load project meta from {meta_path}: {e}")
            return {}

    def get_project(self, project_id):
        """Get project metadata (alias for load_project)"""
        return self.load_project(project_id)

    def save_story(self, project_id, story_json):
        """Save story output (full replacement, written atomically)"""
        project_dir = os.path.join(self.projects_dir, project_id)
        story_path = os.path.join(project_dir, "story.json")

        logger.debug(f"Saving story to: {story_path}")
        json_atomic.atomic_write_json(story_path, json.loads(story_json) if isinstance(story_json, str) else story_json, indent=2)

        # Update metadata safely
        def modify_meta(meta):
            meta['steps']['story'] = True
        self.update_meta_safely(project_id, modify_meta)

    def save_shots(self, project_id, shots):
        """Save shot data (image prompts, motion prompts) and initialize status fields.

        Full-list replacement — intended for (re-)planning, not for recording
        generation results. Written atomically under the project lock so it can
        never interleave with a concurrent update_shots_safely transaction.
        """
        project_dir = os.path.join(self.projects_dir, project_id)
        shots_path = os.path.join(project_dir, "shots.json")

        # Sort shots by batch_number, then preserve original order within each batch
        # If batch_number is not present, use the original index
        shots_with_batch = [(i, s) for i, s in enumerate(shots)]
        # Sort by batch_number first, then by original index to maintain order within batches
        shots_with_batch.sort(key=lambda x: (x[1].get('batch_number', x[0] + 1), x[0]))

        import uuid

        # Add status fields to each shot with reindexed values (1 to n)
        shots_with_status = []
        for idx, (original_idx, shot) in enumerate(shots_with_batch, start=1):
            shot_data = {
                'id': shot.get('id', str(uuid.uuid4())[:8]),
                'index': idx,
                'duration': shot.get('duration'),
                'image_prompt': shot.get('image_prompt', ''),
                'motion_prompt': shot.get('motion_prompt', ''),
                'video_prompt': shot.get('video_prompt'),
                'prompt_type': shot.get('prompt_type'),
                'camera': shot.get('camera', ''),
                'narration': shot.get('narration'),
                'soundfx_prompt': shot.get('soundfx_prompt'),
                'soundfx_generated': shot.get('soundfx_generated', False),
                'soundfx_path': shot.get('soundfx_path'),
                'music_prompt': shot.get('music_prompt'),
                'music_generated': shot.get('music_generated', False),
                'music_path': shot.get('music_path'),
                # Sticky generation seeds — must survive replans or regenerations
                # stop being reproducible
                'image_seed': shot.get('image_seed'),
                'video_seed': shot.get('video_seed'),
                'soundfx_seed': shot.get('soundfx_seed'),
                'music_seed': shot.get('music_seed'),
                'scene_id': shot.get('scene_id'),
                'batch_number': shot.get('batch_number', idx),
                'reference_asset_ids': shot.get('reference_asset_ids', []),
                'synced_character_asset_refs': shot.get('synced_character_asset_refs', []),
                'synced_video_ref_asset_refs': shot.get('synced_video_ref_asset_refs', []),
                # Character attribution from the shots director (r2v directors emit
                # 'characters'/'props'; the character sync falls back to
                # character_name) — must survive replans or the syncs go blind
                'character_name': shot.get('character_name'),
                'characters': shot.get('characters'),
                'props': shot.get('props'),
                # Status fields
                'image_generated': shot.get('image_generated', False),
                'image_path': shot.get('image_path'),
                'image_paths': shot.get('image_paths', []),  # For multiple image variations
                'video_rendered': shot.get('video_rendered', False),
                'video_path': shot.get('video_path'),
                'video_paths': shot.get('video_paths', []),
                # FLFI2V fields - preserve if present
                'is_flfi2v': shot.get('is_flfi2v', False),
                'character_id': shot.get('character_id'),
                'then_image_prompt': shot.get('then_image_prompt'),
                'then_image_generated': shot.get('then_image_generated'),
                'then_image_path': shot.get('then_image_path'),
                'now_image_prompt': shot.get('now_image_prompt'),
                'now_image_generated': shot.get('now_image_generated'),
                'now_image_path': shot.get('now_image_path'),
                'meeting_video_prompt': shot.get('meeting_video_prompt'),
                'meeting_video_rendered': shot.get('meeting_video_rendered'),
                'meeting_video_path': shot.get('meeting_video_path'),
                'departure_video_prompt': shot.get('departure_video_prompt'),
                'departure_video_rendered': shot.get('departure_video_rendered'),
                'departure_video_path': shot.get('departure_video_path'),
            }
            shots_with_status.append(shot_data)

        # Log batch distribution for debugging
        batch_counts = {}
        for shot in shots_with_status:
            batch_num = shot.get('batch_number', 0)
            batch_counts[batch_num] = batch_counts.get(batch_num, 0) + 1
        logger.info(f"Shots sorted by batch_number: {batch_counts}")

        # Save to shots.json (atomic, under the project lock) and refresh stats
        with self.lock_project(project_id):
            json_atomic.atomic_write_json(shots_path, shots_with_status)

            # Full replacement: settings live on with the shots that carry them
            # (see _sync_shot_settings), not with the ids being replaced
            self._sync_shot_settings(project_id, shots, replace=True)

            meta = self.load_project(project_id)
            if meta:
                meta['stats']['total_shots'] = len(shots)
                meta['steps']['shots'] = True
                self._save_meta(project_id, meta)

    def relativize_path(self, path):
        """Convert an absolute path to a relative path if it's within the project root or output dir"""
        if not path:
            return path
            
        # Normalize slashes first for consistent checking
        path = path.replace('\\', '/')
        
        # If it doesn't look like an absolute path (no drive letter or leading slash on non-windows)
        # and it's already starting with "output/", return as is
        if not os.path.isabs(path) and path.startswith('output/'):
            return path
            
        # 1. Check PROJECT_ROOT (Standard case)
        project_root = getattr(config, 'PROJECT_ROOT', None)
        if project_root:
            project_root_norm = project_root.replace('\\', '/')
            if path.lower().startswith(project_root_norm.lower()):
                try:
                    rel_path = os.path.relpath(path, project_root).replace('\\', '/')
                    return rel_path
                except Exception:
                    pass # Fall through to next check
            
        # 2. Check OUTPUT_DIR (Handle different drives)
        output_dir = getattr(config, 'OUTPUT_DIR', None)
        if output_dir and os.path.isabs(output_dir):
            output_parent = os.path.dirname(output_dir)
            output_parent_norm = output_parent.replace('\\', '/')
            if path.lower().startswith(output_parent_norm.lower()):
                try:
                    # Relativize to the parent of OUTPUT_DIR so it starts with "output/"
                    rel_path = os.path.relpath(path, output_parent).replace('\\', '/')
                    return rel_path
                except Exception:
                    pass
        
        return path

    def mark_image_generated(self, project_id, shot_index, image_path, shot_id=None):
        """Mark that an image has been generated for a shot"""
        normalized_path = self.relativize_path(image_path)
        updates = {
            'image_generated': True,
            'image_path': normalized_path
        }
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def mark_video_rendered(self, project_id, shot_index, video_path=None, shot_id=None):
        """
        Mark that a video has been rendered for a shot
        """
        import os
        # Verify video file exists before marking as rendered
        if video_path and not os.path.exists(video_path):
            logger.warning(f"mark_video_rendered: Video file doesn't exist: {video_path}")
            return

        normalized_path = self.relativize_path(video_path) if video_path else None
        updates = {
            'video_rendered': True
        }
        if normalized_path:
            updates['video_path'] = normalized_path
            
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def mark_step_complete(self, project_id, step_name):
        """Mark a pipeline step as complete"""
        logger.debug(f"Marking step complete: {project_id} - {step_name}")
        def modify_meta(meta):
            meta['steps'][step_name] = True
        self.update_meta_safely(project_id, modify_meta)

    def mark_then_image_generated(self, project_id, shot_index, image_path, shot_id=None):
        """Mark THEN image as generated for FLFI2V shot"""
        normalized_path = self.relativize_path(image_path)
        updates = {
            'then_image_generated': True,
            'then_image_path': normalized_path
        }
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def mark_now_image_generated(self, project_id, shot_index, image_path, shot_id=None):
        """Mark NOW image as generated for FLFI2V shot"""
        normalized_path = self.relativize_path(image_path)
        updates = {
            'now_image_generated': True,
            'now_image_path': normalized_path
        }
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def mark_meeting_video_rendered(self, project_id, shot_index, video_path, shot_id=None):
        """Mark meeting video as rendered for FLFI2V shot"""
        import os
        if video_path and not os.path.exists(video_path):
            logger.warning(f"mark_meeting_video_rendered: Video file doesn't exist: {video_path}")
            return

        normalized_path = self.relativize_path(video_path)
        updates = {
            'meeting_video_rendered': True,
            'meeting_video_path': normalized_path
        }
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def mark_departure_video_rendered(self, project_id, shot_index, video_path, shot_id=None):
        """Mark departure video as rendered for FLFI2V shot"""
        import os
        if video_path and not os.path.exists(video_path):
            logger.warning(f"mark_departure_video_rendered: Video file doesn't exist: {video_path}")
            return

        normalized_path = self.relativize_path(video_path)
        updates = {
            'departure_video_rendered': True,
            'departure_video_path': normalized_path
        }
        self.update_shot_metadata(project_id, updates, shot_id=shot_id, shot_index=shot_index)

    def get_project_dir(self, project_id):
        """Get the directory path for a project"""
        return os.path.join(self.projects_dir, project_id)

    def get_images_dir(self, project_id):
        """Get the images directory for a project"""
        return os.path.join(self.projects_dir, project_id, "images")

    def get_videos_dir(self, project_id):
        """Get the videos directory for a project"""
        return os.path.join(self.projects_dir, project_id, "videos")

    def get_narration_dir(self, project_id):
        """Get the narration directory for a project"""
        return os.path.join(self.projects_dir, project_id, "narration")

    def get_music_dir(self, project_id):
        """Get the music directory for a project (generated scene/shot music)"""
        return os.path.join(self.projects_dir, project_id, "music")

    def get_shots(self, project_id):
        """Get shots from shots.json"""
        return self._load_shots(project_id)

    def get_story(self, project_id):
        """Get story from story.json"""
        return self._load_story(project_id)

    def _load_story(self, project_id):
        """Load story from story.json"""
        project_dir = os.path.join(self.projects_dir, project_id)
        story_path = os.path.join(project_dir, "story.json")

        if os.path.exists(story_path):
            try:
                with open(story_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except json.JSONDecodeError as e:
                logger.error(f"Malformed story.json in {project_id}: {e}")
                return {}
            except Exception as e:
                logger.error(f"Failed to load story from {story_path}: {e}")
                return None
        else:
            logger.warning(f"Story file not found: {story_path}")
            return None

    def _save_meta(self, project_id, meta):
        """Save project metadata (atomic)"""
        project_dir = os.path.join(self.projects_dir, project_id)
        os.makedirs(project_dir, exist_ok=True)

        meta_path = os.path.join(project_dir, f"{project_id}_meta.json")
        json_atomic.atomic_write_json(meta_path, meta)

    def _update_shots_file(self, project_id, shots):
        """Update the shots.json file with current shot data"""
        # This method is kept for backward compatibility but now delegates to _save_shots
        self._save_shots(project_id, shots)

    def _load_shots(self, project_id):
        """Load shots from shots.json, resolving relative paths to absolute"""
        project_dir = self.get_project_dir(project_id)
        shots_path = os.path.join(project_dir, "shots.json")

        if not os.path.exists(shots_path):
            return []

        try:
            with open(shots_path, 'r', encoding='utf-8') as f:
                shots = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"Malformed shots.json in {project_id}: {e}")
            return []
        except Exception as e:
            logger.error(f"Failed to load shots from {shots_path}: {e}")
            return []
            
        # Resolve paths to absolute at runtime
        path_fields = ['image_path', 'video_path', 'then_image_path', 'now_image_path',
                       'meeting_video_path', 'departure_video_path']
        list_path_fields = ['image_paths', 'video_paths']
        for shot in shots:
            for field in path_fields:
                if field in shot and shot[field]:
                    shot[field] = config.resolve_path(shot[field])
            for field in list_path_fields:
                if field in shot and shot[field]:
                    shot[field] = [config.resolve_path(p) for p in shot[field]]

        # Overlay the user settings (shots_settings.json), keyed by shot id.
        # Only known settings are applied, so a hand-added key never reaches a shot.
        settings = self._load_shot_settings(project_id)
        for shot in shots:
            entry = settings.get(str(shot.get('id'))) if shot.get('id') else None
            if entry:
                shot.update({k: v for k, v in entry.items() if k in self.SHOT_SETTINGS_DEFAULTS})

        return shots

    def _save_shots(self, project_id, shots):
        """Save shots to shots.json, ensuring paths are relative"""
        project_dir = self.get_project_dir(project_id)
        shots_path = os.path.join(project_dir, "shots.json")

        # Ensure all paths are relative before saving
        path_fields = ['image_path', 'video_path', 'then_image_path', 'now_image_path',
                       'meeting_video_path', 'departure_video_path']
        list_path_fields = ['image_paths', 'video_paths']
        for shot in shots:
            # User settings live only in shots_settings.json (see _load_shots):
            # a client snapshot may carry the merged copies back, never store them
            for field in self.SHOT_SETTINGS_DEFAULTS:
                shot.pop(field, None)
            for field in path_fields:
                if field in shot:
                    shot[field] = self.relativize_path(shot.get(field))
            for field in list_path_fields:
                if field in shot:
                    shot[field] = [self.relativize_path(p) for p in shot.get(field, [])]

        json_atomic.atomic_write_json(shots_path, shots)
        self._sync_shot_settings(project_id, shots)

    def list_all_projects(self):
        """List all projects with their status"""
        projects = []

        for item in os.listdir(self.projects_dir):
            item_path = os.path.join(self.projects_dir, item)

            # Check if it's a directory (project folder) and not a backup
            if os.path.isdir(item_path) and "_backup_" not in item:
                meta_file = f"{item}_meta.json"
                meta_path = os.path.join(item_path, meta_file)

                if os.path.exists(meta_path):
                    try:
                        with open(meta_path, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                            projects.append(meta)
                    except:
                        pass

        projects.sort(key=lambda x: x['timestamp'], reverse=True)
        return projects
