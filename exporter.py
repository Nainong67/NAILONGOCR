"""多格式导出：TXT / Markdown / HTML（带排版）/ JSON / CSV / DOCX。"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from datetime import datetime
from typing import Any

FONT_STACKS = {
    "sans": '"Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", system-ui, sans-serif',
    "serif": '"Songti SC", "SimSun", "Noto Serif CJK SC", Georgia, serif',
    "kai": '"KaiTi", "STKaiti", "Kaiti SC", "Noto Serif CJK SC", serif',
    "mono": '"JetBrains Mono", Consolas, "Courier New", "Microsoft YaHei", monospace',
}

DOCX_FONTS = {"sans": "Microsoft YaHei", "serif": "SimSun", "kai": "KaiTi", "mono": "Consolas"}

THEMES = {
    "paper": {"bg": "#ece8dd", "page": "#fffdf7", "text": "#23201a", "muted": "#8a8375", "rule": "#e3ddcf"},
    "white": {"bg": "#f1f3f6", "page": "#ffffff", "text": "#16181d", "muted": "#8b919c", "rule": "#e6e8ec"},
    "eye": {"bg": "#d9e5d3", "page": "#eef4e8", "text": "#1f2b1d", "muted": "#6f7f6a", "rule": "#d3e0cb"},
    "night": {"bg": "#0d0f13", "page": "#171a20", "text": "#e7e4dd", "muted": "#8d939d", "rule": "#272b33"},
}

FORMATS = ("txt", "md", "html", "json", "csv", "docx")

MEDIA_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

DEFAULT_OPTIONS: dict[str, Any] = {
    "title": "奶龙 OCR 识别结果",
    "font": "sans",
    "fontSize": 16,
    "lineHeight": 1.8,
    "letterSpacing": 0,
    "paraSpacing": 0.9,
    "maxWidth": 760,
    "columns": 1,
    "align": "justify",
    "indent": True,
    "theme": "paper",
}


def _num(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def normalize_options(options: dict[str, Any] | None) -> dict[str, Any]:
    opts = dict(DEFAULT_OPTIONS)
    if isinstance(options, dict):
        opts.update({k: v for k, v in options.items() if v is not None})
    opts["title"] = str(opts.get("title") or DEFAULT_OPTIONS["title"]).strip()[:120] or DEFAULT_OPTIONS["title"]
    opts["font"] = opts["font"] if opts["font"] in FONT_STACKS else "sans"
    opts["theme"] = opts["theme"] if opts["theme"] in THEMES else "paper"
    opts["align"] = opts["align"] if opts["align"] in ("left", "justify", "center") else "justify"
    opts["fontSize"] = int(_num(opts.get("fontSize"), 16, 10, 48))
    opts["lineHeight"] = round(_num(opts.get("lineHeight"), 1.8, 1.0, 3.5), 2)
    opts["letterSpacing"] = round(_num(opts.get("letterSpacing"), 0, -1, 8), 2)
    opts["paraSpacing"] = round(_num(opts.get("paraSpacing"), 0.9, 0, 4), 2)
    opts["maxWidth"] = int(_num(opts.get("maxWidth"), 760, 420, 1400))
    opts["columns"] = 2 if int(_num(opts.get("columns"), 1, 1, 2)) == 2 else 1
    opts["indent"] = bool(opts.get("indent", True))
    return opts


def clean_paragraphs(paragraphs: list[str] | str | None) -> list[str]:
    if isinstance(paragraphs, str):
        paragraphs = paragraphs.splitlines()
    result: list[str] = []
    for para in paragraphs or []:
        text = str(para).replace("\r\n", "\n").replace("\r", "\n").strip()
        if text:
            result.append(text)
    return result


def _slug(title: str) -> str:
    base = re.sub(r"[\\/:*?\"<>|\s]+", "-", title).strip("-.")
    return base[:40] or "nailong-ocr"


def export_txt(paragraphs: list[str], _opts: dict[str, Any]) -> bytes:
    return ("\n\n".join(paragraphs) + "\n").encode("utf-8")


def export_md(paragraphs: list[str], opts: dict[str, Any]) -> bytes:
    body = "\n\n".join(paragraphs)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    content = f"# {opts['title']}\n\n> 由 奶龙 OCR 识别（NAILONGOCR）整理 · {stamp}\n\n{body}\n"
    return content.encode("utf-8")


def export_json(paragraphs: list[str], opts: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    payload = {
        "title": opts["title"],
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "paragraph_count": len(paragraphs),
        "char_count": sum(len(p) for p in paragraphs),
        "paragraphs": paragraphs,
        "text": "\n\n".join(paragraphs),
    }
    if meta:
        payload["meta"] = meta
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def export_csv(paragraphs: list[str], _opts: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    confidences = (meta or {}).get("confidences") or []
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["序号", "段落内容", "字数", "平均置信度"])
    for i, para in enumerate(paragraphs, 1):
        conf = confidences[i - 1] if i - 1 < len(confidences) else ""
        writer.writerow([i, para, len(para), conf])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_html(paragraphs: list[str], opts: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    theme = THEMES[opts["theme"]]
    font_stack = FONT_STACKS[opts["font"]]
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    char_count = sum(len(p) for p in paragraphs)
    source = (meta or {}).get("source") or ""
    meta_bits = [f"{len(paragraphs)} 段", f"{char_count} 字", f"导出于 {stamp}"]
    if source:
        meta_bits.insert(0, source)

    indent_rule = "text-indent: 2em;" if opts["indent"] else "text-indent: 0;"
    body_html = "\n".join(f"      <p>{html.escape(p)}</p>" for p in paragraphs) or "      <p class=\"empty\">（暂无内容）</p>"

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(opts['title'])}</title>
<style>
  :root {{
    --bg: {theme['bg']};
    --page: {theme['page']};
    --text: {theme['text']};
    --muted: {theme['muted']};
    --rule: {theme['rule']};
    --font: {font_stack};
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; }}
  body {{
    background: var(--bg);
    color: var(--text);
    font-family: var(--font);
    -webkit-font-smoothing: antialiased;
    padding: 40px 18px 64px;
  }}
  .page {{
    max-width: {opts['maxWidth']}px;
    margin: 0 auto;
    background: var(--page);
    border-radius: 10px;
    box-shadow: 0 18px 48px rgba(15, 18, 24, .12), 0 2px 6px rgba(15, 18, 24, .06);
    padding: 56px 60px 64px;
  }}
  header {{ border-bottom: 1px solid var(--rule); padding-bottom: 18px; margin-bottom: 30px; }}
  h1 {{
    font-size: {round(opts['fontSize'] * 1.75)}px;
    line-height: 1.35;
    margin: 0 0 10px;
    font-weight: 700;
    letter-spacing: .02em;
  }}
  .meta {{ color: var(--muted); font-size: 13px; letter-spacing: .02em; }}
  article {{
    font-size: {opts['fontSize']}px;
    line-height: {opts['lineHeight']};
    letter-spacing: {opts['letterSpacing']}px;
    text-align: {opts['align']};
    {'column-count: ' + str(opts['columns']) + '; column-gap: 2.6em; column-rule: 1px solid var(--rule);' if opts['columns'] == 2 else ''}
    overflow-wrap: break-word;
  }}
  article p {{ margin: 0 0 {opts['paraSpacing']}em; {indent_rule} break-inside: avoid; white-space: pre-wrap; }}
  article p.empty {{ color: var(--muted); text-align: center; }}
  @media (max-width: 720px) {{
    body {{ padding: 18px 10px 40px; }}
    .page {{ padding: 30px 22px 40px; }}
    article {{ column-count: 1; }}
  }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .page {{ box-shadow: none; border-radius: 0; max-width: none; padding: 0; background: #fff; color: #111; }}
  }}
</style>
</head>
<body>
  <main class="page">
    <header>
      <h1>{html.escape(opts['title'])}</h1>
      <div class="meta">{html.escape(' · '.join(meta_bits))}</div>
    </header>
    <article>
{body_html}
    </article>
  </main>
</body>
</html>
"""
    return doc.encode("utf-8")


