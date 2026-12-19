"""System prompt templates for reference-sheet generation.

Templates are committed `.md` files under the repo-root `templates/` folder,
one subfolder per sheet kind — `Character Sheets`, `Props`, `Backgrounds` —
plus `Shared/` for reusable option templates (e.g. `Styles.md`, whose content
is a `{Style:<option>|<option>}` dropdown placeholder that sheet templates
inline via `{@Shared/Styles}`).

Placeholders:
- `{name}` / `{description}` auto-fill from the generation context.
- `{field:option|option}` and plain `{field}` are user-fillable — the generate
  dialog renders them as inputs; headless paths fill from template values and
  strip anything left over. A placeholder may span multiple lines (options on
  their own lines read better in the editor); interior whitespace is folded
  when the options are parsed.
- `{@Shared/Styles}` style references are inlined server-side on read
  (recursive, cycle-safe; unresolved references stay literal).

The folder is re-read on every call, so edits from the Assets page apply
without a restart. Files are committed to source control.
"""
import os
import re
from typing import Dict, List, Optional

from config import PROJECT_ROOT

TEMPLATES_DIR = os.path.join(PROJECT_ROOT, "templates")

# Sheet kinds -> committed subfolders
TEMPLATE_KINDS = {
    "character": "Character Sheets",
    "prop": "Props",
    "background": "Backgrounds",
    "shared": "Shared",
}

# When no template is explicitly selected, sheets render from these files
# (committed mirrors of the built-in prompt builders — editable from the
# Assets page). If a file is deleted, the processors fall back to their
# built-in Python builders.
DEFAULT_TEMPLATES = {
    "character": "8-View Default",
    "prop": "Product Sheet",
    "background": "2x2 Multi-Angle Grid",
}

MAX_INLINE_DEPTH = 8
_INLINE_REF_RE = re.compile(r"\{@([^{}\n]+?)\}")
# A placeholder field: {name}, {Style:option|option}, {shot_type:wide|medium}...
# The body may span multiple lines (pretty-printed option lists); only a
# closing/unopened brace ends it.
_FIELD_RE = re.compile(r"\{([^{}]+?)\}")
# Leftover single-brace placeholders that no one filled (headless render)
_LEFTOVER_FIELD_RE = re.compile(r"\{[^{}]+?\}")


def _resolve_kind(kind: str) -> str:
    """Kind key from either the key ('character') or the display folder
    ('Character Sheets')."""
    k = (kind or "").strip().lower()
    if k in TEMPLATE_KINDS:
        return k
    for key, folder in TEMPLATE_KINDS.items():
        if folder.lower() == k:
            return key
    raise ValueError(
        f"Unknown template kind '{kind}'. Must be one of: {', '.join(TEMPLATE_KINDS)}")


def _kind_dir(kind: str) -> str:
    folder = TEMPLATE_KINDS[_resolve_kind(kind)]
    return os.path.join(TEMPLATES_DIR, folder)


def _template_path(kind: str, name: str) -> str:
    """Resolved template path; rejects traversal and path/hostile characters
    (separators, dot segments, extension dots) in the name."""
    folder = _kind_dir(kind)
    safe_name = (name or "").strip()
    if (not safe_name or "/" in safe_name or "\\" in safe_name
            or ".." in safe_name or "." in safe_name):
        raise ValueError(f"Invalid template name '{name}'")
    path = os.path.join(folder, f"{safe_name}.md")
    if not os.path.abspath(path).lower().startswith(os.path.abspath(TEMPLATES_DIR).lower()):
        raise ValueError(f"Invalid template name '{name}'")
    return path


def list_sheet_templates(kind: str) -> List[Dict[str, str]]:
    """Templates of one kind: [{name}] in name order. Missing folder -> []."""
    folder = _kind_dir(kind)
    if not os.path.isdir(folder):
        return []
    names = []
    for filename in os.listdir(folder):
        stem, ext = os.path.splitext(filename)
        if ext.lower() in (".md", ".txt") and stem.strip():
            names.append(stem.strip())
    return sorted(({"name": n} for n in names), key=lambda e: e["name"].lower())


def template_exists(kind: str, name: str) -> bool:
    try:
        return os.path.isfile(_template_path(kind, name))
    except ValueError:
        return False


