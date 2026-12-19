"""
Unit tests for the system sheet prompt templates registry
(core/sheet_templates.py) — the committed templates/ folder backing the
character/prop/background sheet-generation template picker.

Covers:
- list/read round-trip per kind, missing folder -> []
- create/save/delete lifecycle + traversal/name rejection
- {@Shared/Styles} inlining (recursive, cycle-kept-literal, unresolved literal)
- render: context fill, values override, dropdown default, leftover-strip
- Shared/Styles.md contract (when present): a {Style:...} dropdown with
  options migrated from styles.json
"""
import os
import sys

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import core.sheet_templates as st


@pytest.fixture
def templates_dir(tmp_path, monkeypatch):
    """Isolated templates/ root."""
    root = tmp_path / "templates"
    for sub in st.TEMPLATE_KINDS.values():
        (root / sub).mkdir(parents=True)
    monkeypatch.setattr(st, "TEMPLATES_DIR", str(root))
    return str(root)


def _write(kind, name, content):
    folder = os.path.join(st.TEMPLATES_DIR, st.TEMPLATE_KINDS[kind])
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.md"), "w", encoding="utf-8") as f:
        f.write(content)


class TestRegistry:
    def test_list_round_trip(self, templates_dir):
        assert st.list_sheet_templates("character") == []
        st.create_sheet_template("character", "With Style", "look: {@Shared/Styles}")
        st.create_sheet_template("character", "8-View", "eight views of {description}")
        names = [t["name"] for t in st.list_sheet_templates("character")]
        assert names == ["8-View", "With Style"]  # sorted case-insensitively

    def test_read_and_save(self, templates_dir):
        st.create_sheet_template("prop", "Product Sheet", "sheet of {description}")
        assert st.read_sheet_template("prop", "Product Sheet") == "sheet of {description}"
        st.save_sheet_template("prop", "Product Sheet", "sheet of {description}, painted")
        assert st.read_sheet_template("prop", "Product Sheet") == "sheet of {description}, painted"

    def test_delete(self, templates_dir):
        st.create_sheet_template("background", "Single View", "wide view of {description}")
        st.delete_sheet_template("background", "Single View")
        with pytest.raises(FileNotFoundError):
            st.read_sheet_template("background", "Single View")

    def test_missing_raises(self, templates_dir):
        with pytest.raises(FileNotFoundError):
            st.read_sheet_template("character", "Nope")

    def test_traversal_rejected(self, templates_dir):
        for bad in ["../Styles", "a/b", "a\\b", "..", "", ".md", "x.md", "x..md"]:
            with pytest.raises(ValueError):
                st.create_sheet_template("character", bad, "x")
            with pytest.raises(ValueError):
                st.read_sheet_template("character", bad)

    def test_unknown_kind_rejected(self, templates_dir):
        with pytest.raises(ValueError):
            st.list_sheet_templates("vehicles")


class TestInline:
    def test_shared_styles_reference_inlined(self, templates_dir):
        _write("shared", "Styles", "{Style:Ghibli soft watercolor|Dark fantasy}")
        _write("character", "Styled", "sheet of {description} in {@Shared/Styles}")
        content = st.read_sheet_template("character", "Styled")
        assert content == "sheet of {description} in {Style:Ghibli soft watercolor|Dark fantasy}"

    def test_forward_slash_ref(self, templates_dir):
        _write("shared", "Styles", "STYLE_OPTIONS")
        _write("character", "Styled", "{@Shared/Styles}")
        assert st.read_sheet_template("character", "Styled") == "STYLE_OPTIONS"

    def test_cycle_kept_literal(self, templates_dir):
        _write("shared", "A", "A{@shared/B}")
        _write("shared", "B", "B{@shared/A}")
        content = st.read_sheet_template("shared", "A")
        assert "A" in content and "B" in content  # resolves one level, stops the cycle

    def test_unresolved_kept_literal(self, templates_dir):
        _write("character", "X", "{@shared/Missing} body")
        assert st.read_sheet_template("character", "X") == "{@shared/Missing} body"


