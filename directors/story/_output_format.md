# Story Output Format

## Video Duration Planning

You are creating a story for a **{VIDEO_LENGTH}-second video**.

### Scene Duration Allocation

You MUST assign a `scene_duration` (in seconds) to each scene.

**Rules**:

1. Each scene must have a `scene_duration` field (integer, in seconds)
2. Sum of all scene_duration must equal {VIDEO_LENGTH}
3. Minimum scene duration: 15 seconds

### Scene Boundary Continuity

When consecutive scenes share the same location (or continue the same journey or event), they are physically continuous: scene N+1's `action` MUST open from scene N's ending state — same character positions, poses and ongoing motion — never a reset to a neutral stance. A change of location is the only clean cut; if time genuinely skips, say so explicitly in the action's first sentence.

## Output Format

Respond with a single valid JSON object only — no commentary before or after it. Markdown code fences are tolerated but not needed:

```json
{
  "title": "Video title here",
  "description": "A short, engaging description of the video",
  "tags": ["tag1", "tag2", "tag3"],
  "seo_keywords": ["keyword1", "keyword2", "keyword3"],
  "title_options": [
    "Intriguing title 1",
    "Intriguing title 2",
    "Intriguing title 3"
  ],
  "thumbnail_moments": [
    "Description of visual hook for thumbnail 1",
    "Description of visual hook for thumbnail 2"
  ],
  "thumbnail_prompt_16_9": "A highly detailed, cinematic prompt for a 16:9 Youtube thumbnail image",
  "thumbnail_prompt_9_16": "A highly detailed, cinematic prompt for a 9:16 Shorts/TikTok thumbnail image",
  "chapters": [
    {"time": "0:00", "title": "Introduction"},
    {"time": "2:30", "title": "The Main Core"}
  ],
  "description_preview": "First 150 characters of video description for SEO",
  "style": "Description of the visual and narrative style",
  "characters": [
    {
      "name": "Character Name",
      "image_prompt": "Detailed cinematic prompt defining both face and full body appearance on white background. Face, hair, body and clothing ONLY — never weapons, tools or carried objects; anything the character carries or uses belongs in \"props\" so it gets its own reference sheet.",
      "voice_type": "Voice requirements",
      "personality": "Key personality traits",
      "attire": "Description of clothing"
    }
  ],
  "props": [
    {
      "name": "Recurring Prop Name",
      "image_prompt": "Detailed product-style prompt for the object alone: form, materials, colors, scale, distinctive features, and the visual states it appears in"
    }
  ],
  "scenes": [
    {
      "scene_id": "1",
      "location": "Short name of the setting",
      "characters": "Who is in the scene",
      "action": "What happens in this scene",
      "emotion": "Primary emotion of the scene",
      "narration": "Voice-over text. Write EXACTLY enough text to fill the scene_duration. Since average speaking rate is ~2.5 words per second, a 60-second scene needs ~150 words of narration.",
      "music_prompt": "Instrumental background music direction for this scene: genre/mood, tempo, key instruments, dynamics (e.g., 'slow melancholic piano with ambient pads, 70 BPM, builds to warm strings'). No lyrics, no vocals, 1-2 sentences.",
      "set_prompt": "Detailed background image prompt for this scene's environment (location stays a short name): a WIDE ESTABLISHING VIEW of the empty space — geography, architecture and key objects with their materials, weather and time of day, lighting, atmosphere. Not a close-up, not a single-object shot, no camera/cinematography language; 2-3 sentences, no people. Describe the space AS THE SCENE BEGINS: a set-dominant creature, machine or antagonist from \"props\" stands ACTIVE in the state its scene-start action implies (upright, fighting, glowing) — never its destroyed or abandoned end-state unless this scene IS the aftermath; destruction plays out in the shots, not in the plate.",
      "scene_duration": 45
    }
  ]
}
```

## Props Rules (recurring objects that need reference sheets)

- `props` lists the recurring tangible objects that must look identical across scenes: vehicles, tools, equipment, landmarks-in-miniature — and non-speaking recurring entities (creatures, machines, robots). Non-speakers go here, NOT in `characters`.
- Name each prop memorably and reuse the exact same name everywhere — a bare or ambiguous name produces a wrong reference sheet ("Ember" alone would be drawn as fire, not as the sword named Ember).
- Every prop needs an `image_prompt` detailed enough to draw the object alone on a plain background.
- 0-8 entries. One-off objects and anything a character wears on their body do NOT belong here. Write `[]` when nothing qualifies.

