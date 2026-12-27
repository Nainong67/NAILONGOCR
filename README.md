# 奶龙 OCR 识别（NAILONGOCR）

> 离线图文识别与排版工作台：上传图片即可识别中英文文字，自动还原段落与双栏版面，在线调整排版并导出多种格式。

Python 3.10+ · FastAPI · RapidOCR (ONNX) · 单文件前端 · 完全离线 · MIT License

![编辑界面](docs/screenshot-editor.png)

![排版预览](docs/screenshot-preview.png)

## 特性

- **完全离线**：OCR 模型随 `rapidocr-onnxruntime` 一起安装在本地，前端为单个 `index.html`，无 CDN、无外链字体、无统计脚本、无云端 API；图片只发送到本机 `127.0.0.1`。
- **快速识别**：ONNX Runtime 本机 CPU 推理，支持中英文混排；超过 2200px 的长图自动缩放提速。
- **多种上传方式**：点击选择、拖拽到窗口、`Ctrl + V` 粘贴截图，支持批量图片。
- **版面还原**：按行分组 → 识别双栏/单栏 → 依据行距、首行缩进、字号变化切分段落；可切换「自动分栏 / 单栏直排 / 逐行保留」并一键重新分析。
- **原图标注**：识别结果以段落框叠加在原图上，悬停高亮，点击段落框自动定位并选中右侧对应文字。
- **文本校对**：右侧可直接编辑识别结果，实时统计字数、段落数与平均置信度。
- **在线排版**：字体（黑体 / 宋体 / 楷体 / 等宽）、字号、行高、字距、段距、对齐、首行缩进、页宽、单栏 / 双栏、4 套纸张主题，改动即时预览，参数自动记在浏览器本地。
- **多格式导出**：TXT、Markdown、HTML（带完整排版样式）、Word（DOCX）、JSON、CSV；支持合并全部页面导出、一键复制全文、打印 / 另存为 PDF。

## 快速开始

```bash
# 1. 获取代码
git clone https://github.com/Nainong67/NAILONGOCR.git
cd NAILONGOCR

# 2. 安装依赖（国内网络可加 -i https://pypi.tuna.tsinghua.edu.cn/simple）
pip install -r requirements.txt

# 3. 启动（默认 http://127.0.0.1:8000，自动打开浏览器）
python app.py
```

Windows 也可以直接双击 `run.bat`，首次运行会自动安装依赖。

启动后打开 <http://127.0.0.1:8000>，把 `samples/demo.png` 拖进窗口即可体验。

可选环境变量：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `OCR_HOST` | 监听地址 | `127.0.0.1` |
| `OCR_PORT` | 监听端口 | `8000` |
| `OCR_NO_BROWSER` | 设为 `1` 时启动后不自动打开浏览器 | 未设置 |

## 使用流程

1. **上传**：点击「上传图片」、拖拽图片到窗口，或直接 `Ctrl + V` 粘贴截图；可一次选择多张。
2. **识别**：后端按队列逐页识别，左侧显示每页状态与耗时，中间实时展示原图与段落框。
3. **校对**：点击段落框可定位到右侧编辑器中对应的段落，直接修改文字；段落之间用空行分隔。
4. **排版**：切到「排版样式」，调整标题、字体、字号、行高、字距、段距、对齐、首行缩进、页宽、分栏和纸张主题，中间实时预览。
5. **导出**：底部选择格式导出当前页，或勾选「合并全部页面导出」导出整份文档；「打印 / PDF」会按当前排版生成打印页面。

快捷键：`Ctrl + O` 选择图片，`Ctrl + V` 粘贴截图，`Ctrl + P` 打印 / 存 PDF；原图上双击切换适应窗口 / 100%。

## 导出格式

| 格式 | 说明 |
| --- | --- |
| HTML | 独立单文件，内联排版样式，可直接分享或打印为 PDF |
| TXT | 纯文本，段落间空一行 |
| Markdown | 带标题与导出时间说明 |
| Word (`.docx`) | 纯标准库生成，保留字体、字号、行距、首行缩进与对齐 |
| JSON | 标题、段落数组、纯文本、统计信息与置信度元数据 |
| CSV | 每段一行：序号、内容、字数、平均置信度（含 BOM，Excel 直接打开不乱码） |

## 项目结构

```text
NAILONGOCR/
├─ app.py              # FastAPI 服务：页面托管、OCR、版面重排、导出接口（仅监听本机）
├─ ocr_engine.py       # OCR 引擎封装：RapidOCR 优先，pytesseract 兜底；图片预处理与坐标还原
├─ layout.py           # 版面分析：行合并、双栏识别、段落切分、阅读顺序、中英文断行拼接
├─ exporter.py         # 多格式导出与排版参数规范化
├─ index.html          # 单文件前端（内联 CSS / JS / SVG 图标，零外部请求）
├─ requirements.txt
├─ run.bat             # Windows 一键启动
├─ samples/            # 演示图片（单栏 + 双栏）
├─ tests/test_pipeline.py
└─ docs/               # README 截图
```

## 接口说明

服务只在本机回环地址提供以下接口，不访问任何外部服务。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 引擎状态、可用后端与导出格式 |
| `POST` | `/api/ocr` | `multipart/form-data`：`files`（可多个图片）+ `mode`（`auto`/`single`/`line`），返回尺寸、原始文本行、段落块与耗时 |
| `POST` | `/api/layout` | JSON：`lines`、`width`、`height`、`mode`，对已有文本行按新模式重新分析版面 |
| `POST` | `/api/export` | JSON：`format`、`paragraphs`、`options`、`meta`，返回文件流 |

## 离线说明

- OCR 模型文件在安装 `rapidocr-onnxruntime` 时就已经落盘，运行时不会下载模型。
- 前端不引用任何 CDN、在线字体或远程图片，图标为内联 SVG，favicon 为 data URI。
- 只有在「安装依赖」这一步需要网络（或使用内网镜像 / 离线 wheel 包）；运行与识别全过程不需要联网。
- 纯前端离线使用（无需后端时）：在「排版样式」里设置好后导出 HTML，得到的文件本身也是零外链的独立页面。

## 测试

```bash
python tests/test_pipeline.py
```

脚本会对 `samples/` 中的单栏、双栏图片执行 OCR、版面分析与 6 种格式导出，并校验关键结果。

## 常见问题

- **识别引擎不可用**：确认已安装 `rapidocr-onnxruntime`；顶部状态徽标会显示具体原因。
- **首次识别略慢**：首次调用需要加载 ONNX 模型（约 1 秒），之后单页通常 1–2 秒。
- **端口被占用**：设置环境变量 `OCR_PORT=8010` 后重新启动。
- **备用引擎**：本机装有 Tesseract 且 `pip install pytesseract` 后，RapidOCR 不可用时会自动降级到 Tesseract。

## License

[MIT](LICENSE)
