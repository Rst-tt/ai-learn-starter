# tools/libs · 随模板附带的依赖

为了做到「clone 下来不装 pip 也能用」，这里带了两份纯 Python 库：

| 库 | 版本 | 许可证 | 许可证文件 |
|---|---|---|---|
| pypdf | 7.2.0 | BSD-3-Clause | `pypdf-7.2.0.dist-info/licenses/LICENSE` |
| Pillow | 13.0.0 | MIT-CMU | `pillow-13.0.0.dist-info/LICENSE` |

- `books.py`、`pdfpages.py` 启动时会自动把 `tools/libs` 加进 `sys.path`，优先用这里的版本。
- 想用系统环境里的版本：`pip install -r requirements.txt`（有没有都行）。
- 升级依赖时替换这两个目录即可（`PIL` + `pillow-*.dist-info` + `pypdf` + `pypdf-*.dist-info`）。
- 许可证文件原样保留，请勿删除。
- 这些库与 ai-learn-starter 本身的 MIT 许可无关，各自遵循上表许可证。
