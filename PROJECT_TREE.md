# TabForge 项目目录

从 [README](README.md) 查看运行方法，从 [架构说明](docs/architecture.md) 了解模块之间的数据流。下图省略 Git 元数据和临时缓存。

```text
TabForge/
├── start.ps1                  Windows 开发环境启动脚本
├── src/tabforge/              Python 桌面程序（模块分工见下表）
├── web/
│   ├── preview.html           谱面预览入口
│   ├── score-editor.js        谱面编辑
│   ├── review-score.js        谱面核对
│   ├── workbench.css          工作区样式
│   ├── icons/                 界面图标
│   └── export.cjs             alphaTab 导出脚本
├── scripts/package_windows.py Windows 便携版构建
├── packaging/
│   ├── Launcher.cs            Windows 启动器
│   └── boot.py                便携版 Python 启动入口
├── docs/
│   ├── architecture.md        架构说明
│   ├── technique_notation.md  技巧记号
│   └── third-party.md         第三方依赖说明
├── pyproject.toml             Python 项目配置
├── requirements-lock.txt      Python 依赖版本
├── package.json               Node.js 项目配置
├── package-lock.json          Node.js 依赖版本
├── .gitignore                 Git 忽略规则
├── README.md                  使用与开发指南
└── PROJECT_TREE.md            本目录
```

## 按任务查找源码

下表中的文件都位于 [src/tabforge](src/tabforge/)。

| 任务 | 相关文件 |
| --- | --- |
| 查看程序入口和界面 | [main.py](src/tabforge/main.py)、theme.py、__init__.py |
| 处理 PDF 和视频 | pdf_input.py、video.py、scroll.py、cursor.py、overlap.py |
| 定位谱线与识别品位 | [recognition.py](src/tabforge/recognition.py) |
| 分析节奏与休止符 | rhythm.py、rhythm_extended.py、rests.py、inference.py |
| 处理谱面结构、反复与技巧 | structure.py、repeats.py、symbols.py、techniques.py |
| 查看乐谱数据和调弦 | [model.py](src/tabforge/model.py)、tuning.py |
| 处理编辑、校对和缓存 | actions.py、assist.py、corrections.py、issues.py、cache.py |
| 检查导出流程 | [exporters.py](src/tabforge/exporters.py)、[网页端导出脚本](web/export.cjs) |

## 本地文件

以下内容由 Git 忽略，下载源码后可能看不到。

| 路径 | 用途 |
| --- | --- |
| samples/ | 样本原件，保留原样 |
| output/ | 本地项目、缓存和输出，可能含个人数据 |
| release/ | 本地生成的源码发布包与校验文件 |
| dist/ | 可选的便携版构建输出，当前源码版无需此目录 |
| .venv/、node_modules/ | Python 和 Node.js 本地依赖 |
| AGENTS.md | 本地开发约束 |
| docs/roadmap.md、docs/development_log.md | 验收进度与开发日志 |
| docs/testing.md、docs/validation.md | 测试与验证记录 |
