"""
Stories API endpoints
"""
from fastapi import APIRouter, HTTPException, status, UploadFile, File
from fastapi.responses import JSONResponse
import sys
import os
import json
import logging
import asyncio
import shutil

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../.."))

from web_ui.backend.models.story import (
    UpdateStoryRequest, RegenerateStoryRequest,
    GenerateSceneNarrationRequest, BatchGenerateNarrationRequest,
    GenerateSceneMusicRequest,
    SelectSceneNarrationRequest, BackgroundGenerationRequest
)
from pydantic import BaseModel, Field
from typing import Optional, Dict

class GenerateCharacterReferenceRequest(BaseModel):
    # Optional so prop reference generation (which ignores the variant) can
    # reuse this request model without sending a placeholder value.
    variant: Optional[str] = Field(default="character", description="'then', 'now', or 'character'")
    variant_name: Optional[str] = Field(default=None, description="Name of a characters[].variants[] entry to generate into (overrides the base sheet target)")
    prompt_override: Optional[str] = None
    template: Optional[str] = Field(default=None, description="System sheet prompt template name (templates/ folder) — rendered with {name}/{description}/{Style} filled")
    template_values: Optional[Dict[str, str]] = Field(default=None, description="User-filled template placeholder values (e.g. the chosen Style)")
    image_mode: Optional[str] = None
    image_workflow: Optional[str] = None
    seed: Optional[int] = None
    gemini_mode: Optional[str] = None
    gemini_model: Optional[str] = None
    gemini_thinking: Optional[str] = None
    background_style: Optional[str] = Field(default=None, description="Named-style text (styles.json) appended to the sheet prompt")
    flow_model: Optional[str] = Field(default=None, description="Exact Flow model picker value (mode 'flow' image generations)")


def _apply_character_ref_path(character: dict, variant: str, variant_name: Optional[str], relative_path: str) -> None:
    """Write a reference image path onto a character: the base/then/now field,
    or the matching variants[] entry when variant_name is set."""
    if variant_name:
        for v in character.get('variants') or []:
            if isinstance(v, dict) and v.get('name') == variant_name:
                v['reference_image_path'] = relative_path
                return
        raise ValueError(f"Variant '{variant_name}' not found on character '{character.get('name')}'")
    character[f"{variant}_reference_image_path"] = relative_path
from web_ui.backend.services.project_service import ProjectService
from web_ui.backend.services.generation_service import get_generation_service
from core.story_engine import build_story, normalize_scene_ids
from core.scene_ids import scene_file_tag
from core.project_manager import ProjectManager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/projects/{project_id}/story", tags=["stories"])

# Initialize services
project_service = ProjectService()
project_manager = ProjectManager()
generation_service = get_generation_service()


def _find_scene(scenes, scene_id):
    """Find a scene by its scene_id label (text compare; scene_id is an
    opaque '1'/'2'/... string for new projects, legacy numbers otherwise)."""
    for scene in scenes:
        if isinstance(scene, dict) and str(scene.get('scene_id')) == str(scene_id):
            return scene
    return None


@router.post("/scenes/{scene_id}/generate-narration")
async def generate_scene_narration(project_id: str, scene_id: str, request: GenerateSceneNarrationRequest):
    """Generate narration for a single scene"""
    try:
        # Start background task
        asyncio.create_task(generation_service.regenerate_scene_narration(
            project_id, scene_id,
            tts_method=request.tts_method,
            tts_workflow=request.tts_workflow,
            voice=request.voice,
            seed=request.seed
        ))
        return {"status": "queued", "message": f"Narration generation for scene {scene_id} started"}
    except Exception as e:
        logger.error(f"Error starting narration generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start narration generation: {str(e)}"
        )


@router.post("/scenes/{scene_id}/generate-music")
async def generate_scene_music(project_id: str, scene_id: str, request: GenerateSceneMusicRequest):
    """Queue music generation for a single scene (visible in the queue panel)"""
    try:
        result = generation_service.add_scene_music_to_queue(project_id, scene_id, request)
        return {"status": "queued", "item_count": len(result)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error queuing scene music generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to queue music generation: {str(e)}"
        )


@router.post("/scenes/{scene_id}/upload-music")
async def upload_scene_music(project_id: str, scene_id: str, file: UploadFile = File(...)):
    """Upload a music file for a scene (fallback when generation is unavailable)"""
    try:
        # Validate the scene exists (by scene_id label)
        story = project_manager.get_story(project_id)
        scenes = (story or {}).get('scenes', [])
        if _find_scene(scenes, scene_id) is None:
            raise HTTPException(status_code=404, detail=f"Scene {scene_id} not found")

        display_index = scene_file_tag(scene_id)
        content = await file.read()
        abs_path, rel_path = generation_service.save_uploaded_music(
            project_id, 'scene', display_index, file.filename, content)

        def set_scene_music(story_data):
            scene = _find_scene(story_data.get('scenes', []), scene_id)
            if scene is None:
                raise ValueError(f"Scene {scene_id} not found")
            scene['music_path'] = rel_path
            scene['music_generated'] = True
            music_paths = scene.get('music_paths')
            if not isinstance(music_paths, list):
                music_paths = []
                scene['music_paths'] = music_paths
            if rel_path not in music_paths:
                music_paths.append(rel_path)

        project_manager.update_story_safely(project_id, set_scene_music)
        logger.info(f"Uploaded music for scene {scene_id}: {rel_path}")
        return {"status": "success", "music_path": rel_path}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error uploading scene music: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload scene music: {str(e)}"
        )


