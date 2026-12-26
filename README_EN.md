# Amadeus Desktop Stage

> **A Windows 11 native wallpaper-layer anime AI companion framework engineered to run smoothly on an 8GB VRAM GPU.**  
> **Single-image rig-free live animation (`THA3` + `Real-ESRGAN` `1024×1024`) · Hardware-decoded seamless room loops · Acoustic Echo Cancellation (`WASAPI Loopback + WebRTC AEC3`) · Cross-device long-term memory**

[中文 README](README.md) · [Third-Party Licenses & Attribution](THIRD_PARTY_LICENSES.md) · [Character Pack Guide](docs/CHARACTER_PACK_GUIDE.md)

---

## ✨ Key Highlights

1. **Native Windows 11 Wallpaper Layer**: Embeds a borderless Edge stage behind desktop icons via `Progman` Raised Desktop (`0` taskbar buttons, auto secondary monitor). Idle rooms run 10 states × 22 poses with hardware-decoded seamless `.mp4` loops (**`0` extra AI VRAM**).
2. **Single-Image Rig-Free Neural Anime Animation**: Say the wake word and the character steps forward using **[THA3](https://github.com/pkhungurn/talking-head-anime-3-demo)** (45 neural rig parameters: head pose, blinks, expressions, 5-vowel lip-sync) upscaled in real time via **[Real-ESRGAN (`realesr-animevideov3`)](https://github.com/xinntao/Real-ESRGAN)** to crisp **`1024×1024`** cel-shaded lineart. **No Live2D rigging required.**
3. **8GB VRAM Dynamic Yield Scheduler**: `set_tts_busy()` pauses THA3 rendering during first-sentence TTS synthesis and temporarily bypasses 4× SR during follow-up chunks, cutting synthesis latency from `~16s` down to **`2–4s`** on an RTX 4060 Ti 8GB.
4. **Live-Stream / Speaker Playback Echo Cancellation**: Captures Windows default speaker loopback via `PyAudioWPatch` and applies **WebRTC AEC3 + Noise Suppression** (`pywebrtc-audio`) on CPU (`< 1%` CPU, `0` VRAM, `43.5 dB` ERLE at 35ms synthetic delay).
5. **Dual-Engine CPU ASR**: `faster-whisper small` handles wake-word detection while `SenseVoiceSmall INT8` (`sherpa-onnx`) transcribes conversational Chinese at **`~40ms/utterance`** with **`0` VRAM**.

---

## 🚀 Quick Start (Windows 10/11)

```bat
git clone https://github.com/ultraSinCRY/amadeus-desktop-stage.git
cd amadeus-desktop-stage
scripts\install.bat
```

- Place your own transparent anime portrait(s) under `stage/assets/anime/classic/fg.png` (and optional `labcoat/fg.png`), run `python stage/tools/prepare_tha3_inputs.py`, and launch silently with **`scripts\start_silent.vbs`**.
- See [`docs/CHARACTER_PACK_GUIDE.md`](docs/CHARACTER_PACK_GUIDE.md) for adding room stills, seamless `.mp4` loops, and optional GPT-SoVITS voice weights.

---

## 🙏 Credits & Open-Source Attribution

Full license table and disclaimers live in [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md). Special thanks to:

- `pkhungurn/talking-head-anime-3-demo` (Code: MIT / Weights: CC-BY-4.0)
- `xinntao/Real-ESRGAN` (`realesr-animevideov3`, BSD-3-Clause)
- `RVC-Boss/GPT-SoVITS` (MIT, optional local TTS)
- `FunAudioLLM/SenseVoice` & `k2-fsa/sherpa-onnx` (Apache-2.0)
- `SYSTRAN/faster-whisper` (MIT)
- `danielgatis/rembg` & `xuebinqin/DIS` (`isnet-anime`)
- `s0d3s/PyAudioWPatch` (MIT) & `pywebrtc-audio` / WebRTC APM (BSD-3-Clause)
- `PyAV-Org/PyAV` (BSD-3-Clause) & `rany2/edge-tts` (LGPL-3.0)
- `AstrBotDevs/AstrBot` (AGPL-3.0, decoupled external HTTP API bridge only)
- Community inspiration: `Open-LLM-VTuber`, `EasyVtuber`, `Yink/Amadeus`

---

## ⚖️ License

Original code in this repository is licensed under the **[MIT License](LICENSE)**. No copyrighted character art, anime screenshots, voice actor samples, or fine-tuned voice weights are included.
