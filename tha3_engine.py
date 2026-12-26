import math
import os
import random
import sys
import threading
import time
import traceback
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE_DIR = os.path.join(BASE_DIR, "stage")
THA3_REPO = os.path.join(STAGE_DIR, "tha3_repo")
ASSETS_DIR = os.path.join(STAGE_DIR, "assets", "anime")
SR_WEIGHTS = os.path.join(THA3_REPO, "data", "models", "sr", "realesr-animevideov3.pth")


class SRVGGNetCompact(nn.Module):
    """零依赖轻量 2D 动漫实时超分网络 (realesr-animevideov3)。"""

    def __init__(self, num_in_ch=3, num_out_ch=3, num_feat=64, num_conv=16, upscale=4):
        super().__init__()
        self.upscale = upscale
        self.body = nn.ModuleList()
        self.body.append(nn.Conv2d(num_in_ch, num_feat, 3, 1, 1))
        self.body.append(nn.PReLU(num_parameters=num_feat))
        for _ in range(num_conv):
            self.body.append(nn.Conv2d(num_feat, num_feat, 3, 1, 1))
            self.body.append(nn.PReLU(num_parameters=num_feat))
        self.body.append(nn.Conv2d(num_feat, num_out_ch * upscale * upscale, 3, 1, 1))
        self.upsampler = nn.PixelShuffle(upscale)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = x
        for layer in self.body:
            out = layer(out)
        out = self.upsampler(out)
        base = F.interpolate(x, scale_factor=self.upscale, mode="nearest")
        return out + base


def _torch_linear_to_srgb_fast(x: torch.Tensor) -> torch.Tensor:
    x = torch.clamp(x, 0.0, 1.0)
    return torch.where(x <= 0.003130804953560372, x * 12.92, 1.055 * torch.pow(x.clamp_min(1e-8), 1.0 / 2.4) - 0.055)