@router.delete("/scenes/{scene_id}/music")
async def delete_scene_music(project_id: str, scene_id: str):
    """Delete the scene's music (active + all variations)"""
    try:
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])
        scene = _find_scene(scenes, scene_id)
        if scene is None:
            raise ValueError(f"Scene {scene_id} not found in story")

        # Collect every music file referenced by the scene
        rel_paths = list(scene.get('music_paths', []))
        if scene.get('music_path') and scene['music_path'] not in rel_paths:
            rel_paths.append(scene['music_path'])

        music_dir = os.path.realpath(os.path.join(project_dir, "music"))
        deleted = []
        for rel_path in rel_paths:
            # rel paths look like "music/scene_001_....mp3" or "output/projects/..."
            if rel_path.startswith("output/"):
                import config
                file_path = os.path.realpath(config.resolve_path(rel_path))
            else:
                file_path = os.path.realpath(os.path.join(project_dir, rel_path))
            if not file_path.startswith(music_dir + os.sep):
                logger.warning(f"Skipping music path outside project music dir: {rel_path}")
                continue
            if os.path.exists(file_path):
                os.remove(file_path)
                deleted.append(rel_path)

        # Clear the music refs on the FRESH story under the project lock
        def clear_scene_music(current_story):
            scene = _find_scene(current_story.get('scenes', []), scene_id)
            if scene is not None:
                scene.pop('music_path', None)
                scene.pop('music_paths', None)
                scene.pop('music_generated', None)

        project_manager.update_story_safely(project_id, clear_scene_music)

        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "music_deleted",
            "project_id": project_id,
            "scene_id": scene_id,
            "deleted": deleted
        })

        return {"status": "success", "deleted": deleted}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Project {project_id} not found")
    except Exception as e:
        logger.error(f"Error deleting scene music: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete scene music: {str(e)}"
        )


@router.post("/batch-generate-narration")
async def batch_generate_narration(project_id: str, request: BatchGenerateNarrationRequest):
    """Batch generate narration for multiple scenes"""
    try:
        # Start background task
        asyncio.create_task(generation_service.run_batch_narration_generation(
            project_id, request
        ))
        return {"status": "queued", "message": f"Batch narration generation for {len(request.scene_indices)} scenes started"}
    except Exception as e:
        logger.error(f"Error starting batch narration generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start batch narration generation: {str(e)}"
        )


@router.post("/scenes/{scene_id}/cancel-narration")
async def cancel_scene_narration(project_id: str, scene_id: str):
    """Cancel narration generation for a scene"""
    try:
        generation_service.cancel_scene_narration(project_id, scene_id)
        return {"status": "success", "message": f"Cancelled narration for scene {scene_id}"}
    except Exception as e:
        logger.error(f"Error cancelling narration: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to cancel narration: {str(e)}"
        )


@router.delete("/scenes/{scene_id}/narration")
async def delete_scene_narration(project_id: str, scene_id: str):
    """Delete the generated narration audio for a scene (active + all variations)"""
    try:
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])
        scene = _find_scene(scenes, scene_id)
        if scene is None:
            raise ValueError(f"Scene {scene_id} not found in story")

        # Collect every narration file referenced by the scene
        rel_paths = list(scene.get('narration_paths', []))
        if scene.get('narration_path') and scene['narration_path'] not in rel_paths:
            rel_paths.append(scene['narration_path'])

        narration_dir = os.path.realpath(os.path.join(project_dir, "narration"))
        deleted = []
        for rel_path in rel_paths:
            # rel paths look like "narration/scene_001_....wav"
            file_path = os.path.realpath(os.path.join(project_dir, rel_path))
            if not file_path.startswith(narration_dir + os.sep):
                logger.warning(f"Skipping narration path outside project narration dir: {rel_path}")
                continue
            if os.path.exists(file_path):
                os.remove(file_path)
                deleted.append(rel_path)

        # Clear the narration refs on the FRESH story under the project lock
        def clear_scene_narration(current_story):
            scene = _find_scene(current_story.get('scenes', []), scene_id)
            if scene is not None:
                scene.pop('narration_path', None)
                scene.pop('narration_paths', None)

        story_data = project_manager.update_story_safely(project_id, clear_scene_narration) or story_data

        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "narration_deleted",
            "project_id": project_id,
            "scene_id": scene_id,
            "deleted": deleted
        })

        return {"status": "success", "deleted": deleted}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Project {project_id} not found")
    except Exception as e:
        logger.error(f"Error deleting narration: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete narration: {str(e)}"
        )


