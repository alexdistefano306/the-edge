import re
import zipfile

from scripts.build_skill import ARCNAME, SOURCE_MD, build, verify


def test_build_skill_zip_sole_entry_is_the_edge_skill_md(tmp_path):
    bundle = tmp_path / "the-edge.skill"
    build(source=SOURCE_MD, bundle=bundle)

    with zipfile.ZipFile(bundle) as z:
        assert z.namelist() == [ARCNAME] == ["the-edge/SKILL.md"]
        info = z.getinfo(ARCNAME)
        assert "\\" not in info.filename  # forward slashes only (strict zip readers)
        raw = z.read(ARCNAME)

    # Compare raw bytes (not .read_text(), which normalizes newlines) -- the ZIP must
    # carry the source file's exact bytes, whatever its line endings.
    assert raw == SOURCE_MD.read_bytes()


def test_build_skill_rebuild_is_reproducible(tmp_path):
    """Re-running the build against an unchanged source yields a byte-identical member."""
    first = build(source=SOURCE_MD, bundle=tmp_path / "a.skill")
    second = build(source=SOURCE_MD, bundle=tmp_path / "b.skill")
    with zipfile.ZipFile(first) as za, zipfile.ZipFile(second) as zb:
        assert za.read(ARCNAME) == zb.read(ARCNAME)


def test_build_skill_frontmatter_is_v3_8_0_and_lists_wnba_lol_cs2_and_tennis(tmp_path):
    bundle = tmp_path / "the-edge.skill"
    build(source=SOURCE_MD, bundle=bundle)
    text = verify(bundle=bundle)

    frontmatter = text.split("---", 2)[1]
    # `name` must be kebab-case per the Agent Skills spec (Cowork / the skill
    # validator reject "The Edge"); version + other metadata now nest under
    # `metadata:` so only spec-allowed top-level keys remain.
    assert re.search(r'^name:\s*the-edge\s*$', frontmatter, re.MULTILINE)
    assert re.search(r'^\s+version:\s*"3\.8\.0"', frontmatter, re.MULTILINE)
    assert "WNBA" in frontmatter
    assert "LoL" in frontmatter
    assert "CS2" in frontmatter
    assert "Tennis" in frontmatter


def test_verify_rejects_extra_entries(tmp_path):
    bundle = tmp_path / "bad.skill"
    with zipfile.ZipFile(bundle, "w") as z:
        z.writestr(ARCNAME, "content")
        z.writestr("the-edge/extra.txt", "stowaway")

    try:
        verify(bundle=bundle)
        assert False, "expected AssertionError for a non-sole entry"
    except AssertionError as e:
        assert "sole entry" in str(e)
