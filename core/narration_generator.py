"""
Narration Generator - Generate voice-over narration using LLM and TTS.

Supports:
- LLM-based narration script generation
- ComfyUI TTS workflow integration
- Local TTS fallback (edge-tts)
- ElevenLabs API integration
"""
import os
import json
from core.director_loader import load_director_prompt
from core.comfy_client import submit, wait_for_prompt_completion, get_output_file_path
from core.logger_config import get_logger
import config


# Get logger for TTS operations
logger = get_logger(__name__)


def generate_narration_script(story_json, shots, total_duration=None, director_name="default"):
    """
    Generate a narration script from story and shots.

    NOTE: This function is deprecated. Narration should now be included in shots
    during story generation. Use generate_narration_from_shots() instead.

    Args:
        story_json: The story JSON
        shots: List of shot dictionaries
        total_duration: Total video duration in seconds (optional)
        director_name: Name of the narration director to use

    Returns:
        Dictionary with narration script and timing
    """
    print("[WARN] generate_narration_script() is deprecated. Narration should come from shots.")
    return generate_narration_from_shots(shots)


def generate_narration_from_story(story_json):
    """
    Extract narration script from story scenes (generated during story creation).

    Args:
        story_json: Story data as JSON string or dict

    Returns:
        Narration script as formatted text
    """
    if not story_json:
        return ""

    story_data = json.loads(story_json) if isinstance(story_json, str) else story_json
    
    # Build narration script from scenes
    script_parts = []

    # Add header
    title = story_data.get('title', 'Video')
    style = story_data.get('style', 'cinematic')
    script_parts.append(f"# {title}\n")
    script_parts.append(f"# Style: {style}\n")

    # Add narration from each scene
    scenes = story_data.get('scenes', [])
    for i, scene in enumerate(scenes, 1):
        narration = scene.get('narration', '')

        if narration:
            # Add scene number
            script_parts.append(f"\n## Scene {i}")
            script_parts.append(f"{narration}")

    return "\n".join(script_parts)


def _strip_bracket_tags(script):
    """Remove square-bracket tags from narration text before TTS.

    Narration text carries production tags the voice must never read aloud —
    scene markers ("[Shot 2]"), sound cues ("[SFX: door creak]"), timing
    ("[0:00-0:08]"), direction notes — in any bracket style and casing.
    Nested brackets are handled by stripping innermost-first until none remain.
    """
    import re
    cleaned = script or ""
    prev = None
    while prev != cleaned:
        prev = cleaned
        cleaned = re.sub(r"\[[^\[\]]*\]", " ", cleaned)
    return re.sub(r" +", " ", cleaned).strip()


def generate_narration_audio(script, output_path, tts_method="local", tts_workflow="default", voice="default", seed=None):
    """
    Generate narration audio from script using TTS.

    Args:
        script: Narration script text
        output_path: Where to save the audio file
        tts_method: TTS method to use ("local", "comfyui", "elevenlabs")
        tts_workflow: Key in config.TTS_WORKFLOWS (if tts_method="comfyui")
        voice: Voice selection (model-dependent)
        seed: ComfyUI TTS seed (comfyui method only; None = workflow's baked-in seed)

    Returns:
        Path to generated audio file, or None if failed
    """
    # Production tags in square brackets are directions, not words — strip
    # them before every TTS backend reads the text
    script = _strip_bracket_tags(script)
    logger.info(f"Generating narration audio: {output_path}")
    logger.debug(f"  TTS method: {tts_method}")
    logger.debug(f"  Voice: {voice}")
    logger.debug(f"  Script length: {len(script)} characters")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    if tts_method == "comfyui":
        return _generate_with_comfyui(script, output_path, tts_workflow, voice, seed=seed)
    elif tts_method == "elevenlabs":
        return _generate_with_elevenlabs(script, output_path, voice)
    else:
        return _generate_with_local_tts(script, output_path, voice)