@router.post("/scenes/{scene_id}/select-narration")
async def select_scene_narration(project_id: str, scene_id: str, request: SelectSceneNarrationRequest):
    """Select the active narration variation for a scene"""
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])
        scene = _find_scene(scenes, scene_id)
        if scene is None:
            raise ValueError(f"Scene {scene_id} not found in story")

        # Verify the path exists in narration_paths
        if 'narration_paths' not in scene or request.narration_path not in scene['narration_paths']:
            raise ValueError("Narration path not found in variations")

        # Update active path on the FRESH story under the project lock
        def select_scene_narration(current_story):
            target = _find_scene(current_story.get('scenes', []), scene_id)
            if target is not None:
                target['narration_path'] = request.narration_path

        story_data = project_manager.update_story_safely(project_id, select_scene_narration) or story_data
        
        # Broadcast the change
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "narration_selected",
            "project_id": project_id,
            "scene_id": scene_id,
            "narration_path": request.narration_path
        })
        
        return {"status": "success", "narration_path": request.narration_path}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error selecting narration: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("")
async def get_story(project_id: str):
    """Get story JSON"""
    try:
        project = project_service.get_project(project_id)
        if not project.story:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found for this project"
            )
        return project.story
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found"
        )
    except Exception as e:
        logger.error(f"Error getting story: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get story: {str(e)}"
        )


@router.put("")
async def update_story(project_id: str, request: UpdateStoryRequest):
    """Update story JSON"""
    try:
        # Load project metadata
        meta = project_manager.load_project(project_id)

        # Validate story structure
        story = request.story
        if not isinstance(story, dict):
            raise ValueError("Story must be a dictionary")

        if "scenes" not in story or not isinstance(story["scenes"], list):
            raise ValueError("Story must contain a 'scenes' array")

        # Validate scene durations if present
        for scene in story["scenes"]:
            if "scene_duration" in scene:
                duration = scene["scene_duration"]
                if not isinstance(duration, int) or duration < 5:
                    raise ValueError(f"Invalid scene_duration: {duration}. Must be at least 5 seconds")

        # Pin scene_ids to array positions (0-based) so shots, background
        # sheets and the r2v reference sync stay keyed to the right scenes
        normalize_scene_ids(story)

        # Save story
        story_json = json.dumps(story, ensure_ascii=False, indent=2)
        project_manager.save_story(project_id, story_json)

        # Character sheet variants: a save can change a variant's scene list
        # (or add/remove one), which changes which sheet each shot should
        # reference — re-run the attachment sync so shot refs follow the new
        # assignment immediately (idempotent; no-op for non-r2v projects).
        if any((c.get('variants') or []) for c in (story.get('characters') or [])):
            try:
                project_manager.sync_shot_video_refs(project_id)
            except Exception as sync_err:
                logger.warning(f"Could not sync shot refs after story save: {sync_err}")

        # Return updated project
        return project_service.get_project(project_id)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found"
        )
    except Exception as e:
        logger.error(f"Error updating story: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update story: {str(e)}"
        )


def _record_story_error(project_id: str, message: str) -> None:
    """Persist (or clear with an empty message) the story step error in project
    meta so clients can tell a failed story generation from a pending one."""
    def _set_error(current_meta):
        errors = current_meta.setdefault('errors', {})
        if message:
            errors['story'] = message
        else:
            errors.pop('story', None)
    try:
        project_manager.update_meta_safely(project_id, _set_error)
    except Exception:
        logger.warning("Could not record story error for %s", project_id)


@router.post("/generate")
async def generate_story(project_id: str, request: RegenerateStoryRequest):
    """Generate story with new director"""
    try:
        # Load project
        meta = project_manager.load_project(project_id)
        idea = meta["idea"]

        # Generate new story
        import config
        # Use total_duration from meta if exists, otherwise fallback to config
        target_length = meta.get("total_duration")
        if target_length is None:
            target_length = config.TARGET_VIDEO_LENGTH if hasattr(config, 'TARGET_VIDEO_LENGTH') else None

        # Get aspect_ratio from meta, default to 16:9
        aspect_ratio = meta.get("aspect_ratio", "16:9")

        from web_ui.backend.models.story import ProjectType

        # Import ASMR story builder
        from core.story_engine import build_story_asmr_glass_cutting

        is_then_vs_now = meta.get('project_type') == ProjectType.THEN_VS_NOW or request.director == "then_vs_now" or request.director.startswith("then_vs_now/")
        is_asmr = meta.get('project_type') == ProjectType.ASMR_GLASS_CUTTING or request.director == "asmr_glass_cutting" or request.director.startswith("asmr/")

        if is_asmr:
            logger.info(f"Generating ASMR glass cutting story with director: {request.director}")
            story_json = build_story_asmr_glass_cutting(
                idea=idea,
                director_name=request.director,
                shot_duration=meta.get("shot_duration", 5),
                aspect_ratio=aspect_ratio
            )
            story = json.loads(story_json)
            shots = story.pop('shots', [])

            # Save story.json
            project_manager.save_story(project_id, json.dumps(story, indent=2, ensure_ascii=False))

            # Update shots.json
            project_manager.save_shots(project_id, shots)

            # Update project metadata (fresh meta read under the project lock)
            def mark_asmr_story_meta(current_meta):
                current_meta['steps']['story'] = True
                current_meta['stats']['total_shots'] = len(shots)
            meta = project_manager.update_meta_safely(project_id, mark_asmr_story_meta) or meta
            _record_story_error(project_id, "")

            return {
                "story": story,
                "shots": shots,
                "meta": meta
            }

        elif is_then_vs_now:
            from core.story_engine import build_story_then_vs_now

            logger.info(f"Regenerating ThenVsNow story with director: {request.director}")
            story_json = build_story_then_vs_now(
                movie_name=idea,
                director_name=request.director,
                target_length=target_length,
                aspect_ratio=aspect_ratio
            )
            story = json.loads(story_json)
            shots = story.pop('shots', [])
            
            # Save story.json
            project_manager.save_story(project_id, json.dumps(story, indent=2, ensure_ascii=False))

            # Save shots.json atomically under the project lock
            project_manager.save_shots(project_id, shots)
                
            # Update metadata (fresh meta read under the project lock)
            def mark_thenvsnow_meta(current_meta):
                current_meta['steps']['story'] = True
                current_meta['steps']['scene_graph'] = True
                current_meta['steps']['shots'] = True
                current_meta['stats']['total_shots'] = len(shots)
            project_manager.update_meta_safely(project_id, mark_thenvsnow_meta)
            _record_story_error(project_id, "")

            logger.info(f"ThenVsNow story regenerated with {len(shots)} shots")
            return project_service.get_project(project_id)
        else:
            story_json = build_story(idea, request.director, target_length, aspect_ratio)
            # The dedicated ThenVsNow/ASMR builders stamp project_type into the
            # story themselves; the generic (documentary/movie) path doesn't —
            # stamp it from project metadata so clients can group by type.
            try:
                story_data = json.loads(story_json)
                story_data['project_type'] = story_data.get('project_type') or meta.get('project_type', ProjectType.DOCUMENTARY)
                story_json = json.dumps(story_data, indent=2, ensure_ascii=False)
            except Exception:
                pass
            # Save story
            project_manager.save_story(project_id, story_json)
            _record_story_error(project_id, "")

        # Return updated project
        return project_service.get_project(project_id)

    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found"
        )
    except Exception as e:
        logger.error(f"Error regenerating story: {e}")
        _record_story_error(project_id, str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to regenerate story: {str(e)}"
        )