def _xml_escape(text: str) -> str:
    return html.escape(text, quote=False).replace("\r", "")


def _docx_paragraph(text: str, *, size: int, bold: bool = False, spacing_after: int = 160, line: int = 360,
                    first_line: int = 0, align: str = "both", font: str = "Microsoft YaHei") -> str:
    runs = []
    parts = text.split("\n")
    for i, part in enumerate(parts):
        if i:
            runs.append("<w:r><w:br/></w:r>")
        runs.append(
            f'<w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
            f'{"<w:b/>" if bold else ""}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{_xml_escape(part)}</w:t></w:r>'
        )
    indent_xml = f'<w:ind w:firstLine="{first_line}"/>' if first_line else ""
    return (
        f'<w:p><w:pPr><w:spacing w:after="{spacing_after}" w:line="{line}" w:lineRule="auto"/>'
        f'{indent_xml}<w:jc w:val="{align}"/></w:pPr>{"".join(runs)}</w:p>'
    )


def export_docx(paragraphs: list[str], opts: dict[str, Any]) -> bytes:
    font = DOCX_FONTS[opts["font"]]
    half_points = int(opts["fontSize"] * 1.5)  # 1pt = 2 half-points，网页 px 近似换算
    line_twips = int(240 * opts["lineHeight"])
    after = int(opts["paraSpacing"] * 240)
    first_line = 480 if opts["indent"] else 0
    align_map = {"left": "left", "center": "center", "justify": "both"}
    body = [_docx_paragraph(opts["title"], size=int(half_points * 1.6), bold=True, spacing_after=200, line=300,
                            align="left", font=font)]
    for para in paragraphs:
        body.append(_docx_paragraph(para, size=half_points, spacing_after=after, line=line_twips,
                                    first_line=first_line, align=align_map[opts["align"]], font=font))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body)}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="851" w:footer="992" w:gutter="0"/>'
        "</w:sectPr></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)
    return buf.getvalue()


def export_document(
    fmt: str,
    paragraphs: list[str] | str | None,
    options: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
) -> tuple[bytes, str, str]:
    """按格式导出，返回 (内容字节, 文件名, MIME 类型)。"""
    fmt = (fmt or "txt").lower()
    if fmt not in FORMATS:
        raise ValueError(f"不支持的导出格式：{fmt}")
    opts = normalize_options(options)
    paras = clean_paragraphs(paragraphs)

    if fmt == "txt":
        data = export_txt(paras, opts)
    elif fmt == "md":
        data = export_md(paras, opts)
    elif fmt == "json":
        data = export_json(paras, opts, meta)
    elif fmt == "csv":
        data = export_csv(paras, opts, meta)
    elif fmt == "html":
        data = export_html(paras, opts, meta)
    else:
        data = export_docx(paras, opts)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"{_slug(opts['title'])}-{stamp}.{fmt}"
    return data, filename, MEDIA_TYPES[fmt]
