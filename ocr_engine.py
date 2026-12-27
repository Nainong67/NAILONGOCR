"""OCR 引擎封装：优先 RapidOCR（ONNX 离线推理），兜底 pytesseract。"""

from __future__ import annotations

import io
import threading
import time
from typing import Any

import numpy as np
from PIL import Image, ImageOps

# 长边超过该值时先缩放再识别，显著提速；小图则适当放大提升召回
MAX_SIDE = 2200


class OcrError(RuntimeError):
    """OCR 引擎不可用或识别失败。"""


_lock = threading.Lock()
_state: dict[str, Any] = {"engine": None, "backend": None}


def _init_rapidocr() -> None:
    from rapidocr_onnxruntime import RapidOCR

    _state["engine"] = RapidOCR()
    _state["backend"] = "rapidocr"


def _init_tesseract() -> None:
    import pytesseract

    pytesseract.get_tesseract_version()
    langs = set(pytesseract.get_languages(config=""))
    lang = "chi_sim+eng" if "chi_sim" in langs else "eng"
    _state["engine"] = (pytesseract, lang)
    _state["backend"] = "tesseract"


def ensure_engine() -> str:
    """懒加载引擎，返回当前后端名称。"""
    if _state["engine"] is not None:
        return _state["backend"]
    with _lock:
        if _state["engine"] is not None:
            return _state["backend"]
        errors: list[str] = []
        for loader in (_init_rapidocr, _init_tesseract):
            try:
                loader()
                return _state["backend"]
            except Exception as exc:  # noqa: BLE001 - 依次尝试可用后端
                errors.append(f"{loader.__name__}: {exc}")
        raise OcrError("没有可用的 OCR 引擎，请先 pip install rapidocr-onnxruntime：" + " | ".join(errors))


def engine_info() -> dict[str, Any]:
    try:
        backend = ensure_engine()
        return {"ready": True, "backend": backend}
    except OcrError as exc:
        return {"ready": False, "backend": None, "error": str(exc)}


def _prepare(image_bytes: bytes) -> tuple[Image.Image, tuple[int, int], float]:
    """解码、纠正 EXIF 方向，并按需缩放。返回 (图像, 原尺寸, 缩放系数)。"""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise OcrError("无法解析图片，请确认文件是有效的 PNG/JPG/WEBP/BMP/TIFF/GIF 图片") from exc

    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    scale = 1.0
    longest, shortest = max(w, h), min(w, h)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
    elif shortest < 320:
        scale = min(2.0, 640 / max(shortest, 1))
    if abs(scale - 1.0) > 1e-3:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    return img, (w, h), scale


def _round_box(box: Any, scale: float, width: int, height: int) -> list[list[int]]:
    pts = []
    for x, y in box:
        pts.append([
            int(max(0, min(width, round(float(x) / scale)))),
            int(max(0, min(height, round(float(y) / scale)))),
        ])
    return pts


def recognize(image_bytes: bytes) -> dict[str, Any]:
    """识别单张图片，返回原始文本行与尺寸信息（坐标已还原到原图）。"""
    backend = ensure_engine()
    img, (width, height), scale = _prepare(image_bytes)

    started = time.perf_counter()
    items: list[dict[str, Any]] = []

    if backend == "rapidocr":
        arr = np.asarray(img)[:, :, ::-1]  # RGB -> BGR，RapidOCR 按 OpenCV 习惯读取
        with _lock:  # onnxruntime 会话线程安全，但限制并发避免 CPU 抢占
            result, _ = _state["engine"](arr)
        for entry in result or []:
            box, text, score = entry[0], str(entry[1]).strip(), float(entry[2])
            if text:
                items.append({"box": _round_box(box, scale, width, height), "text": text, "score": round(score, 4)})
    else:
        pytesseract, lang = _state["engine"]
        data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
        groups: dict[tuple[int, int, int], dict[str, Any]] = {}
        for i, text in enumerate(data["text"]):
            word = str(text).strip()
            conf = float(data["conf"][i])
            if not word or conf < 0:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            g = groups.get(key)
            if g is None:
                groups[key] = {"x0": x, "y0": y, "x1": x + w, "y1": y + h, "words": [word], "confs": [conf]}
            else:
                g["x0"], g["y0"] = min(g["x0"], x), min(g["y0"], y)
                g["x1"], g["y1"] = max(g["x1"], x + w), max(g["y1"], y + h)
                g["words"].append(word)
                g["confs"].append(conf)
        for g in groups.values():
            box = [[g["x0"], g["y0"]], [g["x1"], g["y0"]], [g["x1"], g["y1"]], [g["x0"], g["y1"]]]
            score = sum(g["confs"]) / len(g["confs"]) / 100
            items.append({
                "box": _round_box(box, scale, width, height),
                "text": " ".join(g["words"]),
                "score": round(score, 4),
            })

    elapsed_ms = round((time.perf_counter() - started) * 1000)

    # 阅读顺序初排：先上后下、同行从左到右，后续由 layout 模块做精确分组
    items.sort(key=lambda it: (min(p[1] for p in it["box"]), min(p[0] for p in it["box"])))
    for idx, it in enumerate(items):
        it["id"] = idx

    return {
        "width": width,
        "height": height,
        "backend": backend,
        "elapsed_ms": elapsed_ms,
        "lines": items,
    }