@router.post("/characters/{character_index}/upload-reference")
async def upload_character_reference(
    project_id: str,
    character_index: int,
    variant: str,
    file: UploadFile = File(...),
    variant_name: Optional[str] = None
):
    """
    Upload reference image for a character (THEN or NOW variant, base sheet,
    or a named character variants[] entry via variant_name)

    Args:
        project_id: Project identifier
        character_index: 0-based index of the character in story.characters
        variant: "then", "now", or "character" - which variant to upload
        file: Image file to upload
        variant_name: optional characters[].variants[] name — uploads into that
            variant's reference_image_path instead of the base field
    """
    try:
        # Validate variant
        if variant not in ["then", "now", "character"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid variant '{variant}'. Must be 'then', 'now', or 'character'"
            )
        variant_name = (variant_name or '').strip() or None

        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        characters = story_data.get('characters', [])

        if character_index < 0 or character_index >= len(characters):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Character index {character_index} out of range (0-{len(characters)-1})"
            )

        character = characters[character_index]

        # Validate the variant target exists before saving anything
        if variant_name:
            found = any(isinstance(v, dict) and v.get('name') == variant_name
                        for v in character.get('variants') or [])
            if not found:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Variant '{variant_name}' not found on character '{character.get('name')}'"
                )

        # Validate file type
        if not file.content_type or not file.content_type.startswith('image/'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File must be an image"
            )

        # Save into images/ alongside generated character sheets: uploads and
        # generation share one versioned filename family
        # (shot_{idx}_{variant}_{version}), like the background upload pair
        # shares backgrounds/.
        images_dir = os.path.join(project_dir, "images")
        os.makedirs(images_dir, exist_ok=True)

        file_variant = variant_name or variant
        file_extension = os.path.splitext(file.filename)[1] if file.filename else '.png'
        next_version = generation_service._get_next_image_version(
            images_dir, character_index, file_variant)
        unique_filename = f"shot_{character_index:03d}_{file_variant}_{next_version:03d}{file_extension}"
        file_path = os.path.join(images_dir, unique_filename)

        # Save uploaded file
        with open(file_path, 'wb') as f:
            shutil.copyfileobj(file.file, f)

        # Update character model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/images/{unique_filename}"

        def set_character_ref(current_story):
            current_characters = current_story.get('characters', [])
            if 0 <= character_index < len(current_characters):
                _apply_character_ref_path(
                    current_characters[character_index], variant, variant_name, relative_path)

        story_data = project_manager.update_story_safely(project_id, set_character_ref) or story_data

        # Character references flow to shots as asset references — attach the
        # uploaded image to the character's shots so generation picks it up from
        # reference_asset_ids instead of name matching.
        # In r2v projects sync_shot_video_refs supersedes sync_character_asset_refs.
        # Sheet variants re-sync too (their ref replaces the base sheet on the
        # shots their scene list or override selects).
        if variant == "character" or variant_name:
            try:
                if (project_manager.load_project(project_id) or {}).get('video_generation_type') == 'r2v':
                    project_manager.sync_shot_video_refs(project_id)
                else:
                    project_manager.sync_character_asset_refs(project_id)
            except Exception as sync_err:
                logger.warning(f"Could not sync character asset refs after upload: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Uploaded {variant.upper()} reference for character {character_index}: {unique_filename}")

        return {
            "status": "success",
            "character_index": character_index,
            "variant": variant,
            "image_path": relative_path,
            "message": f"{variant.upper()} reference image uploaded successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading character reference: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload reference image: {str(e)}"
        )