class TestRender:
    def test_context_and_values(self, templates_dir):
        _write("character", "T", "{name}: {description} in {Style:default style}")
        rendered = st.render_sheet_template(
            "character", "T",
            values={"Style": "gold seams"},
            context={"name": "Rin", "description": "young courier"},
        )
        assert rendered == "Rin: young courier in gold seams"

    def test_values_win_over_context(self, templates_dir):
        _write("character", "T", "{description}")
        rendered = st.render_sheet_template(
            "character", "T", values={"description": "winner"}, context={"description": "loser"})
        assert rendered == "winner"

    def test_leftover_fields_stripped(self, templates_dir):
        # Unknown plain fields strip; unknown dropdowns keep their first
        # option (deterministic default for headless renders)
        _write("character", "T", "{description} {unknown_field} {Unknown:opt}")
        rendered = st.render_sheet_template(
            "character", "T", values={}, context={"description": "courier"})
        assert rendered == "courier  opt"

    def test_dropdown_default_in_headless_render(self, templates_dir):
        _write("background", "T", "{description}, {shot_type:wide|medium} angle")
        rendered = st.render_sheet_template(
            "background", "T", values={}, context={"description": "a drowned city"})
        assert rendered == "a drowned city, wide angle"

    def test_name_value_dropdown(self, templates_dir):
        """{Field:Name:Value|...} — the name renders in the dropdown, the
        value fills the prompt (headless default = first option's value)."""
        _write("character", "T", "{description} in {Style:Ghibli:soft painted ghibli look|Noir:dark high-contrast noir look}")
        rendered = st.render_sheet_template(
            "character", "T", values={}, context={"description": "young courier"})
        assert rendered == "young courier in soft painted ghibli look"

        rendered = st.render_sheet_template(
            "character", "T",
            values={"Style": "dark high-contrast noir look"},
            context={"description": "young courier"},
        )
        assert rendered == "young courier in dark high-contrast noir look"

    def test_multiline_dropdown(self, templates_dir):
        """A {Field:...} placeholder may span lines — options on their own
        lines (even bare | separators) read better in the editor and must
        parse like the single-line form."""
        _write("character", "T", "{Style:\nGhibli:soft painted look\n|\nNoir:hard shadows|VHS\n}")
        # Headless default = first option's value
        rendered = st.render_sheet_template("character", "T", values={}, context={})
        assert rendered == "soft painted look"
        # An explicit value replaces the whole multi-line token
        rendered = st.render_sheet_template(
            "character", "T", values={"Style": "hard shadows"}, context={})
        assert rendered == "hard shadows"

    def test_multiline_plain_field(self, templates_dir):
        """Even a plain {field} may wrap lines; values still fill it."""
        _write("character", "T", "portrait of {\nname\n}")
        rendered = st.render_sheet_template("character", "T", values={}, context={"name": "Rin"})
        assert rendered == "portrait of Rin"


class TestSharedStylesContract:
    def test_styles_md_is_a_parseable_style_dropdown(self):
        """The committed Shared/Styles.md (migrated from styles.json) stays a
        single {Style:...} dropdown with at least one non-empty option. The
        file is user-edited (the Assets page) and may pretty-print its options
        across lines — parse via the real field regex instead of string
        surgery, so a multi-line layout stays valid (regression: line breaks
        used to break the dropdown entirely)."""
        path = os.path.join(st.TEMPLATES_DIR, st.TEMPLATE_KINDS["shared"], "Styles.md")
        if not os.path.isfile(path):
            pytest.skip("Shared/Styles.md not present")
        with open(path, encoding="utf-8") as f:
            content = f.read()
        fields = st._FIELD_RE.findall(content)
        style_fields = [b for b in fields if b.strip().startswith("Style:")]
        assert len(style_fields) == 1, f"expected exactly one {{Style:...}} field, got {len(style_fields)}"
        body = style_fields[0]
        options = [o.strip() for o in body.split(":", 1)[1].split("|")]
        assert len([o for o in options if o]) >= 1
