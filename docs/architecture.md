# TabForge 架构

## 识别流程

1. PySide6 工作台在后台线程读取图片、PDF 或视频。PDF 页面和视频帧转换为图像，再进入共用识别流程。
2. `recognition.py` 使用 OpenCV 定位弦线、小节和数字区域，使用 RapidOCR 识别品位。`video.py` 和 `overlap.py` 根据谱面几何信息处理换页和重叠。
3. `rhythm.py`、`rhythm_extended.py` 和 `rests.py` 分析符头、符干、符尾、连梁与休止符。`structure.py`、`repeats.py` 和 `techniques.py` 处理连线、反复与演奏技巧。

## 编辑和保存

`model.py` 定义单轨结构 `Score → Measure → Beat → Note`。同一事件可包含多个音符。实际时值和建议值分别保存，未知时值为 `null`。识别来源与原图坐标用于回查，软件不会用参考谱补全识别结果。

`main.py` 负责交互和撤销记录。`issues.py` 生成核对提示。项目保存为 JSON，写入完成后替换目标文件。`corrections.py` 负责自动备份路径、原素材重关联检查和校对标注。

## 显示与导出

工作台通过 Qt WebChannel 连接本地 alphaTab 编辑视图。校对谱可临时显示未知音符的占位形状，实际项目数据保持不变。

`exporters.py` 通过 PyGuitarPro 写入 GP5，通过 Node.js 和 alphaTab 生成 GP，写入后重新解析校验。ReportLab 负责绘制 TAB PDF。源码运行需要 Node.js，Windows 便携版包含独立的 Node.js 运行时。