@router.delete("/characters/{character_index}/variants/{variant_name}")
async def delete_character_variant(project_id: str, character_index: int, variant_name: str):
    """Remove a character variants[] entry (the sheet file stays on disk)."""
    try:
        removed = {}

        def remove_variant(current_story):
            current_characters = current_story.get('characters', [])
            if not (0 <= character_index < len(current_characters)):
                raise ValueError(f"Character index {character_index} out of range")
            variants = current_characters[character_index].get('variants') or []
            kept, removed_entry = [], None
            for v in variants:
                if isinstance(v, dict) and v.get('name') == variant_name and removed_entry is None:
                    removed_entry = v
                else:
                    kept.append(v)
            if removed_entry is None:
                raise ValueError(f"Variant '{variant_name}' not found")
            current_characters[character_index]['variants'] = kept
            removed['name'] = variant_name
            removed['reference_image_path'] = removed_entry.get('reference_image_path')

        try:
            project_manager.update_story_safely(project_id, remove_variant)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

        from web_ui.backend.websocket.manager import manager
        story_data = project_manager.get_story(project_id)
        manager.broadcast_sync(project_id, {"type": "story_updated", "project_id": project_id, "story": story_data})
        logger.info(f"Removed variant '{variant_name}' from character {character_index} in {project_id}")
        return {"status": "success", "removed": removed}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error removing character variant: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove character variant: {str(e)}"
        )


class UseCharacterAssetRequest(BaseModel):
    ref: str = Field(..., description='Asset ref: "i/9f3ab21c" (library) or "p/{project_id}/{media_dir}/{filename}" (project media)')
    variant: Optional[str] = Field(default="character", description="'then', 'now', or 'character'")
    variant_name: Optional[str] = Field(default=None, description="characters[].variants[] name — attaches into that variant instead of the base field")


@router.post("/characters/{character_index}/use-asset")
async def use_asset_as_character_reference(
    project_id: str,
    character_index: int,
    request: UseCharacterAssetRequest
):
    """
    Use an Asset Library image as a character reference (any variant, or a
    named character variants[] entry via variant_name).

    Mirrors the character reference upload: the library file is copied into
    the project's images/ dir under the same versioned
    shot_{idx}_{variant}_{version} naming family, then attached like an
    upload (sync + broadcast).
    """
    try:
        variant = request.variant or "character"
        variant_name = (request.variant_name or '').strip() or None
        if variant not in ["then", "now", "character"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid variant '{variant}'. Must be 'then', 'now', or 'character'"
            )

        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        characters = story_data.get('characters', [])

        if character_index < 0 or character_index >= len(characters):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Character index {character_index} out of range (0-{len(characters)-1})"
            )

        # Validate the variant target exists before resolving/saving anything
        if variant_name:
            found = any(isinstance(v, dict) and v.get('name') == variant_name
                        for v in characters[character_index].get('variants') or [])
            if not found:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Variant '{variant_name}' not found on character '{characters[character_index].get('name')}'"
                )

        # Resolve the asset ref to a file on disk (library and project-media
        # refs both supported)
        from web_ui.backend.services.asset_service import get_asset_service

        entry = get_asset_service().resolve_ref(request.ref, probe=False)
        if not entry.get('exists', False):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset not found: {request.ref}"
            )
        if entry.get('type') != 'image':
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Asset must be an image (got '{entry.get('type')}')"
            )
        source_path = entry.get('path')
        if not source_path or not os.path.isfile(source_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset file missing on disk: {request.ref}"
            )

        # Save into images/ alongside uploads and generated sheets: one
        # versioned filename family (shot_{idx}_{variant}_{version}).
        images_dir = os.path.join(project_dir, "images")
        os.makedirs(images_dir, exist_ok=True)

        file_variant = variant_name or variant
        file_extension = os.path.splitext(source_path)[1] or '.png'
        next_version = generation_service._get_next_image_version(
            images_dir, character_index, file_variant)
        unique_filename = f"shot_{character_index:03d}_{file_variant}_{next_version:03d}{file_extension}"
        shutil.copyfile(source_path, os.path.join(images_dir, unique_filename))

        # Update character model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/images/{unique_filename}"

        def set_character_ref(current_story):
            current_characters = current_story.get('characters', [])
            if 0 <= character_index < len(current_characters):
                _apply_character_ref_path(
                    current_characters[character_index], variant, variant_name, relative_path)

        story_data = project_manager.update_story_safely(project_id, set_character_ref) or story_data

        # Same attachment flow as uploads: character refs flow to shots as
        # asset references (r2v -> sync_shot_video_refs, i2v/t2v -> sync_character_asset_refs).
        # Sheet variants re-sync too (their ref replaces the base sheet on the
        # shots their scene list or override selects).
        if variant == "character" or variant_name:
            try:
                if (project_manager.load_project(project_id) or {}).get('video_generation_type') == 'r2v':
                    project_manager.sync_shot_video_refs(project_id)
                else:
                    project_manager.sync_character_asset_refs(project_id)
            except Exception as sync_err:
                logger.warning(f"Could not sync character asset refs after asset pick: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Used asset {request.ref} as {variant} reference for character {character_index}: {unique_filename}")

        return {
            "status": "success",
            "character_index": character_index,
            "variant": variant,
            "image_path": relative_path,
            "source_ref": request.ref,
            "message": f"{variant.upper()} reference attached from Asset Library"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error attaching asset as character reference: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to attach asset as reference image: {str(e)}"
        )


