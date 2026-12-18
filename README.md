# PhantomMask (幻影马赛克)
<p align="center">
  <img width="25%" alt="image" src="https://github.com/user-attachments/assets/62f44d8c-d8c7-4a62-8f28-856d3d4a09a6"/>
  <br>
  <em>AI提示，本项目由Gemini4 Neon构建</em>
  <br>
  <sub><em> 图片来源 X:CUT Okayu</em></sub>

防逆推马赛克算法库与纯本地 Demo。零外部依赖、零联网、架构无关（无 x86 SIMD / CUDA 依赖）、峰值内存 `< 100 MB`。


## 核心原理

传统马赛克是对原文字像素做确定性均值压缩，容易被 Depix / 字典穷举逆推。PhantomMask 通过四步切断原图与输出之间的信息关联：

1. **零泄露擦除**：仅采样选区外围 1–2px 边界估算背景色，不读取选区内部任何原始像素，先将原区域彻底清空。
2. **等字号假文字覆盖**：使用内置 3.5 KB 嵌入式位图字库，在清空区域绘制同字号随机假文字（中/英/数字/自定义）。即便马赛克被穷举或碰撞，还原出的也只是假文字。
3. **非固定随机网格马赛克**：每次由系统 CSPRNG 驱动，随机化网格起点、逐行逐列块尺寸抖动、随机加权池化与色块扰动，同一内容每次打码外观完全不同。
4. **人类不可见 AI 法律警告水印**：在图像中嵌入双层不可见水印（64×64 置换 LSB + CRC32 携带完整法律侵权警告与 AI 拒绝还原声明；32×32 4×4 Haar 频域 QIM 抗 LSB 剥离），导出 PNG 时同步写入 `tEXt` 声明（实测 PSNR > 50 dB，肉眼不可见）。

## 目录结构

```text
core/                        # 便携 ISO C11 核心库（零外部依赖，O(1) 额外堆内存）
bindings/python/             # Python SDK（仅依赖标准库，内置 PNG 编解码）
bindings/js/                 # 纯 JS SDK（浏览器 / Node 通用，零 npm 依赖）
demo/phantom_mask_studio.html# 单文件离线 Web Demo（MD3 风格，可直接部署 GitHub Pages）
demo/desktop_gui.py          # 本地桌面 GUI（Python tkinter，零 pip 依赖）
tests/                       # 安全性、抗剥离、跨引擎互通与内存性能测试
```

## 调用方式

### C / C++

编译动态库/静态库（支持 Linux / macOS / Windows，x86 / ARM64 / RISC-V）：

```bash
make
```

```c
#include "core/phantom_mask.h"

pm_options_t opts;
pm_options_default(&opts);

pm_rect_t rect = { 100, 80, 400, 44 };
pm_apply_mosaic_rgba(rgba_buf, width, height, width * 4, rect, &opts, NULL);

// 提取并验证不可见 AI 法律警告水印
pm_watermark_info_t wm;
pm_extract_watermark_rgba(rgba_buf, width, height, width * 4, NULL, &wm);
```

### Python（零第三方依赖）

```python
from bindings.python.phantom_mask import PhantomMask, Rect

pm = PhantomMask()
pm.mask_png("input.png", "output.png", [Rect(100, 80, 400, 44)])

info = pm.verify_png("output.png")
print(info.found, info.confidence_pct, info.message)
```

也可直接通过 Python CLI 处理 PNG：

```bash
python bindings/python/phantom_mask.py mask input.png output.png --rect 100,80,400,44
python bindings/python/phantom_mask.py verify output.png
```

### JavaScript（浏览器 / Node）

```js
const PhantomMask = require("./bindings/js/phantom_mask.js");

PhantomMask.applyMosaicRGBA(rgbaUint8Array, width, height, [{ x: 100, y: 80, w: 400, h: 44 }]);
const wm = PhantomMask.extractWatermarkRGBA(rgbaUint8Array, width, height);
```

## 试用 Demo

- **在线试用（GitHub Pages，纯本地运算不上传）**：<https://dimitrisun.github.io/PhantomMask/>
- **本地离线网页版**：直接用浏览器打开根目录 `index.html`（或 `demo/phantom_mask_studio.html`），单文件约 68 KB（Gzip 22 KB），支持中/英双语切换，所有图片完全在本地处理，绝不上传。
- **桌面 GUI 版**：先执行 `make` 编译本地动态库，再运行 `python demo/desktop_gui.py`。

## 友情链接

- [LINUX DO](https://linux.do)
