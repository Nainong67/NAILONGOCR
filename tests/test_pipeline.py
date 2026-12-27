# -*- coding: utf-8 -*-
"""端到端冒烟测试：OCR → 版面分析 → 多格式导出。

运行：python tests/test_pipeline.py
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import exporter  # noqa: E402
import layout  # noqa: E402
import ocr_engine  # noqa: E402


def test_single_column() -> None:
    data = (ROOT / "samples" / "demo.png").read_bytes()
    raw = ocr_engine.recognize(data)
    assert raw["lines"], "应识别到文本行"
    result = layout.analyze(raw["lines"], raw["width"], raw["height"], "auto")
    texts = [b["text"] for b in result["blocks"]]
    print(f"[单栏] {len(raw['lines'])} 行 → {len(texts)} 段，耗时 {raw['elapsed_ms']}ms")
    for t in texts:
        print("   |", t[:60])
    assert len(texts) >= 3, "单栏样例应拆出标题、正文与页脚等多个段落"
    assert any("离线" in t for t in texts)
    assert any("导出的格式" in t for t in texts), "正文段落不应丢失"

    # 逐行模式：每行独立成段
    line_mode = layout.analyze(raw["lines"], raw["width"], raw["height"], "line")
    assert len(line_mode["blocks"]) == len(raw["lines"])

    # 六种格式导出
    opts = exporter.normalize_options({"title": "测试文档", "columns": 2, "theme": "eye", "indent": True})
    confs = [b["score"] for b in result["blocks"]]
    for fmt in exporter.FORMATS:
        blob, fname, mime = exporter.export_document(fmt, texts, opts, {"source": "demo.png", "confidences": confs})
        assert blob and fname.endswith("." + fmt) and mime
        if fmt == "json":
            payload = json.loads(blob)
            assert payload["paragraphs"] == texts and payload["paragraph_count"] == len(texts)
        elif fmt == "html":
            page = blob.decode("utf-8")
            assert "测试文档" in page and "column-count: 2" in page
            assert "http" not in page.split("<body>")[0], "导出的 HTML 不应引用任何外部资源"
        elif fmt == "docx":
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                assert zf.testzip() is None
                xml = zf.read("word/document.xml").decode("utf-8")
                assert "测试文档" in xml and texts[-1] in xml
        elif fmt == "csv":
            assert blob.startswith(b"\xef\xbb\xbf") and "段落内容" in blob.decode("utf-8-sig")
        else:
            assert texts[0] in blob.decode("utf-8")
    print("[导出] TXT / MD / HTML / JSON / CSV / DOCX 全部通过")


def test_two_column() -> None:
    data = (ROOT / "samples" / "demo-two-column.png").read_bytes()
    raw = ocr_engine.recognize(data)
    result = layout.analyze(raw["lines"], raw["width"], raw["height"], "auto")
    texts = [b["text"] for b in result["blocks"]]
    print(f"[双栏] {len(raw['lines'])} 行 → {len(texts)} 段")
    for t in texts:
        print("   |", t[:60])
    assert len(texts) == 5, "双栏样例应为 1 个标题 + 左右各 2 段"
    assert "第一栏第一段" in texts[1] and "第一栏第二段" in texts[2]
    assert "第二栏第一段" in texts[3] and "第二栏第二段" in texts[4]
    assert texts[1].endswith("堆叠。") and texts[2].startswith("第一栏第二段"), "同一栏内段落应完整且顺序正确"
    assert "第二栏" not in texts[1] and "第一栏" not in texts[3], "左右两栏不应串行"


def main() -> None:
    info = ocr_engine.engine_info()
    assert info["ready"], f"OCR 引擎不可用：{info.get('error')}"
    print("引擎:", info["backend"])
    test_single_column()
    test_two_column()
    print("\nALL PASSED")


if __name__ == "__main__":
    main()