class UseSceneAssetRequest(BaseModel):
    ref: str = Field(..., description='Asset ref: "i/9f3ab21c" (library) or "p/{project_id}/{media_dir}/{filename}" (project media)')


@router.post("/scenes/{scene_id}/use-asset-background")
async def use_asset_as_scene_background(
    project_id: str,
    scene_id: str,
    request: UseSceneAssetRequest
):
    """
    Use an Asset Library image as a scene background.

    Mirrors the scene background upload: the library file is copied into the
    project's backgrounds/ dir under the same scene_{id}_background name,
    marked as uploaded (not AI-generated), and the r2v reference sync
    re-attaches it to the scene's shots.
    """
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])

        # Find scene by scene_id
        scene = None
        for s in scenes:
            if s.get('scene_id') == scene_id:
                scene = s
                break

        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scene with scene_id {scene_id} not found"
            )

        # Resolve the asset ref to a file on disk
        from web_ui.backend.services.asset_service import get_asset_service

        entry = get_asset_service().resolve_ref(request.ref, probe=False)
        if not entry.get('exists', False):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset not found: {request.ref}"
            )
        if entry.get('type') != 'image':
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Asset must be an image (got '{entry.get('type')}')"
            )
        source_path = entry.get('path')
        if not source_path or not os.path.isfile(source_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset file missing on disk: {request.ref}"
            )

        # Copy into backgrounds/ under the upload naming (shared with upload)
        backgrounds_dir = os.path.join(project_dir, "backgrounds")
        os.makedirs(backgrounds_dir, exist_ok=True)

        file_extension = os.path.splitext(source_path)[1] or '.png'
        unique_filename = f"scene_{scene_id}_background{file_extension}"
        shutil.copyfile(source_path, os.path.join(backgrounds_dir, unique_filename))

        # Update scene model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/backgrounds/{unique_filename}"

        def set_scene_background(current_story):
            for current_scene in current_story.get('scenes', []):
                if current_scene.get('scene_id') == scene_id:
                    current_scene['background_image_path'] = relative_path
                    current_scene['background_generated'] = True
                    current_scene['background_is_generated'] = False  # Picked, not AI-generated
                    return

        story_data = project_manager.update_story_safely(project_id, set_scene_background) or story_data

        # Refresh shot reference attachments with the new background:
        # r2v -> sync_shot_video_refs (no-op elsewhere),
        # i2v/t2v -> sync_character_asset_refs (characters -> background -> props)
        try:
            if project_manager.load_project(project_id).get('video_generation_type') == 'r2v':
                project_manager.sync_shot_video_refs(project_id)
            else:
                project_manager.sync_character_asset_refs(project_id)
        except Exception as sync_err:
            logger.warning(f"Could not sync shot refs after background asset pick: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Used asset {request.ref} as background for scene {scene_id}: {unique_filename}")

        return {
            "status": "success",
            "scene_id": scene_id,
            "image_path": relative_path,
            "source_ref": request.ref,
            "source": "asset_library",
            "message": "Background attached from Asset Library"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error attaching asset as scene background: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to attach asset as background: {str(e)}"
        )


@router.post("/characters/{character_index}/generate-reference")
async def generate_character_reference(
    project_id: str,
    character_index: int,
    request: GenerateCharacterReferenceRequest
):
    """Generate reference image for a character using AI"""
    try:
        if request.variant not in ["then", "now", "character"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid variant '{request.variant}'. Must be 'then', 'now', or 'character'"
            )

        # Validate the sheet-variant target exists before queueing
        variant_name = (request.variant_name or '').strip() or None
        if variant_name:
            story = project_manager.get_story(project_id) or {}
            characters = story.get('characters') or []
            if not (0 <= character_index < len(characters)):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Character index {character_index} out of range"
                )
            found = any(isinstance(v, dict) and v.get('name') == variant_name
                        for v in characters[character_index].get('variants') or [])
            if not found:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Variant '{variant_name}' not found on character '{characters[character_index].get('name')}'"
                )

        generation_service.queue_character_image(
            project_id=project_id,
            character_index=character_index,
            request=request
        )

        return {
            "status": "queued",
            "character_index": character_index,
            "variant": request.variant,
            "variant_name": variant_name,
            "message": f"{request.variant.upper()} reference image generation added to queue"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error queueing character reference generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to queue reference image generation: {str(e)}"
        )


