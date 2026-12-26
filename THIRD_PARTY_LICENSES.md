# Third-Party Licenses & Open-Source Attribution

本项目由多项优秀的开源社区成果集成、适配与启发而成。以下逐项列明所有引用项目、原作者、仓库地址、在本项目中的具体用途及其原始开源协议。向所有开源作者致以诚挚谢意！

---

## 一、核心模型与推理框架

| 项目名称 | 作者 / 组织 | 仓库 / 来源 | 在本项目中的用途 | 原始许可证 | 使用注意 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Talking Head(?) Anime from a Single Image 3 (THA3)** | Pramook Khungurn (`pkhungurn`) | https://github.com/pkhungurn/talking-head-anime-3-demo | 单张 2D 动漫立绘免绑骨实时 45 维神经网络骨骼驱动（转头/眨眼/眉眼/5 元音口型） | 代码: **MIT**<br>模型权重: **CC-BY-4.0** (见原仓 README) | 分发或展示模型渲染结果需署名原作者 |
| **Real-ESRGAN (`realesr-animevideov3` / `SRVGGNetCompact`)** | Xintao Wang et al. (`xinntao`) | https://github.com/xinntao/Real-ESRGAN | `tha3_engine.py` 内置轻量 `SRVGGNetCompact` 结构并将 THA3 `512×512` 输出实时超分至 `1024×1024` 锐利动漫线稿 | **BSD-3-Clause** | 权重由脚本自行从官方 Release 下载 |
| **GPT-SoVITS** | `RVC-Boss` 及社区贡献者 | https://github.com/RVC-Boss/GPT-SoVITS | 可选本地高拟真角色语音合成（48kHz 日语/中文微调音色） | **MIT** | 本仓库不内置任何商业声优微调权重 |
| **SenseVoice (`SenseVoiceSmall`)** | FunAudioLLM / 阿里通义 | https://github.com/FunAudioLLM/SenseVoice | 主指令与连续对话的高准确率中文口语语音识别（ONNX INT8，CPU 0 显存） | **Apache-2.0** | 权重由脚本自行下载 |
| **sherpa-onnx** | `k2-fsa` | https://github.com/k2-fsa/sherpa-onnx | 离线 CPU 运行 `SenseVoiceSmall INT8` ONNX 推理框架 | **Apache-2.0** | — |
| **faster-whisper** | `SYSTRAN`（基于 OpenAI Whisper） | https://github.com/SYSTRAN/faster-whisper | CPU 端唤醒词监测（`Amadeus` 等英文/混说唤醒词） | **MIT** | — |
| **IS-Net Anime (`isnet-anime`)** | Xuebin Qin (`DIS`) / Daniel Gatis (`rembg`) | https://github.com/danielgatis/rembg<br>https://github.com/xuebinqin/DIS | `stage/tools/extract_anime_layers.py` 自动高精度 2D 动漫人物前景抠图 | `rembg`: **MIT**<br>`DIS`: **Apache-2.0** | 权重由脚本自行下载 |

---

## 二、音频处理与回声消除（抗外放串音）

| 项目名称 | 作者 / 组织 | 仓库 / 来源 | 在本项目中的用途 | 原始许可证 |
| :--- | :--- | :--- | :--- | :--- |
| **PyAudioWPatch** | `s0d3s` | https://github.com/s0d3s/PyAudioWPatch | 采集 Windows WASAPI Loopback 默认扬声器数字外放参考流（`aec_filter.py`） | **MIT** |
| **pywebrtc-audio / WebRTC Audio Processing** | `pywebrtc-audio` / WebRTC Project | https://github.com/search?q=pywebrtc-audio | 实时执行 WebRTC AEC3 声学回声消除与降噪，抵消直播/视频外放串音 | **BSD-3-Clause** |
| **PyAV** | `PyAV-Org` | https://github.com/PyAV-Org/PyAV | `stage/tools/install_room_video.py` 自动匹配视频场景、去重尾帧并无损封装 H.264 无缝循环 `.mp4` | **BSD-3-Clause** |
| **edge-tts** | `rany2` | https://github.com/rany2/edge-tts | 零显存开箱即用默认语音引擎与备用回退语音 | **LGPL-3.0** |

---

## 三、跨端对话、记忆与生态灵感致谢

| 项目名称 | 仓库 / 来源 | 关联与学习说明 | 原始许可证 |
| :--- | :--- | :--- | :--- |
| **AstrBot** | https://github.com/AstrBotDevs/AstrBot | 仅通过外部 HTTP SSE API（`/api/v1/chat`）与本项目的桌宠解耦桥接，实现跨端长期记忆、主动搭话与群聊联动；本仓库不包含 AstrBot 源码 | **AGPL-3.0** |
| **Open-LLM-VTuber** | https://github.com/Open-LLM-VTuber/Open-LLM-VTuber | 参考了前后端 WebSocket 实时状态同步、字幕与口型驱动交互思路 | **MIT** |
| **EasyVtuber** | https://github.com/yazug / 社区 THA3 加速方案 | 参考了 **THA3 + 轻量动漫超分** 联合推理以突破 `512×512` 清晰度瓶颈的技术路线 | — |
| **Yink / Amadeus** | https://github.com/Yink/Amadeus | 致敬经典《命运石之门》Amadeus 桌面复刻思路 | — |

---

## 四、知识产权与角色素材声明

1. 本仓库仅开源**原创桌面壁纸舞台宿主、GPU 算力动态让路调度器、WASAPI + WebRTC AEC3 抗串音模块、双引擎 CPU 语音流水线与配置工具**。
2. 本仓库**不包含**任何受版权保护的动漫角色立绘、动画截图、商业声优语音样本或微调声音模型权重。
3. 《命运石之门（STEINS;GATE）》及角色“牧濑红莉栖 / Amadeus”版权归原作权利人（MAGES. / 5pb. / Nitroplus / WHITE FOX 等）所有；本项目为非商业技术研究与开源桌面 AI 框架演示。
4. 用户可根据 [`docs/CHARACTER_PACK_GUIDE.md`](docs/CHARACTER_PACK_GUIDE.md) 自行替换任意拥有使用权或个人创作的 2D 动漫角色立绘与语音权重。