def _generate_with_elevenlabs(script, output_path, voice="default"):
    """
    Generate audio using ElevenLabs API.

    Args:
        script: Text to synthesize
        output_path: Output audio file path
        voice: Voice ID or name (e.g., "Rachel", "Domi", "21m00Tcm4TlvDq8ikWAM")

    Returns:
        Path to generated audio or None
    """
    try:
        import requests

        api_key = config.ELEVENLABS_API_KEY
        if not api_key:
            print("[ERROR] ELEVENLABS_API_KEY not set in config.py or environment variables")
            print("[HINT] Get your API key from: https://elevenlabs.io/app/settings/api-keys")
            print("[HINT] Set it with: os.environ['ELEVENLABS_API_KEY'] = 'your_key_here'")
            return None

        # Use default voice if not specified
        if voice == "default":
            voice = "Rachel"  # Popular default voice

        print(f"[INFO] Using ElevenLabs TTS with voice: {voice}")
        print(f"[INFO] Model: {config.ELEVENLABS_MODEL}")

        # First, try to get the voice ID if a name is provided
        voice_id = voice

        # If voice doesn't look like an ID (not 24 chars), try to find it
        if len(voice) != 24 or not voice.isalnum():
            voice_id = _get_elevenlabs_voice_id(voice)
            if not voice_id:
                print(f"[ERROR] Could not find voice '{voice}' in your ElevenLabs account")
                print(f"[HINT] Available voices: Use --list-voices to see all voices")
                return None
            print(f"[INFO] Found voice ID: {voice_id}")

        # Clean the script - remove timing markers
        cleaned_script = _clean_script_for_tts(script)

        # API endpoint for text-to-speech
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

        headers = {
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
            "xi-api-key": api_key
        }

        data = {
            "text": cleaned_script,
            "model_id": config.ELEVENLABS_MODEL,
            "voice_settings": {
                "stability": config.ELEVENLABS_STABILITY,
                "similarity_boost": config.ELEVENLABS_SIMILARITY
            }
        }

        print(f"[TTS] Sending to ElevenLabs API...")
        print(f"[TTS] Script length: {len(cleaned_script)} characters")

        response = requests.post(url, json=data, headers=headers, timeout=120)

        if response.status_code == 200:
            with open(output_path, 'wb') as f:
                f.write(response.content)
            print(f"[PASS] Narration audio saved: {output_path}")
            print(f"[INFO] File size: {os.path.getsize(output_path):,} bytes")
            return output_path
        elif response.status_code == 401:
            print("[ERROR] ElevenLabs API authentication failed")
            print("[HINT] Check your ELEVENLABS_API_KEY")
            return None
        elif response.status_code == 429:
            print("[ERROR] ElevenLabs API quota exceeded")
            print("[HINT] Check your quota at: https://elevenlabs.io/app/settings")
            return None
        else:
            print(f"[ERROR] ElevenLabs API error: {response.status_code}")
            print(f"[ERROR] Response: {response.text}")
            return None

    except ImportError:
        print("[ERROR] requests library not installed. Install with: pip install requests")
        return None
    except Exception as e:
        print(f"[ERROR] ElevenLabs TTS generation failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def _get_elevenlabs_voice_id(voice_name):
    """
    Get the voice ID for a given voice name from ElevenLabs.

    Args:
        voice_name: Name of the voice (e.g., "Rachel", "Domi")

    Returns:
        Voice ID string or None if not found
    """
    try:
        import requests

        api_key = config.ELEVENLABS_API_KEY
        url = "https://api.elevenlabs.io/v1/voices"
        headers = {"xi-api-key": api_key}

        response = requests.get(url, headers=headers, timeout=30)

        if response.status_code == 200:
            voices_data = response.json()
            voices = voices_data.get('voices', [])

            # Search for matching voice name (case-insensitive)
            voice_name_lower = voice_name.lower()
            for voice in voices:
                if voice.get('name', '').lower() == voice_name_lower:
                    return voice.get('voice_id')

            # Not found, print available voices
            print(f"[WARN] Voice '{voice_name}' not found. Available voices:")
            for voice in voices[:10]:  # Show first 10
                print(f"       - {voice.get('name')} ({voice.get('voice_id')})")
            if len(voices) > 10:
                print(f"       ... and {len(voices) - 10} more")

            return None
        else:
            print(f"[ERROR] Failed to get voices: {response.status_code}")
            return None

    except Exception as e:
        print(f"[ERROR] Error fetching voices: {e}")
        return None


def _clean_script_for_tts(script):
    """
    Clean narration script by removing timing markers and formatting cues.

    Args:
        script: Raw script with timing markers

    Returns:
        Cleaned text suitable for TTS
    """
    import re

    # Remove timing markers like [0:00-0:08]
    script = re.sub(r'\[\d+:\d+-\d+:\d+\]', '', script)

    # Remove section headers like [INTRO], [CONCLUSION]
    script = re.sub(r'\[[A-Z]+\s*[A-Z]*\]', '', script)

    # Remove [PAUSE] markers
    script = script.replace('[PAUSE]', '')

    # Clean up extra whitespace
    script = re.sub(r'\n\s*\n', '\n\n', script)  # Multiple blank lines
    script = re.sub(r' +', ' ', script)  # Multiple spaces

    return script.strip()


# Inputs that name a voice/speaker on TTS nodes. Exact keys are authoritative;
# substring matches only run when no exact key exists anywhere in the graph.
_VOICE_INPUT_KEYS = ("voice", "voice_name", "speaker", "speaker_name", "tts_voice", "tts_model")
# A string value ending in one of these is a model/asset filename, not a voice
_MODEL_FILE_EXTS = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".onnx")


