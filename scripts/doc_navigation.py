"""Maintain clickable tables of contents without treating code as headings."""

import re
from pathlib import Path


START = "<!-- BEGIN DOCUMENT TOC -->"
END = "<!-- END DOCUMENT TOC -->"
BLOCK = re.compile(rf"{re.escape(START)}\n.*?\n{re.escape(END)}\n*", re.DOTALL)
DEPTHS = {"TOOLS_API.md": 2, "TOOL_INDEX.md": 2, "TOOL_INDEX_FILTERED.md": 2}


def headings(document):
    """Return (level, title, anchor, offset), including duplicate-heading suffixes."""
    used = set()
    fence = None
    offset = 0
    result = []
    for line in document.splitlines(keepends=True):
        if fence:
            char, length = fence
            if re.fullmatch(rf" {{0,3}}{re.escape(char)}{{{length},}}[ \t]*", line.rstrip("\r\n")):
                fence = None
        else:
            opening = re.match(r" {0,3}(`{3,}|~{3,})", line)
            match = re.match(r" {0,3}(#{1,6})[ \t]+(.+?)[ \t]*\r?\n?$", line)
            if opening:
                fence = (opening[1][0], len(opening[1]))
            elif match:
                title = re.sub(r"[ \t]+#+$", "", match[2])
                base = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
                anchor = base
                suffix = 0
                while anchor in used:
                    suffix += 1
                    anchor = f"{base}-{suffix}"
                used.add(anchor)
                result.append((len(match[1]), title, anchor, offset))
        offset += len(line)
    return result


def with_document_toc(document, max_depth=3):
    """Replace the old TOC, preserving body headings and existing tool anchors."""
    document = BLOCK.sub("", document)
    sections = headings(document)
    old_toc = next((item for item in sections if item[0] == 2 and item[1] == "目录"), None)
    if old_toc:
        end = next((item[3] for item in sections if item[3] > old_toc[3] and item[0] <= 2), len(document))
        document = document[:old_toc[3]] + document[end:]
    sections = headings(document)
    entries = [item for item in sections if 2 <= item[0] <= max_depth]
    lines = [START, "## 目录", ""]
    for level, title, anchor, _ in entries:
        label = title.replace("[", r"\[").replace("]", r"\]")
        lines.append(f"{'  ' * (level - 2)}- [{label}](#{anchor})")
    lines.extend(["", END])
    position = next((item[3] for item in sections if item[0] == 2), len(document))
    return document[:position].rstrip() + "\n\n" + "\n".join(lines) + "\n\n" + document[position:].lstrip("\n")


def main():
    docs = Path(__file__).resolve().parents[1] / "docs"
    for path in sorted(docs.glob("*.md")):
        document = path.read_text(encoding="utf-8")
        rendered = with_document_toc(document, DEPTHS.get(path.name, 3))
        if rendered != document:
            newline = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
            path.write_text(rendered, encoding="utf-8", newline=newline)
        print(f"TOC checked: {path.name}")


if __name__ == "__main__":
    main()