@router.post("/props/{prop_index}/generate-reference")
async def generate_prop_reference(
    project_id: str,
    prop_index: int,
    request: GenerateCharacterReferenceRequest
):
    """Generate reference sheet for a story prop (r2v projects).

    Mirrors the character reference endpoint; prop_index indexes story.props.
    """
    try:
        story = project_manager.get_story(project_id)
        props = (story or {}).get('props') or []
        if not (0 <= prop_index < len(props)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Prop index {prop_index} not found (story has {len(props)} prop(s))"
            )

        from web_ui.backend.models.queue import QueueItem, QueueItemStatus, GenerationType
        from web_ui.backend.services.queue_service import get_queue_service
        from web_ui.backend.services.generation_service import get_generation_service

        generation_service = get_generation_service()
        generation_service._ensure_queue_processor_started()
        item = QueueItem(
            item_id="",
            project_id=project_id,
            character_index=prop_index,
            generation_type=GenerationType.PROP_IMAGE,
            prompt_override=getattr(request, 'prompt_override', None),
            template_name=getattr(request, 'template', None),
            template_values=getattr(request, 'template_values', None),
            image_mode=getattr(request, 'image_mode', None),
            image_workflow=getattr(request, 'image_workflow', None),
            seed=getattr(request, 'seed', None),
            gemini_mode=getattr(request, 'gemini_mode', None),
            background_style=getattr(request, 'background_style', None),
            status=QueueItemStatus.QUEUED,
            progress=0,
            priority=40,
        )
        added = get_queue_service().add_items([item])
        generation_service._wake_up_processor()

        return {
            "status": "queued",
            "prop_index": prop_index,
            "message": "Prop reference sheet generation added to queue"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error queueing prop reference generation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to queue prop reference generation: {str(e)}"
        )


@router.post("/props/{prop_index}/upload-reference")
async def upload_prop_reference(
    project_id: str,
    prop_index: int,
    file: UploadFile = File(...)
):
    """
    Upload a reference image for a story prop (r2v projects).

    Mirrors the character reference upload; prop_index indexes story.props.
    Uploads share the generated-sheet naming family (prop_{idx}_{version}) in
    the project's references/ dir so versions interleave.
    """
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        props = story_data.get('props', [])

        if prop_index < 0 or prop_index >= len(props):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Prop index {prop_index} out of range (0-{len(props)-1})"
            )

        # Validate file type
        if not file.content_type or not file.content_type.startswith('image/'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File must be an image"
            )

        # Save into references/ alongside generated prop sheets: uploads and
        # generation share one versioned filename family (prop_{idx}_{version}).
        references_dir = os.path.join(project_dir, "references")
        os.makedirs(references_dir, exist_ok=True)

        from core.sheet_generator import _next_version

        file_extension = os.path.splitext(file.filename)[1] if file.filename else '.png'
        next_version = _next_version(references_dir, f"prop_{prop_index:02d}")
        unique_filename = f"prop_{prop_index:02d}_{next_version:03d}{file_extension}"
        file_path = os.path.join(references_dir, unique_filename)

        # Save uploaded file
        with open(file_path, 'wb') as f:
            shutil.copyfileobj(file.file, f)

        # Update prop model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/references/{unique_filename}"

        def set_prop_ref(current_story):
            current_props = current_story.get('props', [])
            if 0 <= prop_index < len(current_props):
                current_props[prop_index]['reference_image_path'] = relative_path

        story_data = project_manager.update_story_safely(project_id, set_prop_ref) or story_data

        # Prop sheets flow to shots as asset references — refresh the r2v
        # reference sync so the uploaded sheet attaches to the prop's shots
        # (no-op for non-r2v projects).
        try:
            project_manager.sync_shot_video_refs(project_id)
        except Exception as sync_err:
            logger.warning(f"Could not sync prop asset refs after upload: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Uploaded reference for prop {prop_index}: {unique_filename}")

        return {
            "status": "success",
            "prop_index": prop_index,
            "image_path": relative_path,
            "message": "Prop reference image uploaded successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading prop reference: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload reference image: {str(e)}"
        )


class UseAssetReferenceRequest(BaseModel):
    ref: str = Field(..., description='Asset ref: "i/9f3ab21c" (library) or "p/{project_id}/{media_dir}/{filename}" (project media)')


@router.post("/props/{prop_index}/use-asset")
async def use_asset_as_prop_reference(
    project_id: str,
    prop_index: int,
    request: UseAssetReferenceRequest
):
    """
    Use an Asset Library image as a prop reference (r2v projects).

    Copies the library file into the project's references/ dir under the same
    versioned prop_{idx}_{version} naming family as uploads and generated
    sheets, then attaches it like the upload endpoint (sync + broadcast).
    """
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        props = story_data.get('props', [])

        if prop_index < 0 or prop_index >= len(props):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Prop index {prop_index} out of range (0-{len(props)-1})"
            )

        # Resolve the asset ref to a file on disk (library and project-media
        # refs both supported)
        from web_ui.backend.services.asset_service import get_asset_service

        entry = get_asset_service().resolve_ref(request.ref, probe=False)
        if not entry.get('exists', False):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset not found: {request.ref}"
            )
        if entry.get('type') != 'image':
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Asset must be an image (got '{entry.get('type')}')"
            )
        source_path = entry.get('path')
        if not source_path or not os.path.isfile(source_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset file missing on disk: {request.ref}"
            )

        # Copy into references/ sharing the upload/generation naming family
        references_dir = os.path.join(project_dir, "references")
        os.makedirs(references_dir, exist_ok=True)

        from core.sheet_generator import _next_version

        file_extension = os.path.splitext(source_path)[1] or '.png'
        next_version = _next_version(references_dir, f"prop_{prop_index:02d}")
        unique_filename = f"prop_{prop_index:02d}_{next_version:03d}{file_extension}"
        shutil.copyfile(source_path, os.path.join(references_dir, unique_filename))

        # Update prop model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/references/{unique_filename}"

        def set_prop_ref(current_story):
            current_props = current_story.get('props', [])
            if 0 <= prop_index < len(current_props):
                current_props[prop_index]['reference_image_path'] = relative_path

        story_data = project_manager.update_story_safely(project_id, set_prop_ref) or story_data

        # Refresh the r2v reference sync so the new sheet attaches to the
        # prop's shots (no-op for non-r2v projects).
        try:
            project_manager.sync_shot_video_refs(project_id)
        except Exception as sync_err:
            logger.warning(f"Could not sync prop asset refs after asset pick: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Used asset {request.ref} as reference for prop {prop_index}: {unique_filename}")

        return {
            "status": "success",
            "prop_index": prop_index,
            "image_path": relative_path,
            "source_ref": request.ref,
            "message": "Asset library image attached as prop reference"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error attaching asset to prop reference: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to attach asset as prop reference: {str(e)}"
        )


