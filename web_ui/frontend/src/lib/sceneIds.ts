/**
 * scene_id helpers.
 *
 * scene_id is an opaque text label stored on each scene ('1', '2', ... for
 * new projects; legacy projects keep their plain 0-based numbers). It never
 * drives array access — look scenes up by value and display numbers by
 * array position so both conventions render identically.
 */

/** Find a scene by its scene_id label (string compare). */
export function findSceneBySceneId<T extends { scene_id?: number | string }>(
  scenes: T[] | undefined,
  sceneId: number | string | null | undefined
): T | undefined {
  if (sceneId === null || sceneId === undefined) return undefined
  return scenes?.find((s) => String(s.scene_id) === String(sceneId))
}

/**
 * Human-facing scene number for display: the scene's array position (1-based).
 * Never render `scene_id + 1` — new projects store 1-based ids and would
 * double-shift.
 */
export function sceneDisplayNumber(
  scenes: { scene_id?: number | string }[] | undefined,
  sceneId: number | string | null | undefined
): number | null {
  if (sceneId === null || sceneId === undefined) return null
  const idx = scenes?.findIndex((s) => String(s.scene_id) === String(sceneId)) ?? -1
  return idx >= 0 ? idx + 1 : null
}
