"""奶龙 OCR 识别（NAILONGOCR）后端：本地离线 OCR、版面还原与多格式导出。

启动：python app.py   （默认 http://127.0.0.1:8000，仅监听本机）
"""

from __future__ import annotations

import os
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import exporter
import layout
import ocr_engine

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"

ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 20

app = FastAPI(
    title="奶龙 OCR 识别",
    description="本地离线 OCR 识别、版面还原与排版导出服务",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


# ---------- 页面 ----------

@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    if not INDEX_FILE.exists():
        raise HTTPException(status_code=500, detail="缺少 index.html")
    return FileResponse(INDEX_FILE, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(status_code=204)


# ---------- 状态 ----------

@app.get("/api/health")
async def health() -> dict[str, Any]:
    info = await run_in_threadpool(ocr_engine.engine_info)
    return {
        **info,
        "formats": list(exporter.FORMATS),
        "version": app.version,
        "offline": True,
    }


# ---------- OCR 识别 ----------

def _paginate(name: str, data: bytes, mode: str) -> dict[str, Any]:
    raw = ocr_engine.recognize(data)
    analyzed = layout.analyze(raw["lines"], raw["width"], raw["height"], mode)
    scores = [b["score"] for b in analyzed["blocks"] if b.get("score") is not None]
    return {
        "name": name,
        "width": raw["width"],
        "height": raw["height"],
        "backend": raw["backend"],
        "elapsed_ms": raw["elapsed_ms"],
        "lines": raw["lines"],
        "blocks": analyzed["blocks"],
        "paragraphs": analyzed["paragraphs"],
        "line_count": analyzed["line_count"],
        "block_count": len(analyzed["blocks"]),
        "avg_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
    }


def _check_upload(file: UploadFile, data: bytes) -> str:
    name = file.filename or "image"
    ext = Path(name).suffix.lower()
    if ext and ext not in ALLOWED_EXT:
        raise HTTPException(status_code=415, detail=f"不支持的图片格式：{ext}（支持 PNG/JPG/WEBP/BMP/TIFF/GIF）")
    if not data:
        raise HTTPException(status_code=400, detail=f"{name} 是空文件")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"{name} 超过 20MB 大小限制")
    return name


@app.post("/api/ocr")
async def ocr(
    files: list[UploadFile] = File(...),
    mode: str = Form("auto"),
) -> dict[str, Any]:
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"单次最多上传 {MAX_FILES} 张图片")
    if mode not in ("auto", "single", "line"):
        raise HTTPException(status_code=400, detail="mode 仅支持 auto / single / line")

    ready = await run_in_threadpool(ocr_engine.engine_info)
    if not ready["ready"]:
        raise HTTPException(status_code=503, detail=ready.get("error") or "OCR 引擎未就绪")

    pages: list[dict[str, Any]] = []
    started = time.perf_counter()
    for file in files:
        data = await file.read()
        name = _check_upload(file, data)
        try:
            pages.append(await run_in_threadpool(_paginate, name, data, mode))
        except ocr_engine.OcrError as exc:
            raise HTTPException(status_code=422, detail=f"{name}：{exc}") from exc
    return {
        "pages": pages,
        "count": len(pages),
        "total_ms": round((time.perf_counter() - started) * 1000),
    }


# ---------- 版面重排 ----------

class LayoutRequest(BaseModel):
    lines: list[dict[str, Any]] = Field(default_factory=list)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    mode: str = "auto"


@app.post("/api/layout")
async def relayout(req: LayoutRequest) -> dict[str, Any]:
    if req.mode not in ("auto", "single", "line"):
        raise HTTPException(status_code=400, detail="mode 仅支持 auto / single / line")
    analyzed = layout.analyze(req.lines, req.width, req.height, req.mode)
    scores = [b["score"] for b in analyzed["blocks"] if b.get("score") is not None]
    return {
        "blocks": analyzed["blocks"],
        "paragraphs": analyzed["paragraphs"],
        "line_count": analyzed["line_count"],
        "block_count": len(analyzed["blocks"]),
        "avg_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
    }


# ---------- 导出 ----------

class ExportRequest(BaseModel):
    format: str = "txt"
    paragraphs: list[str] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)
    meta: dict[str, Any] = Field(default_factory=dict)


@app.post("/api/export")
async def export_doc(req: ExportRequest) -> Response:
    if req.format.lower() not in exporter.FORMATS:
        raise HTTPException(status_code=400, detail=f"不支持的导出格式：{req.format}")
    meta = {k: v for k, v in req.meta.items() if k in ("source", "confidences")}
    try:
        data, filename, media_type = exporter.export_document(req.format, req.paragraphs, req.options, meta)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=500, content={"detail": f"导出失败：{exc}"})
    headers = {
        "Content-Disposition": f"attachment; filename=\"nailong-ocr.{req.format.lower()}\"; filename*=UTF-8''{quote(filename)}",
        "X-Filename": quote(filename),
        "Cache-Control": "no-store",
    }
    return Response(content=data, media_type=media_type, headers=headers)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Any, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def _open_browser(url: str) -> None:
    time.sleep(1.2)
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def main() -> None:
    host = os.environ.get("OCR_HOST", "127.0.0.1")
    port = int(os.environ.get("OCR_PORT", "8000"))
    url = f"http://{host}:{port}"
    print(f"\n  奶龙 OCR 识别 已启动：{url}\n  仅监听本机，全程离线识别，Ctrl+C 退出\n")
    if not os.environ.get("OCR_NO_BROWSER"):
        threading.Thread(target=_open_browser, args=(url,), daemon=True).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