@router.post("/scenes/{scene_id}/upload-background")
async def upload_scene_background(
    project_id: str,
    scene_id: str,
    file: UploadFile = File(...)
):
    """
    Upload background image for a scene

    Args:
        project_id: Project identifier
        scene_id: Scene ID in the story
        file: Background image file to upload
    """
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])

        # Find scene by scene_id
        scene = None
        scene_index = -1
        for i, s in enumerate(scenes):
            if s.get('scene_id') == scene_id:
                scene = s
                scene_index = i
                break

        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scene with scene_id {scene_id} not found"
            )

        # Validate file type
        if not file.content_type or not file.content_type.startswith('image/'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File must be an image"
            )

        # Create backgrounds directory
        backgrounds_dir = os.path.join(project_dir, "backgrounds")
        os.makedirs(backgrounds_dir, exist_ok=True)

        # Generate unique filename
        file_extension = os.path.splitext(file.filename)[1] if file.filename else '.png'
        unique_filename = f"scene_{scene_id}_background{file_extension}"
        file_path = os.path.join(backgrounds_dir, unique_filename)

        # Save uploaded file
        with open(file_path, 'wb') as f:
            shutil.copyfileobj(file.file, f)

        # Update scene model on the FRESH story under the project lock
        relative_path = f"output/projects/{project_id}/backgrounds/{unique_filename}"

        def set_scene_background(current_story):
            for current_scene in current_story.get('scenes', []):
                if current_scene.get('scene_id') == scene_id:
                    current_scene['background_image_path'] = relative_path
                    current_scene['background_generated'] = True
                    current_scene['background_is_generated'] = False  # Uploaded, not generated
                    return

        story_data = project_manager.update_story_safely(project_id, set_scene_background) or story_data

        # Refresh shot reference attachments with the new background:
        # r2v -> sync_shot_video_refs (character sheet + background + props),
        # i2v/t2v -> sync_character_asset_refs (characters -> background -> props)
        try:
            if project_manager.load_project(project_id).get('video_generation_type') == 'r2v':
                project_manager.sync_shot_video_refs(project_id)
            else:
                project_manager.sync_character_asset_refs(project_id)
        except Exception as sync_err:
            logger.warning(f"Could not sync shot refs after background upload: {sync_err}")

        # Broadcast update
        from web_ui.backend.websocket.manager import manager
        manager.broadcast_sync(project_id, {
            "type": "story_updated",
            "project_id": project_id,
            "story": story_data
        })

        logger.info(f"Uploaded background for scene {scene_id}: {unique_filename}")

        return {
            "status": "success",
            "scene_id": scene_id,
            "image_path": relative_path,
            "source": "uploaded",
            "message": "Background image uploaded successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading scene background: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload background: {str(e)}"
        )


@router.post("/scenes/{scene_id}/generate-background")
async def generate_scene_background(project_id: str, scene_id: str, request: BackgroundGenerationRequest):
    """
    Generate background image for a scene using AI

    Args:
        project_id: Project identifier
        scene_id: Scene ID in the story
    """
    try:
        # Load story
        project_dir = project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")

        if not os.path.exists(story_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Story not found for project {project_id}"
            )

        with open(story_path, 'r', encoding='utf-8') as f:
            story_data = json.load(f)

        scenes = story_data.get('scenes', [])

        # Find scene by scene_id
        scene = None
        scene_index = -1
        for i, s in enumerate(scenes):
            if s.get('scene_id') == scene_id:
                scene = s
                scene_index = i
                break

        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scene with scene_id {scene_id} not found"
            )

        # Check if scene has set_prompt. Reference-sheet (r2v) projects don't
        # need one: the queue handler builds the background-sheet prompt from
        # the scene location (background_sheet_prompt).
        set_prompt = scene.get('set_prompt')
        if not set_prompt:
            vgt = generation_service._get_project_video_generation_type(project_id) or 'i2v'
            if not (vgt == 'r2v' and scene.get('location')):
                detail = (f"Scene {scene_id} does not have a set_prompt for background generation")
                if vgt == 'r2v':
                    detail += " (add a scene location to generate a reference-sheet background)"
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=detail
                )

        # Add to background generation queue
        generation_service.add_background_to_queue(
            project_id=project_id,
            scene_id=scene_id,
            request=request
        )

        return {
            "status": "queued",
            "scene_id": scene_id,
            "message": f"Background generation for scene {scene_id} added to queue"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating scene background: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start background generation: {str(e)}"
        )
