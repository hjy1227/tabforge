# TabForge 开发约束

目标是本地 Windows 贝斯 TAB 识别与结构化 GP 导出。当前为支持截图、PDF 和本地视频的实验版，包含四至六弦选择。完整项目验收状态以 docs/roadmap.md 为准。
架构：PySide6 界面；recognition 几何检测与 RapidOCR；model 独立 JSON 数据；exporters 经 PyGuitarPro 和 alphaTab 输出。

- 不覆盖、删除或改动 samples 原件，不将样本与用户文件提交。
- 禁止随机识别结果，禁止根据参考 GP 填充 OCR 结果；未知节奏必须保留 null。
- 导出前校验，导出后重新解析；时值使用分母或整数 tick，禁止浮点累加。
- 新功能需要真实运行测试，不以合成测试代替真实准确率评估。
- 不自动上传数据，不引入付费 API，不更改系统配置。
- 运行 `.venv/Scripts/python -m pytest -q`，更新 docs/development_log.md 和 roadmap.md。
- 不创建无作用按钮或空模块，不宣称尚未完成的功能。
- 节奏建议与实际时值独立存储。清晰单连梁可自动填写实际时值并记录 auto_beam 来源，界面提示核对。不得覆盖用户已有时值。其余不确定时值保留 null，手动采用建议应保留撤销记录。
- 功能变更同步 README、路线图、测试记录。重建便携目录后才能声明便携版包含最新代码。
- 裸符干形状检测可产生 auto_head_stem 时值。二分符头的真实样本覆盖仍不足，不得将合成测试通过描述为整曲准确率。
