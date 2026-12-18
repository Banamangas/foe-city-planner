"""Print the CHANGELOG.md section for a version tag (used by the release job).

Usage: python scripts/release_notes.py v1.0.1 [CHANGELOG.md]
Exits 1 when the tag has no section or the section is empty, so a release
never goes out without notes.
"""
from __future__ import annotations

import sys
from pathlib import Path


def section(text: str, tag: str) -> str | None:
    """Body of the `## <tag>` section (up to the next `## `), or None."""
    lines = text.splitlines()
    body: list[str] | None = None
    for line in lines:
        if line.startswith("## "):
            if body is not None:
                break
            words = line[3:].split()
            if words and words[0] == tag:
                body = []
            continue
        if body is not None:
            body.append(line)
    if body is None:
        return None
    out = "\n".join(body).strip()
    return out or None


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not 1 <= len(args) <= 2:
        print(__doc__, file=sys.stderr)
        return 2
    tag = args[0]
    path = Path(args[1] if len(args) == 2 else "CHANGELOG.md")
    notes = section(path.read_text(encoding="utf-8"), tag)
    if notes is None:
        print(f"{path} has no section '## {tag}' (or it is empty): "
              "add one before tagging.", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
