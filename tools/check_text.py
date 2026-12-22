"""Check that the docs stay easy to read and that their links work.

It fails on hype words, emojis and links to files or headings that do not exist.
"""

import re
import sys
from collections.abc import Iterator
from pathlib import Path

HYPE = (
    "robust",
    "seamless",
    "seamlessly",
    "cutting-edge",
    "powerful",
    "best-in-class",
    "world-class",
    "state-of-the-art",
    "revolutionary",
    "game-changing",
)
HYPE_PATTERN = re.compile(r"\b(" + "|".join(map(re.escape, HYPE)) + r")\b", re.IGNORECASE)
EMOJI_PATTERN = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]")
LINK_PATTERN = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)


def slug(heading: str) -> str:
    """Turn a heading into the link name that GitHub gives it."""
    kept = re.sub(r"[^\w\- ]", "", heading.lower())
    return kept.replace(" ", "-")


def problems(path: Path) -> Iterator[str]:
    """Yield one line of text for each problem in a Markdown file."""
    text = path.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        for match in HYPE_PATTERN.finditer(line):
            yield f"{path}:{number}: hype word '{match.group()}'"
        if EMOJI_PATTERN.search(line):
            yield f"{path}:{number}: emoji"
        for match in LINK_PATTERN.finditer(line):
            target = match.group(1)
            if re.match(r"[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            linked = path.parent / file_part if file_part else path
            if not linked.exists():
                yield f"{path}:{number}: link to missing file '{target}'"
            elif anchor and linked.suffix == ".md":
                headings = HEADING_PATTERN.findall(linked.read_text(encoding="utf-8"))
                if anchor not in {slug(h) for h in headings}:
                    yield f"{path}:{number}: link to missing heading '{target}'"


def main(root: Path) -> int:
    """Check the README and all docs under a folder. Return 1 if there is a problem."""
    files = [root / "README.md", *sorted((root / "docs").rglob("*.md"))]
    found = [problem for path in files for problem in problems(path)]
    print("\n".join(found) if found else f"{len(files)} text files are fine")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parent.parent))