class THA3NeuralRig:
    """基于 Talking Head Anime 3 (separable_half FP16) 的实时 45 维 2D 动漫神经网络骨骼驱动器。

    - 仅在有 WebSocket 客户端连接且处于对话/倾听/思考/操作电脑状态时以 28 FPS 推理。
    - 切回 idle 房间模式时自动停止推理，常驻 GPU 算力占用 0%。
    - 直接输出 512x512 RGBA 原始字节流（1,048,576 B），零编码/解码延迟推给前端 Canvas。
    """

    OUT_SIZE = 512
    # 精确对应 tha3/poser/modes/pose_parameters.py (总计 45 维)
    IDX_EYEBROW_TROUBLED = (0, 1)
    IDX_EYEBROW_ANGRY = (2, 3)
    IDX_EYEBROW_LOWERED = (4, 5)
    IDX_EYEBROW_RAISED = (6, 7)
    IDX_EYEBROW_HAPPY = (8, 9)
    IDX_EYEBROW_SERIOUS = (10, 11)
    IDX_EYE_WINK = (12, 13)
    IDX_EYE_HAPPY_WINK = (14, 15)
    IDX_EYE_SURPRISED = (16, 17)
    IDX_EYE_RELAXED = (18, 19)
    IDX_EYE_UNIMPRESSED = (20, 21)
    IDX_EYE_RAISED_LOWER = (22, 23)
    IDX_IRIS_SMALL = (24, 25)
    IDX_MOUTH_AAA = 26
    IDX_MOUTH_III = 27
    IDX_MOUTH_UUU = 28
    IDX_MOUTH_EEE = 29
    IDX_MOUTH_OOO = 30
    IDX_MOUTH_DELTA = 31
    IDX_MOUTH_LOWERED_CORNER = (32, 33)
    IDX_MOUTH_RAISED_CORNER = (34, 35)
    IDX_MOUTH_SMIRK = 36
    IDX_IRIS_ROT_X = 37
    IDX_IRIS_ROT_Y = 38
    IDX_HEAD_X = 39
    IDX_HEAD_Y = 40
    IDX_NECK_Z = 41
    IDX_BODY_Y = 42
    IDX_BODY_Z = 43
    IDX_BREATHING = 44

    # 情绪预设（45 维目标偏移）
    EMOTION_PRESETS = {
        "neutral": {},
        "happy": {
            "eyebrow_happy": 0.65,
            "eye_happy_wink": 0.22,
            "mouth_raised_corner": 0.78,
            "head_x": 0.10,
            "neck_z": 0.18,
        },
        "tsundere": {
            "eyebrow_angry": 0.75,
            "eye_unimpressed": 0.28,
            "mouth_delta": 0.45,
            "mouth_lowered_corner": 0.48,
            "head_y": 0.36,
            "neck_z": -0.22,
            "body_y": 0.18,
            "iris_rotation_y": -0.28,
        },
        "shy": {
            "eyebrow_troubled": 0.68,
            "eye_relaxed": 0.42,
            "mouth_lowered_corner": 0.25,
            "head_x": -0.26,
            "neck_z": -0.30,
            "iris_rotation_x": -0.22,
            "iris_rotation_y": 0.32,
        },
        "surprised": {
            "eyebrow_raised": 0.85,
            "eye_surprised": 0.85,
            "iris_small": 0.32,
            "head_x": 0.28,
            "mouth_ooo": 0.42,
        },
        "serious": {
            "eyebrow_serious": 0.70,
            "eye_unimpressed": 0.18,
            "head_x": -0.10,
        },
    }

    def __init__(self, frame_callback, has_clients_fn, target_fps: float = 28.0, logger=None):
        self._on_frame = frame_callback
        self._has_clients = has_clients_fn
        self._target_fps = max(10.0, min(60.0, float(target_fps)))
        self._log = logger or (lambda msg: None)

        self.ready = False
        self.fps = 0.0
        self.active = False
        self.error: str | None = None
        self.sr_enabled = False
        self.out_size = 512

        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None

        self._state = "idle"
        self._emotion = "neutral"
        self._outfit = "labcoat"
        self._tts_busy = False
        self._lip_open = 0.0
        self._viseme = "closed"
        self._gaze_x = 0.0
        self._gaze_y = 0.0
        self._motion_kind = ""
        self._motion_until = 0.0
        self._motion_start = 0.0

        self._device = None
        self._poser = None
        self._sr_model = None
        self._sr_bg = None
        self._src_tensors: dict[str, torch.Tensor] = {}

        # 平滑后的 45 维姿态向量
        self._cur_pose = np.zeros(45, dtype=np.float32)
        self._next_blink_t = time.perf_counter() + random.uniform(2.2, 4.4)
        self._blink_start_t = -1.0
        self._blink_dur = 0.145
        self._is_happy_blink = False

    def start_async(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._worker, name="THA3NeuralRig", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_evt.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)

    def update_state(self, state: str):
        with self._lock:
            self._state = str(state or "idle")

    def set_tts_busy(self, busy: bool):
        with self._lock:
            self._tts_busy = bool(busy)

    def update_emotion(self, emotion: str):
        with self._lock:
            self._emotion = str(emotion or "neutral").lower().strip()

    def update_outfit(self, outfit: str):
        o = str(outfit or "labcoat").lower().strip()
        if o not in ("classic", "labcoat"):
            o = "labcoat"
        with self._lock:
            self._outfit = o

    def update_lip(self, open_v: float, viseme: str):
        with self._lock:
            self._lip_open = max(0.0, min(1.0, float(open_v)))
            self._viseme = str(viseme or "closed").lower().strip()

    def update_gaze(self, gx: float, gy: float):
        with self._lock:
            self._gaze_x = max(-1.0, min(1.0, float(gx)))
            self._gaze_y = max(-1.0, min(1.0, float(gy)))

    def trigger_motion(self, kind: str):
        now = time.perf_counter()
        with self._lock:
            self._motion_kind = str(kind or "")
            self._motion_start = now
            self._motion_until = now + 0.75

    def _load_model(self) -> bool:
        if not os.path.isdir(THA3_REPO):
            self.error = f"THA3 repo not found: {THA3_REPO}"
            self._log(f"[THA3] {self.error}")
            return False
        if not torch.cuda.is_available():
            self.error = "CUDA not available for THA3"
            self._log(f"[THA3] {self.error}")
            return False

        try:
            if THA3_REPO not in sys.path:
                sys.path.insert(0, THA3_REPO)
            from tha3.poser.modes import separable_half, standard_half
            from tha3.util import extract_pytorch_image_from_PIL_image

            self._device = torch.device("cuda")
            std_dir = os.path.join(THA3_REPO, "data", "models", "standard_half")
            sep_dir = os.path.join(THA3_REPO, "data", "models", "separable_half")
            use_std = os.path.isfile(os.path.join(std_dir, "editor.pt"))
            variant_name = "standard_half" if use_std else "separable_half"
            model_dir = std_dir if use_std else sep_dir
            module_files = {
                "eyebrow_decomposer": os.path.join(model_dir, "eyebrow_decomposer.pt"),
                "eyebrow_morphing_combiner": os.path.join(model_dir, "eyebrow_morphing_combiner.pt"),
                "face_morpher": os.path.join(model_dir, "face_morpher.pt"),
                "two_algo_face_body_rotator": os.path.join(model_dir, "two_algo_face_body_rotator.pt"),
                "editor": os.path.join(model_dir, "editor.pt"),
            }
            self._poser = (
                standard_half.create_poser(self._device, module_file_names=module_files)
                if use_std
                else separable_half.create_poser(self._device, module_file_names=module_files)
            )

            # 尝试挂载 realesr-animevideov3 2× 动漫超分（512 -> 2048 -> area 1024，零黑边）
            self._sr_model = None
            self.sr_enabled = False
            self.out_size = 512
            if os.path.isfile(SR_WEIGHTS):
                try:
                    sr = SRVGGNetCompact(3, 3, 64, 16, 4).to(self._device).half().eval()
                    ck = torch.load(SR_WEIGHTS, map_location="cpu", weights_only=False)
                    sr.load_state_dict(ck.get("params", ck), strict=True)
                    self._sr_model = sr
                    self._sr_bg = torch.tensor([0.58, 0.54, 0.50], device=self._device, dtype=torch.half).view(3, 1, 1)
                    self.sr_enabled = True
                    self.out_size = 1024
                except Exception as sr_err:
                    self._log(f"[THA3] 超分模型加载失败，回退 512x512: {sr_err}")

            loaded = 0
            for outfit in ("classic", "labcoat"):
                img_path = os.path.join(ASSETS_DIR, outfit, "tha3_512.png")
                if not os.path.exists(img_path):
                    self._log(f"[THA3] 缺少输入立绘: {img_path}")
                    continue
                pil = Image.open(img_path).convert("RGBA")
                t = extract_pytorch_image_from_PIL_image(pil).unsqueeze(0).to(
                    device=self._device, dtype=torch.half
                )
                self._src_tensors[outfit] = t
                loaded += 1

            if loaded == 0:
                self.error = "No tha3_512.png character inputs found"
                return False

            # 预热一次（触发 eyebrow_decomposer 缓存 + cuDNN kernel）
            z_pose = torch.zeros(1, 45, device=self._device, dtype=torch.half)
            first_key = next(iter(self._src_tensors.keys()))
            with torch.no_grad():
                warm_out = self._poser.pose(self._src_tensors[first_key], z_pose)[0]
                if self._sr_model is not None:
                    _ = self._pack_rgba_u8(warm_out)
            torch.cuda.synchronize()
            self.ready = True
            self._log(f"[THA3] 神经骨骼就绪 ({variant_name} FP16, SR={self.sr_enabled}, {self.out_size}x{self.out_size}, 预加载 {loaded} 套服装)")
            return True
        except Exception as e:
            self.error = str(e)
            self._log(f"[THA3] 加载失败，将自动回退前端渲染: {e}")
            return False

    def _compute_target_pose(self, now: float, state: str, emotion: str, lip: float, viseme: str, gx: float, gy: float, m_kind: str, m_start: float, m_until: float) -> np.ndarray:
        t = np.zeros(45, dtype=np.float32)
        preset = self.EMOTION_PRESETS.get(emotion) or {}

        def set_pair(pair_idx, val):
            t[pair_idx[0]] = val
            t[pair_idx[1]] = val

        # 情绪底色
        if "eyebrow_troubled" in preset:
            set_pair(self.IDX_EYEBROW_TROUBLED, preset["eyebrow_troubled"])
        if "eyebrow_angry" in preset:
            set_pair(self.IDX_EYEBROW_ANGRY, preset["eyebrow_angry"])
        if "eyebrow_raised" in preset:
            set_pair(self.IDX_EYEBROW_RAISED, preset["eyebrow_raised"])
        if "eyebrow_happy" in preset:
            set_pair(self.IDX_EYEBROW_HAPPY, preset["eyebrow_happy"])
        if "eyebrow_serious" in preset:
            set_pair(self.IDX_EYEBROW_SERIOUS, preset["eyebrow_serious"])
        if "eye_happy_wink" in preset:
            set_pair(self.IDX_EYE_HAPPY_WINK, preset["eye_happy_wink"])
        if "eye_surprised" in preset:
            set_pair(self.IDX_EYE_SURPRISED, preset["eye_surprised"])
        if "eye_relaxed" in preset:
            set_pair(self.IDX_EYE_RELAXED, preset["eye_relaxed"])
        if "eye_unimpressed" in preset:
            set_pair(self.IDX_EYE_UNIMPRESSED, preset["eye_unimpressed"])
        if "iris_small" in preset:
            set_pair(self.IDX_IRIS_SMALL, preset["iris_small"])
        if "mouth_delta" in preset:
            t[self.IDX_MOUTH_DELTA] = preset["mouth_delta"]
        if "mouth_lowered_corner" in preset:
            set_pair(self.IDX_MOUTH_LOWERED_CORNER, preset["mouth_lowered_corner"])
        if "mouth_raised_corner" in preset:
            set_pair(self.IDX_MOUTH_RAISED_CORNER, preset["mouth_raised_corner"])
        if "mouth_ooo" in preset and lip < 0.08:
            t[self.IDX_MOUTH_OOO] = preset["mouth_ooo"]

        # 呼吸 + 多频自然身体/头部摆动
        breath = 0.5 + 0.5 * math.sin(now * 1.45)
        t[self.IDX_BREATHING] = breath

        amp = 1.0 if state == "speaking" else (0.72 if state == "listening" else 0.58)
        head_x = float(preset.get("head_x", 0.0)) + math.sin(now * 0.92) * 0.14 * amp + math.sin(now * 2.1) * 0.05 * amp
        head_y = float(preset.get("head_y", 0.0)) + math.sin(now * 0.63 + 1.1) * 0.24 * amp + math.sin(now * 1.41) * 0.08 * amp
        neck_z = float(preset.get("neck_z", 0.0)) + math.sin(now * 0.77 + 0.4) * 0.20 * amp
        body_y = float(preset.get("body_y", 0.0)) + math.sin(now * 0.52) * 0.16 * amp
        body_z = math.sin(now * 0.48 + 0.8) * 0.18 * amp

        # 说话时跟随音量重音自然点头、歪头
        if state == "speaking" and lip > 0.10:
            head_x += math.sin(now * 5.2) * 0.18 * lip
            neck_z += math.sin(now * 3.1) * 0.14 * lip
        elif state == "listening":
            head_x += 0.12
            neck_z += 0.20 * math.sin(now * 0.45)
        elif state == "thinking":
            head_x += 0.14
            head_y += -0.22
            neck_z += -0.24
            t[self.IDX_EYEBROW_SERIOUS[0]] = max(t[self.IDX_EYEBROW_SERIOUS[0]], 0.55)
            t[self.IDX_EYEBROW_SERIOUS[1]] = max(t[self.IDX_EYEBROW_SERIOUS[1]], 0.55)

        # 瞬时动作脉冲（点头 / 傲娇扭头 / 招呼）
        if m_kind and now < m_until:
            p = (now - m_start) / max(0.05, m_until - m_start)
            env = math.sin(p * math.pi)
            if m_kind in ("nod", "greet"):
                head_x += -0.45 * math.sin(p * math.pi * 2.0) * (1.0 - p * 0.35)
                neck_z += 0.22 * env
            elif m_kind == "shake":
                head_y += 0.55 * math.sin(p * math.pi * 3.0) * (1.0 - p * 0.4)
            elif m_kind == "alert":
                head_x += 0.25 * env
                set_pair(self.IDX_EYEBROW_RAISED, max(t[self.IDX_EYEBROW_RAISED[0]], 0.7 * env))

        # 鼠标视线跟随（自然联动瞳孔与微转头）
        iris_y = float(preset.get("iris_rotation_y", 0.0)) + gx * 0.65
        iris_x = float(preset.get("iris_rotation_x", 0.0)) + (-gy) * 0.50
        head_y += gx * 0.32
        head_x += (-gy) * 0.20
        body_y += gx * 0.12

        t[self.IDX_IRIS_ROT_X] = max(-1.0, min(1.0, iris_x))
        t[self.IDX_IRIS_ROT_Y] = max(-1.0, min(1.0, iris_y))
        t[self.IDX_HEAD_X] = max(-1.0, min(1.0, head_x))
        t[self.IDX_HEAD_Y] = max(-1.0, min(1.0, head_y))
        t[self.IDX_NECK_Z] = max(-1.0, min(1.0, neck_z))
        t[self.IDX_BODY_Y] = max(-1.0, min(1.0, body_y))
        t[self.IDX_BODY_Z] = max(-1.0, min(1.0, body_z))

        # 周期性自然双眨眼
        if self._blink_start_t < 0 and now >= self._next_blink_t:
            self._blink_start_t = now
            self._is_happy_blink = (emotion == "happy" and random.random() < 0.65)
            self._next_blink_t = now + random.uniform(2.6, 5.2)
        if self._blink_start_t >= 0:
            bp = (now - self._blink_start_t) / self._blink_dur
            if bp >= 1.0:
                self._blink_start_t = -1.0
            else:
                bval = math.sin(bp * math.pi)
                if self._is_happy_blink:
                    set_pair(self.IDX_EYE_HAPPY_WINK, max(t[self.IDX_EYE_HAPPY_WINK[0]], bval))
                else:
                    set_pair(self.IDX_EYE_WINK, max(t[self.IDX_EYE_WINK[0]], bval))

        # 5 元音日语原生神经网络口型
        if lip > 0.05 and viseme != "closed":
            amt = min(1.0, lip * 1.05)
            t[self.IDX_MOUTH_DELTA] = 0.0
            if viseme == "a":
                t[self.IDX_MOUTH_AAA] = amt
            elif viseme == "i":
                t[self.IDX_MOUTH_III] = amt
            elif viseme == "u":
                t[self.IDX_MOUTH_UUU] = amt
            elif viseme == "e":
                t[self.IDX_MOUTH_EEE] = amt
            elif viseme == "o":
                t[self.IDX_MOUTH_OOO] = amt
            else:
                t[self.IDX_MOUTH_AAA] = amt * 0.7

        return t

    def _pack_rgba_u8(self, out_512_chw: torch.Tensor, skip_sr: bool = False) -> torch.Tensor:
        scaled = (out_512_chw + 1.0) * 0.5
        rgb = _torch_linear_to_srgb_fast(scaled[0:3])
        a = torch.clamp(scaled[3:4], 0.0, 1.0)
        if self._sr_model is not None and not skip_sr:
            rgb_in = (rgb * a + self._sr_bg * (1.0 - a)).unsqueeze(0)
            sr_2048 = self._sr_model(rgb_in).clamp(0.0, 1.0)
            rgb_1024 = F.interpolate(sr_2048, size=(1024, 1024), mode="area").squeeze(0)
            a_1024 = F.interpolate(a.unsqueeze(0).float(), size=(1024, 1024), mode="bicubic", align_corners=False).squeeze(0).half().clamp(0.0, 1.0)
            a_1024 = torch.where(a_1024 < 0.02, torch.zeros_like(a_1024), a_1024)
            return (torch.cat([rgb_1024, a_1024], dim=0).permute(1, 2, 0) * 255.0 + 0.5).to(torch.uint8).contiguous()
        return (torch.cat([rgb, a], dim=0).permute(1, 2, 0) * 255.0 + 0.5).to(torch.uint8).contiguous()

    def _worker(self):
        try:
            self._worker_inner()
        except Exception:
            tb = traceback.format_exc()
            self.error = tb
            self.active = False
            self.fps = 0.0
            self._log(f"[THA3 线程崩溃] {tb}")

    def _worker_inner(self):
        if not self._load_model():
            return

        frame_interval = 1.0 / self._target_fps
        fps_frames = 0
        fps_t0 = time.perf_counter()

        while not self._stop_evt.is_set():
            with self._lock:
                state = self._state
                emotion = self._emotion
                outfit = self._outfit
                tts_busy = self._tts_busy
                lip = self._lip_open
                viseme = self._viseme
                gx = self._gaze_x
                gy = self._gaze_y
                m_kind = self._motion_kind
                m_start = self._motion_start
                m_until = self._motion_until

            if state == "idle" or not self._has_clients():
                self.active = False
                self.fps = 0.0
                fps_frames = 0
                fps_t0 = time.perf_counter()
                time.sleep(0.08)
                continue

            # TTS 合成首句阶段让出 100% GPU 给 GPT-SoVITS；边播边合成后续句时限频保护
            if tts_busy and state != "speaking":
                self.fps = 0.0
                time.sleep(0.04)
                continue

            self.active = True
            t_loop = time.perf_counter()
            target = self._compute_target_pose(t_loop, state, emotion, lip, viseme, gx, gy, m_kind, m_start, m_until)

            # 口型响应要快，头部/表情平滑丝滑
            alpha_vec = np.full(45, 0.24, dtype=np.float32)
            alpha_vec[26:32] = 0.62  # 口型更快跟音节
            alpha_vec[12:16] = 0.72  # 眨眼干脆利落
            self._cur_pose = self._cur_pose * (1.0 - alpha_vec) + target * alpha_vec

            src_t = self._src_tensors.get(outfit)
            if src_t is None:
                src_t = next(iter(self._src_tensors.values()))
            pose_t = torch.from_numpy(self._cur_pose).unsqueeze(0).to(device=self._device, dtype=torch.half)

            try:
                with torch.no_grad():
                    out = self._poser.pose(src_t, pose_t)[0]  # (4, 512, 512), range [-1, 1]
                    # 边播第 1 句边后台合成第 2 句时临时跳过 4x 超分，确保第 2 句秒合成不断档
                    rgba_u8 = self._pack_rgba_u8(out, skip_sr=(tts_busy and state == "speaking"))
                    raw_bytes = rgba_u8.cpu().numpy().tobytes()
                self._on_frame(raw_bytes)
            except Exception as e:
                self.error = str(e)
                self._log(f"[THA3 推理异常] {e}")
                time.sleep(0.15)
                continue

            fps_frames += 1
            now = time.perf_counter()
            if now - fps_t0 >= 1.0:
                self.fps = round(fps_frames / (now - fps_t0), 1)
                fps_frames = 0
                fps_t0 = now

            elapsed = now - t_loop
            target_interval = 0.10 if tts_busy else frame_interval
            wait = target_interval - elapsed
            if wait > 0.001:
                time.sleep(wait)
