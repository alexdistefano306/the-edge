"""Build `the-edge.skill`: a ZIP bundle of `the-edge-SKILL-v3.0.md` whose SOLE entry is
`the-edge/SKILL.md` -- the installable convention Claude Desktop's skill UI expects (see
docs/superpowers/specs/2026-06-26-the-edge-skill-v3-blind-handoff-design.md, "Bundle +
install": "a ZIP whose single entry is `the-edge/SKILL.md`").

Reproducible: re-running with an unchanged source produces a byte-identical member
(same arcname, same content). History: PowerShell's `Compress-Archive` once wrote a
backslash path in the local file header that strict zip readers rejected (fixed
2026-07-01, commit 17d77c5) -- always build with Python's `zipfile`, whose `ZipInfo`
arcnames are forward-slash by construction, never PowerShell.

Run:
    python scripts/build_skill.py            # rebuild the-edge.skill at repo root
    python scripts/build_skill.py --check     # verify an existing bundle, don't rebuild

Committing the repo `.md` (or rebuilding this ZIP) ships nothing by itself -- the live
`/the-edge` is an uploaded Claude Desktop artifact; a human must re-upload the rebuilt
`the-edge.skill` through the skill UI (see docs/the-edge-v34-upload-checklist.md).
"""
import argparse
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_MD = REPO_ROOT / "the-edge-SKILL-v3.0.md"
BUNDLE = REPO_ROOT / "the-edge.skill"
ARCNAME = "the-edge/SKILL.md"


def build(source=SOURCE_MD, bundle=BUNDLE):
    """Write `bundle` as a ZIP whose sole entry (`ARCNAME`) holds `source`'s bytes.
    Returns `bundle`."""
    bundle = Path(bundle)
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(source, arcname=ARCNAME)
    return bundle


def verify(bundle=BUNDLE):
    """Assert `bundle` has exactly one entry, named `ARCNAME` with forward slashes, and
    return its decoded text. Raises AssertionError on any structural mismatch."""
    with zipfile.ZipFile(bundle) as z:
        names = z.namelist()
        if names != [ARCNAME]:
            raise AssertionError(f"expected sole entry {ARCNAME!r}, got {names!r}")
        info = z.getinfo(ARCNAME)
        if "\\" in info.filename:
            raise AssertionError(f"arcname must use forward slashes, got {info.filename!r}")
        return z.read(ARCNAME).decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                         help="verify the existing bundle instead of rebuilding it")
    args = parser.parse_args()

    if args.check:
        text = verify()
        print(f"OK: {BUNDLE.name} sole entry {ARCNAME!r} ({len(text)} chars)")
        return

    build()
    text = verify()
    print(f"Built {BUNDLE.name} <- {SOURCE_MD.name} (sole entry {ARCNAME!r}, {len(text)} chars)")


if __name__ == "__main__":
    main()
