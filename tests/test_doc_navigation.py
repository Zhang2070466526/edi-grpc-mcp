"""Documentation navigation must survive regeneration and resolve to real headings."""

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from doc_navigation import BLOCK, DEPTHS, END, START, headings, with_document_toc  # noqa: E402


def test_toc_ignores_fenced_headings_and_handles_duplicate_titles():
    document = (
        "# Guide\n\n## 目录\n\n- Old link\n\n## 配置\n\n"
        "````text\n## Not a section\n```python\n### Still code\n````\n\n"
        "~~~text\n## Also code\n~~~\n\n### `field[]`\n\n## 配置\n"
    )
    rendered = with_document_toc(document)
    toc = BLOCK.search(rendered)[0]
    assert "Not a section" not in toc and "Still code" not in toc and "Also code" not in toc
    assert "(#配置)" in toc and "(#配置-1)" in toc and "(#field)" in toc
    assert "- Old link" not in rendered
    assert with_document_toc(rendered) == rendered
    assert "## Not a section" in rendered  # Code content is preserved.


def test_all_markdown_documents_have_current_clickable_tocs():
    docs = ROOT / "docs"
    for path in docs.glob("*.md"):
        document = path.read_text(encoding="utf-8")
        assert document.count(START) == document.count(END) == 1, path.name
        assert document == with_document_toc(document, DEPTHS.get(path.name, 3)), path.name
        toc = BLOCK.search(document)[0]
        targets = set(re.findall(r"\]\(#([^)]*)\)", toc))
        anchors = {item[2] for item in headings(document)}
        assert targets and targets <= anchors, (path.name, targets - anchors)
