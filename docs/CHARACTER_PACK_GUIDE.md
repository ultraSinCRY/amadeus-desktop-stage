# 自定义角色包制作与替换指南

Amadeus Desktop Stage 采用 **「代码框架与角色素材完全解耦」** 的设计——无需懂 Live2D 绑骨，只要 **1 张透明底动漫立绘** 就能把桌面舞台换成任意二次元角色。

---

## 一、最小可运行角色（只需要 1 张图）

1. 准备一张正面半身/全身二次元立绘（推荐分辨率 `≥ 768×768`，双手远离脸部）。
2. 如果不是透明底，直接用仓库内置的 `isnet-anime` 抠图脚本一键抠出透明前景：
   ```bat
   .venv\Scripts\python.exe stage\tools\extract_anime_layers.py your_image.png stage\assets\anime\classic\fg.png
   ```
3. 自动按 THA3 规范对齐裁剪成 `512×512 RGBA`（头部居中占顶部 `128×128` 区域，透明像素 RGB 置零）：
   ```bat
   .venv\Scripts\python.exe stage\tools\prepare_tha3_inputs.py
   ```
4. 可选：再放一套服装到 `stage/assets/anime/labcoat/fg.png`，托盘菜单即可一键换装！

---

## 二、房间日常背景与无缝循环视频（`0` 额外 AI 显存）

- 将 `16:9` 空房间背景放到 `stage/assets/anime/rooms/bg_empty_lab.jpg`（说话时的背景层）。
- 将各状态图放到 `stage/assets/anime/rooms/room_*.jpg`（完整 10 状态 × 22 动作文件名清单见 `stage_server.py` 的 `ROOM_CATALOG`）。
- 如果用可灵 / Vidu / 即梦 / 海螺等工具以「**同图首尾帧 + 固定机位**」生成了 5 秒循环视频，运行以下工具即可**自动匹配场景 + 无损原图贴片去右下角角标水印 + 去除重复尾帧 + 0.1s 热刷新上屏**：
  ```bat
  .venv\Scripts\python.exe stage\tools\install_room_video.py path\to\video.mp4
  ```

---

## 三、接入自定义 GPT-SoVITS 声音权重（可选）

- 默认 `config.json` 使用 **`edge_tts`**（零显存、开箱即用）。
- 如果你有自己训练的 GPT-SoVITS 权重，参考 [RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) 官方文档部署后，在 `config.json` 中切换 `"tts_engine": "gpt_sovits_kurisu"` 并配置对应 `gsv_variant` / `gsv_ref_style` 与翻译 API 即可启用 48kHz 高拟真原声 + 双语字幕。
