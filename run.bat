@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 没有找到 Python，请先安装 Python 3.10 及以上版本。
  pause
  exit /b 1
)

python -c "import fastapi, uvicorn, rapidocr_onnxruntime, multipart" >nul 2>nul
if errorlevel 1 (
  echo 首次运行，正在安装依赖...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络后重试，或手动执行：pip install -r requirements.txt
    pause
    exit /b 1
  )
)

python app.py
pause