def _inject_voice_input(workflow, voice):
    """Set the selected voice on a TTS workflow's voice-ish string inputs.

    Never writes into values that look like model filenames, so loader nodes
    (e.g. Drama3Loader's model_name "drama3_...safetensors") survive even
    though their key contains a pattern word.
    """
    voice = (voice or "").strip()
    if not voice or voice == "default":
        return

    def _looks_like_model_file(value):
        return isinstance(value, str) and value.lower().endswith(_MODEL_FILE_EXTS)

    def _try_inject(exact_only):
        injected = False
        for node_id, node_data in workflow.items():
            if not isinstance(node_data, dict) or 'inputs' not in node_data:
                continue
            for key, value in list(node_data['inputs'].items()):
                key_l = str(key).lower()
                if not isinstance(value, str) or _looks_like_model_file(value):
                    continue
                if exact_only:
                    matched = key_l in _VOICE_INPUT_KEYS
                else:
                    # No bare "speaker" here: Drama3's "speakers" input is a
                    # multi-line mode selector, not a voice name
                    matched = any(p in key_l for p in ("voice", "tts_model"))
                if matched:
                    workflow[node_id]['inputs'][key] = voice
                    injected = True
                    logger.info(f"Set voice to '{voice}' in node {node_id}.{key}")
        return injected

    if not _try_inject(exact_only=True):
        _try_inject(exact_only=False)


