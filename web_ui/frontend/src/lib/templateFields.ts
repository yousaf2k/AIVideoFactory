/**
 * {placeholder} tokens of a prompt template.
 *
 * A token may carry predefined choices after a colon with pipe separators,
 * e.g. {Style:Studio Ghibli|3D Pixar|2D Anime} — label "Style", dropdown with
 * those three values; option values may themselves contain colons ("16:9"),
 * so the colon splits once. Plain {name} tokens are free-text fields.
 *
 * Tokens may span multiple lines — option lists read better on their own
 * lines in the template editor:
 *
 *   {Style:
 *     Studio Ghibli:soft painted ghibli look
 *     |
 *     Film Noir:high contrast noir look
 *   }
 *
 * All helpers here fold that whitespace away, so a multi-line token parses
 * and fills exactly like its single-line form. This mirrors the backend
 * parser (core/sheet_templates.py).
 */

/** A {placeholder} body — matches across newlines, ends at the next brace. */
export const TEMPLATE_FIELD_RE = /\{([^{}]+?)\}/g;

/** Escape a string for literal use inside a RegExp. */
export function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Collapse whitespace (incl. newlines) inside a matched token body so
 * multi-line tokens parse like the single-line form.
 */
export function normalizeFieldBody(body: string): string {
  return body.replace(/\s+/g, " ").trim();
}

/**
 * RegExp matching the whole `{token}` for a normalized field body,
 * tolerating whatever whitespace the original template used.
 */
export function fieldTokenRe(body: string): RegExp {
  const pattern = escapeRegExp(body).split(" ").join("\\s+");
  return new RegExp(`\\{\\s*${pattern}\\s*\\}`, "g");
}

/**
 * RegExp matching the whole `{token}` for a field NAME — with or without
 * its options part (`{Style}` and `{Style:a|b}` both match `{Style}`).
 */
export function fieldKeyRe(key: string): RegExp {
  return new RegExp(`\\{\\s*${escapeRegExp(key)}\\s*(?::[^{}]*)?\\}`, "g");
}
