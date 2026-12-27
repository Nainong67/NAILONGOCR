"""版面分析：把 OCR 文本行还原成「栏 → 段落 → 行」的阅读顺序。"""

from __future__ import annotations

import statistics
from typing import Any


def _bounds(box: list[list[int]]) -> tuple[int, int, int, int]:
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _is_ascii_word(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch in ")]}.,;:!?%$\"'")


def join_text(a: str, b: str) -> str:
    """拼接被换行拆开的文本，自动处理中英文之间的空格与英文连字符。"""
    a, b = a.rstrip(), b.lstrip()
    if not a:
        return b
    if not b:
        return a
    if (
        a.endswith("-")
        and len(a) > 1
        and a[-2].isascii()
        and a[-2].isalpha()
        and b[0].isascii()
        and b[0].islower()
    ):
        return a[:-1] + b
    if _is_ascii_word(a[-1]) or _is_ascii_word(b[0]):
        return a + " " + b
    return a + b


def group_lines(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把同一水平行的文本片段合并成行。"""
    boxes = []
    for it in items:
        x0, y0, x1, y1 = _bounds(it["box"])
        boxes.append({**it, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "cy": (y0 + y1) / 2, "h": max(1, y1 - y0)})
    boxes.sort(key=lambda b: (b["cy"], b["x0"]))

    lines: list[dict[str, Any]] = []
    for it in boxes:
        target = None
        for ln in lines[-8:]:
            overlap = min(ln["y1"], it["y1"]) - max(ln["y0"], it["y0"])
            if overlap <= 0.45 * min(ln["h"], it["h"]):
                continue
            # 只有水平方向相邻（间距不超过约两个字高）才视为同一行，避免把双栏的同一行拼在一起
            h_gap = max(it["x0"] - ln["x1"], ln["x0"] - it["x1"])
            if h_gap <= 2.0 * max(ln["h"], it["h"]):
                target = ln
                break
        if target is None:
            lines.append({"items": [it], "x0": it["x0"], "y0": it["y0"], "x1": it["x1"], "y1": it["y1"], "h": it["h"]})
        else:
            target["items"].append(it)
            target["x0"] = min(target["x0"], it["x0"])
            target["y0"] = min(target["y0"], it["y0"])
            target["x1"] = max(target["x1"], it["x1"])
            target["y1"] = max(target["y1"], it["y1"])
            target["h"] = max(target["h"], it["h"])

    for ln in lines:
        ln["items"].sort(key=lambda it: it["x0"])
        text = ""
        prev_x1 = None
        for it in ln["items"]:
            if prev_x1 is not None:
                gap = it["x0"] - prev_x1
                if gap > 0.4 * ln["h"] or _is_ascii_word(text[-1:]) or _is_ascii_word(it["text"][:1]):
                    text = text.rstrip() + " "
            text += it["text"]
            prev_x1 = it["x1"]
        ln["text"] = text.strip()
        ln["box"] = [[ln["x0"], ln["y0"]], [ln["x1"], ln["y0"]], [ln["x1"], ln["y1"]], [ln["x0"], ln["y1"]]]
        scores = [it["score"] for it in ln["items"] if it.get("score") is not None]
        ln["score"] = round(sum(scores) / len(scores), 4) if scores else 0.0
        del ln["items"]

    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    return lines


def split_columns(lines: list[dict[str, Any]], width: int, mode: str = "auto") -> list[list[dict[str, Any]]]:
    """识别单栏 / 双栏版面，返回按阅读顺序排列的栏列表。"""
    if mode != "auto" or len(lines) < 6:
        return [lines]

    med_h = statistics.median(l["h"] for l in lines)
    all_x0 = min(l["x0"] for l in lines)
    all_x1 = max(l["x1"] for l in lines)
    if all_x1 - all_x0 < 0.55 * width:
        return [lines]

    # 在所有候选分割位置里，找「横跨分割线的行最少、栏间留白最宽」的位置
    edges = sorted({l["x0"] for l in lines} | {l["x1"] for l in lines})
    best: tuple[int, int, int, int] | None = None  # (cross, gutter, gutter_left, gutter_right)
    for a, b in zip(edges, edges[1:]):
        c = (a + b) / 2
        if not (0.25 * width <= c <= 0.75 * width):
            continue
        left = [l for l in lines if l["x1"] <= c]
        right = [l for l in lines if l["x0"] >= c]
        if len(left) < 2 or len(right) < 2:
            continue
        cross = len(lines) - len(left) - len(right)
        left_w = max(l["x1"] for l in left) - min(l["x0"] for l in left)
        right_w = max(l["x1"] for l in right) - min(l["x0"] for l in right)
        if left_w < 0.2 * width or right_w < 0.2 * width:
            continue
        gutter_left = max(l["x1"] for l in left)
        gutter_right = min(l["x0"] for l in right)
        gutter = gutter_right - gutter_left
        if gutter <= 0 or gutter < 0.035 * width or gutter < 0.9 * med_h:
            continue
        key = (cross, -gutter, gutter_left, gutter_right)
        if best is None or key < best:
            best = key
    if best is None:
        return [lines]

    cross_count, neg_gutter, gutter_left, gutter_right = best
    if cross_count > max(1, int(0.2 * len(lines))):
        return [lines]

    left = [l for l in lines if l["x1"] <= gutter_left + 2]
    right = [l for l in lines if l["x0"] >= gutter_right - 2]
    crossing = [l for l in lines if l not in left and l not in right]
    if len(left) < 2 or len(right) < 2 or len(left) + len(right) < 0.65 * len(lines):
        return [lines]

    top = min(l["y0"] for l in left + right)
    bottom = max(l["y1"] for l in left + right)
    header: list[dict[str, Any]] = []
    footer: list[dict[str, Any]] = []
    for l in crossing:
        if l["y1"] <= top + med_h:
            header.append(l)
        elif l["y0"] >= bottom - med_h:
            footer.append(l)
        elif (l["x0"] + l["x1"]) / 2 < (gutter_left + gutter_right) / 2:
            left.append(l)
        else:
            right.append(l)

    columns = [sorted(g, key=lambda l: (l["y0"], l["x0"])) for g in (header, left, right, footer) if g]
    return columns


def _group_paragraphs(lines: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """在单栏内按行距与首行缩进切分段落。"""
    ordered = sorted(lines, key=lambda l: (l["y0"], l["x0"]))
    if not ordered:
        return []

    heights = [l["h"] for l in ordered]
    med_h = statistics.median(heights)
    group_left = min(l["x0"] for l in ordered)
    group_right = max(l["x1"] for l in ordered)

    # 以「常规行间距」为基线判断段间距：明显大于普通行距才切段
    gaps = [cur["y0"] - prev["y1"] for prev, cur in zip(ordered, ordered[1:])]
    small_gaps = [g for g in gaps if 0 <= g <= med_h * 1.2]
    base_gap = statistics.median(small_gaps) if small_gaps else 0.3 * med_h
    gap_limit = max(base_gap * 1.45, base_gap + 0.35 * med_h, 5)
    col_width = max(1, group_right - group_left)

    paragraphs: list[list[dict[str, Any]]] = [[ordered[0]]]
    for prev, cur in zip(ordered, ordered[1:]):
        gap = cur["y0"] - prev["y1"]
        new_para = False
        if gap > gap_limit:
            new_para = True
        elif abs(cur["h"] - prev["h"]) > 0.35 * prev["h"]:
            new_para = True
        elif cur["x0"] - group_left > 1.2 * med_h and (prev["x1"] - group_left) >= 0.72 * col_width:
            # 首行缩进：仅当上一行是排满的正文行时才切段，避免把居中标题切碎
            new_para = True
        if new_para:
            paragraphs.append([cur])
        else:
            paragraphs[-1].append(cur)
    return paragraphs


def analyze(
    raw_lines: list[dict[str, Any]],
    width: int,
    height: int,
    mode: str = "auto",
) -> dict[str, Any]:
    """输出结构化结果：blocks（段落块）+ lines（还原后的行）+ 纯文本段落。"""
    lines = group_lines(raw_lines)
    blocks: list[dict[str, Any]] = []

    if mode == "line":
        groups = [[l] for l in lines]
    else:
        groups = []
        for col_lines in split_columns(lines, width, mode if mode in ("auto", "single") else "auto"):
            groups.extend(_group_paragraphs(col_lines))

    for idx, para in enumerate(groups):
        if not para:
            continue
        if mode == "line":
            text = para[0]["text"]
        else:
            text = ""
            for l in para:
                text = join_text(text, l["text"])
        x0 = min(l["x0"] for l in para)
        y0 = min(l["y0"] for l in para)
        x1 = max(l["x1"] for l in para)
        y1 = max(l["y1"] for l in para)
        scores = [l["score"] for l in para if l.get("score") is not None]
        blocks.append({
            "id": idx,
            "text": text,
            "bbox": [x0, y0, x1, y1],
            "box": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "score": round(sum(scores) / len(scores), 4) if scores else 0.0,
            "line_count": len(para),
            "lines": [
                {"text": l["text"], "score": l["score"], "box": l["box"], "bbox": [l["x0"], l["y0"], l["x1"], l["y1"]]}
                for l in para
            ],
        })

    return {
        "width": width,
        "height": height,
        "blocks": blocks,
        "paragraphs": [b["text"] for b in blocks],
        "line_count": len(lines),
    }