def _generate_with_comfyui(script, output_path, workflow_name, voice, seed=None):
    """
    Generate audio using ComfyUI TTS workflow.

    Args:
        script: Text to synthesize
        output_path: Output audio file path
        workflow_name: Key in config.TTS_WORKFLOWS
        voice: Voice model name
        seed: Seed for the workflow's [seed] node (None = workflow's baked-in seed)

    Returns:
        Path to generated audio or None
    """
    try:
        # Resolve workflow config
        workflow_config = config.TTS_WORKFLOWS.get(workflow_name)
        if not workflow_config:
            logger.error(f"TTS workflow '{workflow_name}' not found in config.TTS_WORKFLOWS")
            return None

        workflow_path = workflow_config.get("workflow_path")
        if not workflow_path or not os.path.exists(workflow_path):
            logger.error(f"TTS workflow path not found: {workflow_path}")
            return None

        # Load workflow template
        with open(workflow_path, 'r', encoding='utf-8') as f:
            workflow = json.load(f)

        # Get node IDs from config
        text_node_id = workflow_config.get("text_node_id")
        save_node_id = workflow_config.get("save_node_id")

        # Inject script
        if text_node_id and text_node_id in workflow:
            # Find the text input key (usually 'text', 'string', or 'value')
            node_inputs = workflow[text_node_id].get('inputs', {})
            for key in ['text', 'string', 'value', 'text_input']:
                if key in node_inputs:
                    workflow[text_node_id]['inputs'][key] = script
                    logger.info(f"Injected script into node {text_node_id}.{key}")
                    break
        else:
            # Fallback: search for text input nodes
            text_node_patterns = ['text', 'prompt', 'tts_text', 'input_text']
            for node_id, node_data in workflow.items():
                if 'inputs' in node_data:
                    for key, value in node_data['inputs'].items():
                        if any(pattern in str(key).lower() for pattern in text_node_patterns):
                            if isinstance(value, str):
                                workflow[node_id]['inputs'][key] = script
                                logger.info(f"Fallback: Injected script into node {node_id}.{key}")

        # Inject voice — only into inputs that clearly name a voice/speaker.
        # Values that look like model files (Drama3's "model_name":
        # "*.safetensors") are never touched, so loader nodes survive.
        _inject_voice_input(workflow, voice)

        # Sticky seed: written into the workflow's [seed] node (often the same
        # node as the text input, e.g. Drama3Generate). For Drama3 the seed
        # picks the voice, so a stable seed reproduces the same voice.
        if seed is not None:
            from core.workflow_loader import inject_seed
            seed_node_id = workflow_config.get("seed_node_id")
            if inject_seed(workflow, seed_node_id, seed):
                logger.info(f"TTS seed: {seed} (node {seed_node_id})")
            else:
                logger.warning(f"TTS workflow '{workflow_name}' has no seed node; seed {seed} not applied")

        # Per-workflow saved Steps override (workflow_steps.json)
        from core.workflow_steps import apply_saved_steps
        apply_saved_steps(workflow, workflow_config, 'tts', workflow_name)

        # Submit to ComfyUI
        result = submit(workflow)
        prompt_id = result.get('prompt_id')

        if not prompt_id:
            print("[ERROR] No prompt_id returned from ComfyUI")
            return None

        print(f"[QUEUE] Narration TTS: Prompt {prompt_id[:8]}... submitted")

        # Wait for completion
        wait_result = wait_for_prompt_completion(prompt_id, timeout=300)  # 5 min timeout

        if not wait_result['success']:
            print(f"[ERROR] TTS generation failed: {wait_result.get('error', 'Unknown error')}")
            return None

        # Get audio output
        outputs = wait_result.get('outputs', [])
        audio_outputs = [o for o in outputs if o['type'] in ['audio', 'sound']]

        if audio_outputs:
            # Copy first audio output to target path
            audio_info = audio_outputs[0]
            source_path = audio_info.get('filename', '')

            if source_path:
                # Resolve against the output directory of the server that
                # rendered it (the history entry names the subfolder, e.g.
                # "audio"); a remote server's file is downloaded over HTTP
                full_source = get_output_file_path(
                    source_path, subfolder=audio_info.get('subfolder'), file_type='audio')

                if os.path.exists(full_source):
                    import shutil
                    shutil.copy2(full_source, output_path)
                    print(f"[PASS] Narration audio saved: {output_path}")
                    return output_path
                else:
                    print(f"[WARN] Source audio not found at {full_source}")
                    return full_source  # Return path anyway
            else:
                print("[WARN] Audio output filename not found")
        else:
            print("[WARN] No audio outputs found in ComfyUI response")

        return None

    except Exception as e:
        print(f"[ERROR] ComfyUI TTS generation failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def _generate_with_local_tts(script, output_path, voice, max_retries=3):
    """
    Generate audio using local TTS (edge-tts fallback).

    Args:
        script: Text to synthesize
        output_path: Output audio file path
        voice: Voice name
        max_retries: Total synthesis attempts before giving up

    Returns:
        Path to generated audio or None
    """
    try:
        import asyncio
        import re
        import time

        import edge_tts

        # Pass through edge-tts locale voices in any language (e.g. "en-GB-SoniaNeural",
        # "ur-PK-UzmaNeural"); a mismatched voice/language makes the service return no
        # audio at all. Anything else (None, "default", ElevenLabs names) gets the default.
        voice_name = (
            voice
            if voice and re.match(r"^[a-z]{2}-[A-Za-z]{2}-\w+Neural$", voice)
            else "en-US-AriaNeural"
        )

        logger.info(f"Using edge-tts with voice: {voice_name}")
        print(f"[INFO] Using edge-tts with voice: {voice_name}")

        async def generate():
            communicate = edge_tts.Communicate(script, voice_name)
            await communicate.save(output_path)

        for attempt in range(1, max_retries + 1):
            try:
                asyncio.run(generate())
                break
            except Exception as e:
                # A failed attempt can leave a partial file behind
                if os.path.exists(output_path):
                    os.remove(output_path)
                if attempt == max_retries:
                    raise
                delay = 2 * attempt
                logger.warning(f"edge-tts attempt {attempt}/{max_retries} failed: {e} (retrying in {delay}s)")
                print(f"[WARN] Local TTS attempt {attempt}/{max_retries} failed, retrying in {delay}s")
                time.sleep(delay)

        if os.path.exists(output_path):
            file_size = os.path.getsize(output_path)
            logger.info(f"Narration audio saved: {output_path} ({file_size:,} bytes)")
            print(f"[PASS] Narration audio saved: {output_path}")
            return output_path
        else:
            logger.error("Audio file was not created")
            print("[ERROR] Audio file was not created")
            return None

    except ImportError:
        print("[ERROR] edge-tts not installed. Install with: pip install edge-tts")
        print("[HINT] Or use ComfyUI TTS workflow with --tts-workflow")
        return None
    except Exception as e:
        print(f"[ERROR] Local TTS generation failed: {e}")
        if "No audio was received" in str(e):
            print(
                "[HINT] The service returned no audio — usually the narration text language "
                "doesn't match the selected voice (e.g. Urdu text with an English voice). "
                "Pick a voice that matches the narration language."
            )
        return None


def generate_scene_narration(project_id, scene_id, text, tts_method=None, tts_workflow=None, voice=None, seed=None):
    """
    Generate narration for a single scene with versioning.

    Args:
        project_id: Project identifier
        scene_id: The scene's scene_id label from story.json ('1', '2', ...
            for new projects; legacy projects store plain numbers)
        text: Narration text
        tts_method: Optional override for TTS method
        tts_workflow: Optional override for TTS workflow
        voice: Optional override for voice
        seed: ComfyUI TTS seed (comfyui method only)

    Returns:
        Dictionary with status and paths
    """
    from core.project_manager import ProjectManager
    from core.scene_ids import scene_file_tag
    project_mgr = ProjectManager()

    # Defaults from config
    tts_method = tts_method or config.TTS_METHOD
    tts_workflow = tts_workflow or config.TTS_WORKFLOW
    voice = voice or config.TTS_VOICE
    narration_dir = os.path.join(project_mgr.get_project_dir(project_id), "narration")
    os.makedirs(narration_dir, exist_ok=True)

    # File tag derived from the scene_id label itself ('1' -> '001')
    display_index = scene_file_tag(scene_id)

    # Version discovery
    import glob
    pattern = os.path.join(narration_dir, f"scene_{display_index}_*.wav")
    existing_files = glob.glob(pattern)

    version = 1
    if existing_files:
        versions = []
        for f in existing_files:
            try:
                v_part = os.path.basename(f).split('_')[-1].split('.')[0]
                versions.append(int(v_part))
            except (ValueError, IndexError):
                continue
        if versions:
            version = max(versions) + 1

    filename = f"scene_{display_index}_{version:03d}.wav"
    output_path = os.path.join(narration_dir, filename)

    print(f"\n[NARRATION] Generating Scene {display_index} version {version}...")
    
    generated_path = generate_narration_audio(
        text,
        str(output_path),
        tts_method=tts_method,
        tts_workflow=tts_workflow,
        voice=voice,
        seed=seed
    )
    
    if generated_path:
        # Relativize for storage
        rel_path = f"narration/{filename}"
        return {
            "status": "success",
            "full_path": str(generated_path),
            "rel_path": rel_path,
            "version": version
        }
    else:
        return {
            "status": "error",
            "message": "Generation failed"
        }

