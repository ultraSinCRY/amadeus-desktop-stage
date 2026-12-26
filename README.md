# Amadeus Desktop Stage

> **8GB 显存就能 24 小时挂机的 Windows 11 原生壁纸层二次元 AI 伴侣框架**  
> **单张立绘免 Live2D 绑骨（`THA3` + `Real-ESRGAN` 实时 `1024×1024`） · 硬件解码无缝循环房间 · 外放直播抗串音（`WASAPI Loopback + WebRTC AEC3`） · 跨端长期记忆**

[English README](README_EN.md) · [第三方开源引用与致谢](THIRD_PARTY_LICENSES.md) · [角色包制作指南](docs/CHARACTER_PACK_GUIDE.md) · [视频推广分镜脚本](docs/VIDEO_PROMO_SCRIPT.md)

---

## ✨ 为什么做这个项目（与普通桌宠的区别）

市面上的开源桌宠通常只解决单点问题（浮窗遮挡游戏、需要昂贵 Live2D 绑骨、开着直播/外放视频就听错、8GB 显卡跑不动语音+动画共存）。本项目把整条链路打磨成了一套 **单张 RTX 4060 Ti 8GB 就能长期常驻的桌面完整闭环**：

1. **真·桌面壁纸层融合（非遮挡浮窗）**：通过 `Progman` Raised Desktop 直接将无边框 Edge 舞台嵌入 Windows 11 桌面底层（`0` 任务栏图标、双屏自动独占副屏），平时 10 状态 × 22 动作自主作息；支持放入同名 `.mp4` 走显卡硬解无缝循环播放，待机 **`0` 额外 AI 显存**。
2. **单张透明立绘免绑骨实时高清动画**：喊唤醒词后她走到台前，由 **[THA3](https://github.com/pkhungurn/talking-head-anime-3-demo)** 实时驱动 45 维动漫骨骼（立体转头、自然眨眼、情绪微表情、5 元音口型），串联 **[Real-ESRGAN (`realesr-animevideov3`)](https://github.com/xinntao/Real-ESRGAN)** 实时超分至 **`1024×1024` 锐利线稿**，**零 Live2D 绑骨门槛，1 张 PNG 就能换成任意角色**。
3. **8GB 显卡极限调度（GPU 动态让路）**：内置 `set_tts_busy()` 算力调度——语音首句合成时自动暂停渲染把 100% 显卡让给 TTS；边播边合成第 2 句时自动临时让出超分算力，将句间延迟从 16s 压回 **2–4s**。
4. **外放直播 / 视频也能听清人声**：集成 **Windows WASAPI Loopback + WebRTC AEC3** 实时声学回声消除与降噪（纯 CPU `< 1%`、`0` 显存），标准 35ms 声学延迟实测衰减 **`43.5 dB`**。
5. **双引擎 CPU 语音识别 + 跨端记忆**：`faster-whisper small` 专职唤醒词，`SenseVoiceSmall INT8`（`sherpa-onnx`）负责中文日常口语（单句 **`~40ms`**、**`0` 显存**），并通过外部 HTTP SSE 无缝桥接 **[AstrBot](https://github.com/AstrBotDevs/AstrBot)** 共享长期记忆与主动搭话。

---

## 🏗️ 系统架构

```mermaid
flowchart LR
  subgraph Audio["CPU 音频前端 (0 显存)"]
    MIC["麦克风 16kHz"] --> AEC["WASAPI Loopback + WebRTC AEC3<br/>aec_filter.py"]
    SPK["系统默认扬声器<br/>(直播/视频外放参考)"] --> AEC
    AEC --> WAKE["faster-whisper small<br/>(唤醒词)"]
    AEC --> CMD["SenseVoiceSmall INT8<br/>(中文口语 ~40ms)"]
  end

  subgraph Brain["对话与记忆大脑"]
    CMD --> ROUTE["amadeus_assistant.py<br/>单一音频消费者队列"]
    ROUTE <--> ASTR["AstrBot HTTP SSE<br/>(可选长期记忆 / 主动搭话)"]
    ROUTE --> TR["DeepSeek-Flash<br/>(可选中→日意译)"]
  end

  subgraph GPU["RTX 4060 Ti 8GB 动态调度"]
    TR --> TTS["GPT-SoVITS 48kHz / Edge-TTS<br/>本地共享 :9881"]
    TTS -- "set_tts_busy() 让路" --> THA3["THA3 standard_half +<br/>realesr-animevideov3 1024×1024"]
  end

  subgraph Stage["Windows 11 壁纸层舞台 :9882"]
    TTS --> LIP["30fps 5 元音 FFT 口型"]
    LIP --> THA3
    THA3 -- "WS 二进制帧直绘" --> VIEW["Edge 壁纸宿主 (stage_host.py)<br/>待机: 硬解循环 MP4 (0 AI 显存)<br/>对话: 1024px 实时骨骼 + 双语字幕"]
  end
```

---

## 📊 RTX 4060 Ti 8GB 实测指标

| 状态 / 模块 | 显存占用 | 延迟 / 帧率 | 说明 |
| :--- | :--- | :--- | :--- |
| **SenseVoiceSmall INT8 (CPU)** | `0 MiB` | `~32–49 ms / 句` | 离线加载 `0.9–1.7s`（Ryzen 7 9800X3D） |
| **WASAPI + WebRTC AEC3 (CPU)** | `0 MiB` | `< 1% CPU` | 合成 35ms 延迟回声衰减 **`43.5 dB`** |
| **待机房间循环视频（MP4）** | **`0` AI 显存** | `24/30 fps` 硬解 | THA3 自动休眠 `0%` GPU 算力 |
| **THA3 `standard_half` + `realesr-animevideov3`** | `~430 MiB` | `17.7 fps`（`1024×1024`） | 单独 THA3 可达 `41–70 fps` |
| **GPT-SoVITS v5 48kHz（可选）** | `~1.8–2.0 GiB` | 首句合成 `1.9–4.5s` | 默认启用 GPU 让路防卡顿 |

---

## 🚀 快速开始（Windows 10/11）

### 1. 一键安装环境与开源公共模型
```bat
git clone https://github.com/ultraSinCRY/amadeus-desktop-stage.git
cd amadeus-desktop-stage
scripts\install.bat
```
> 若下载 GitHub / Hugging Face / Dropbox 模型较慢，运行前可先设置代理：  
> `set HTTP_PROXY=http://127.0.0.1:7897 && set HTTPS_PROXY=http://127.0.0.1:7897`

### 2. 放入你的角色立绘（可选房间图与循环视频）
详见 [`docs/CHARACTER_PACK_GUIDE.md`](docs/CHARACTER_PACK_GUIDE.md)：
- 将两套（或一套）带透明背景的立绘放到 `stage/assets/anime/classic/fg.png` 与 `stage/assets/anime/labcoat/fg.png`（可用 `stage/tools/extract_anime_layers.py` 自动抠图）；
- 运行 `python stage/tools/prepare_tha3_inputs.py` 生成 THA3 规范 `512×512` RGBA 输入；
- 将房间日常图（`room_*.jpg`）或同名无缝循环视频（`room_*.mp4`）放到 `stage/assets/anime/rooms/`（用 `stage/tools/install_room_video.py` 可自动匹配场景、去重尾帧、去角标水印并热刷新）。

### 3. 启动（无黑框静默运行）
- 编辑 `config.json`（由 `config.example.json` 自动生成），默认已配零显存 `edge_tts` 开箱即用；
- 双击 **`scripts\start_silent.vbs`** 启动（查看实时日志可运行 **`scripts\start_debug.bat`**）；
- 玩大型 3A 游戏前右键右下角托盘「A」图标 → **「退出 Amadeus 系统」**（或双击 `scripts\stop.bat`），显存瞬间全部释放。

---

## 🙏 开源致谢与引用出处（Credits & References）

本项目站在众多优秀开源社区的肩膀上构建，**完整许可证与原作者列表请见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)**：

- **动画骨骼**：[pkhungurn/talking-head-anime-3-demo](https://github.com/pkhungurn/talking-head-anime-3-demo)（代码 MIT，权重 CC-BY-4.0）
- **动漫实时超分**：[xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)（`realesr-animevideov3`，BSD-3-Clause）
- **高拟真语音合成（可选）**：[RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS)（MIT）
- **中文口语语音识别**：[FunAudioLLM/SenseVoice](https://github.com/FunAudioLLM/SenseVoice) + [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（Apache-2.0）
- **唤醒词识别**：[SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)（MIT）
- **动漫前景抠图**：[danielgatis/rembg](https://github.com/danielgatis/rembg) / [xuebinqin/DIS](https://github.com/xuebinqin/DIS)（`isnet-anime`）
- **系统外放回声消除**：[s0d3s/PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch)（MIT）+ `pywebrtc-audio` / WebRTC Audio Processing（BSD-3-Clause）
- **视频封装与默认语音**：[PyAV-Org/PyAV](https://github.com/PyAV-Org/PyAV)（BSD-3-Clause）+ [rany2/edge-tts](https://github.com/rany2/edge-tts)（LGPL-3.0）
- **跨端记忆桥接**：[AstrBotDevs/AstrBot](https://github.com/AstrBotDevs/AstrBot)（AGPL-3.0，仅通过外部 HTTP API 解耦调用）
- **架构灵感参考**：`Open-LLM-VTuber`、`EasyVtuber`、`Yink/Amadeus`

---

## ⚖️ 协议与版权声明

- 本仓库原创代码采用 **[MIT License](LICENSE)** 开源。
- **解耦声明**：本仓库**不包含**任何受版权保护的角色立绘、动画截图、声优音频样本或微调声音模型权重。第三方模型与库各自遵循其原始许可证。
- 仅用于个人学习、开源技术交流与非商业研究。