def read_sheet_template(kind: str, name: str, inline: bool = True,
                        _chain: Optional[List[str]] = None) -> str:
    """Content of one template. With inline=True, `{@Shared/Styles}` style
    references (back- or forward-slash) are replaced by the referenced
    template's content, recursively; unresolved references stay literal."""
    path = _template_path(kind, name)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Template '{name}' not found in {kind}")
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    if not inline:
        return content

    chain = list(_chain or []) + [f"{kind}/{name}"]
    if len(chain) > MAX_INLINE_DEPTH:
        return content

    def _replace(match: re.Match) -> str:
        ref = match.group(1).strip()
        parts = [p.strip() for p in ref.replace("/", "\\").split("\\") if p.strip()]
        if len(parts) == 2:
            ref_kind, ref_name = parts
        else:
            ref_kind, ref_name = "shared", parts[0] if parts else ""
        key = f"{ref_kind}/{ref_name}"
        if key in chain:
            return match.group(0)  # cycle: keep literal
        try:
            return read_sheet_template(ref_kind, ref_name, inline=True, _chain=chain)
        except (FileNotFoundError, ValueError):
            return match.group(0)  # unresolved: keep literal

    return _INLINE_REF_RE.sub(_replace, content)


def save_sheet_template(kind: str, name: str, content: str) -> str:
    """Overwrite an existing template; returns its relative path."""
    path = _template_path(kind, name)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Template '{name}' not found in {kind}")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content or "")
    return f"templates/{_kind_dir(kind).split('templates')[-1].strip(os.sep)}/{name}.md"


def create_sheet_template(kind: str, name: str, content: str) -> str:
    """Create a new template; refuses to overwrite an existing one."""
    path = _template_path(kind, name)
    if os.path.isfile(path):
        raise ValueError(f"Template '{name}' already exists in {kind}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content or "")
    return path


def delete_sheet_template(kind: str, name: str) -> None:
    path = _template_path(kind, name)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Template '{name}' not found in {kind}")
    os.remove(path)


def _fill_dropdown_default(match: re.Match) -> str:
    """An unfilled dropdown placeholder `{Field:a|b|c}` keeps its first
    option (deterministic default for headless renders)."""
    body = match.group(1)
    return body.split("|", 1)[0].strip() if "|" in body else match.group(0)


def render_sheet_template(kind: str, name: str,
                          values: Optional[Dict[str, str]] = None,
                          context: Optional[Dict[str, str]] = None) -> str:
    """Read + inline a template, then fill placeholders.

    Fill order: `context` ({name}, {description}, {style}) first, then
    `values` (the user's field inputs — wins over context), then dropdown
    placeholders `{f:a|b}` keep their first option, and any remaining single-
    brace placeholder is stripped so headless renders stay clean.
    """
    content = read_sheet_template(kind, name, inline=True)
    ctx = {k: v for k, v in (context or {}).items() if v is not None}
    vals = {k: v for k, v in (values or {}).items() if v is not None}

    def _replace(match: re.Match) -> str:
        body = match.group(1)
        colon = body.find(":")
        field = (body[:colon] if colon != -1 else body).strip()
        if colon != -1:
            # Dropdown placeholder {Field:Name1:Value1|Name2:Value2} — options
            # are "Name:Value" pairs (the name renders in the dropdown, the
            # value is what fills the prompt). Plain options (no inner colon)
            # are their own value. Newlines inside the body are formatting —
            # folded away so multi-line option lists parse like single-line.
            options = []
            for opt in body[colon + 1:].split("|"):
                opt = " ".join(opt.split())
                if not opt:
                    continue
                c = opt.find(":")
                if c == -1:
                    options.append((opt, opt))
                else:
                    options.append((opt[:c].strip(), opt[c + 1:].strip()))
            if field in vals:
                return vals[field]
            if field in ctx:
                return ctx[field]
            return options[0][1] if options else ""
        field = field.strip()
        if field in vals:
            return vals[field]
        if field in ctx:
            return ctx[field]
        return match.group(0)  # unknown: caller strips if desired

    rendered = _FIELD_RE.sub(_replace, content)
    # Strip anything still unfilled so headless prompts stay clean
    return _LEFTOVER_FIELD_RE.sub("", rendered)
