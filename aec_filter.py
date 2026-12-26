import collections
import threading
import time
import numpy as np

try:
    import pyaudiowpatch as pyaudio
except Exception:
    pyaudio = None

try:
    from pywebrtc_audio import AudioProcessor
except Exception:
    AudioProcessor = None


class SystemEchoCanceller:
    """Windows WASAPI Loopback + WebRTC AEC3 系统外放回声消除与降噪模块。

    - 实时采集当前默认扬声器（如 HECATE G1500 BAR）的数字外放参考信号（重采样至 16kHz）。
    - 在麦克风进入 Whisper/SenseVoice 前实时抵消直播、视频、游戏等外放串音。
    - 纯 CPU 运行（< 1% 占用，0 显存），支持默认输出设备缺失或异常时优雅降级。
    """

    TARGET_SR = 16000
    BLOCK_LEN = 1600  # 100ms @ 16kHz

    def __init__(self, enabled: bool = True, stream_delay_ms: int = 40, logger=None):
        self.enabled = bool(enabled)
        self.stream_delay_ms = max(0, min(300, int(stream_delay_ms)))
        self._log = logger or (lambda msg: None)

        self.available = (pyaudio is not None) and (AudioProcessor is not None)
        self.ready = False
        self.loopback_name = ""
        self.last_far_rms = 0.0
        self.last_mic_rms = 0.0
        self.last_clean_rms = 0.0
        self.last_far_ts = 0.0

        self._ap = None
        self._pa = None
        self._stream = None
        self._lock = threading.Lock()
        self._far_chunks: collections.deque[np.ndarray] = collections.deque(maxlen=40)
        self._far_pending = np.zeros(0, dtype=np.float32)
        self._running = False
        self._lb_sr = 48000
        self._lb_ch = 2

        if self.available:
            try:
                self._ap = AudioProcessor(
                    sample_rate=self.TARGET_SR,
                    echo_cancellation=True,
                    noise_suppression=True,
                    auto_gain_control=False,
                    stream_delay_ms=self.stream_delay_ms,
                )
            except Exception as e:
                self._log(f"[AEC] WebRTC AudioProcessor 初始化失败: {e}")
                self._ap = None
                self.available = False

    def start(self) -> bool:
        if not self.enabled or not self.available or self._ap is None:
            return False
        if self._running and self._stream is not None:
            return True

        try:
            self._pa = pyaudio.PyAudio()
            wasapi = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            def_out = self._pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            target_lb = None
            for lb in self._pa.get_loopback_device_info_generator():
                if def_out["name"] in lb["name"]:
                    target_lb = lb
                    break
            if target_lb is None:
                # 兜底取第一个 loopback
                lbs = list(self._pa.get_loopback_device_info_generator())
                if lbs:
                    target_lb = lbs[0]
            if target_lb is None:
                self._log("[AEC] 未找到 WASAPI Loopback 输出参考设备。")
                self.stop()
                return False

            self._lb_sr = int(target_lb["defaultSampleRate"])
            self._lb_ch = max(1, int(target_lb["maxInputChannels"]))
            self.loopback_name = str(target_lb["name"])
            frames_per_buf = max(256, int(self._lb_sr * 0.02))  # 20ms

            def _lb_cb(in_data, frame_count, time_info, status):
                if not self._running or not in_data:
                    return (None, pyaudio.paContinue)
                try:
                    raw = np.frombuffer(in_data, dtype=np.float32)
                    if self._lb_ch > 1:
                        mono = raw.reshape(-1, self._lb_ch).mean(axis=1)
                    else:
                        mono = raw.copy()
                    # 常见 48kHz -> 16kHz 极快 3:1 下采样（带轻量均值抗混叠）
                    if self._lb_sr == 48000 and len(mono) >= 3:
                        n3 = (len(mono) // 3) * 3
                        ds = mono[:n3].reshape(-1, 3).mean(axis=1).astype(np.float32)
                    elif self._lb_sr != self.TARGET_SR and len(mono) > 1:
                        new_len = max(1, int(round(len(mono) * self.TARGET_SR / self._lb_sr)))
                        ds = np.interp(
                            np.linspace(0, len(mono) - 1, new_len),
                            np.arange(len(mono)),
                            mono,
                        ).astype(np.float32)
                    else:
                        ds = mono.astype(np.float32)
                    with self._lock:
                        self._far_chunks.append(ds)
                        self.last_far_ts = time.monotonic()
                except Exception:
                    pass
                return (None, pyaudio.paContinue)

            self._running = True
            self._stream = self._pa.open(
                format=pyaudio.paFloat32,
                channels=self._lb_ch,
                rate=self._lb_sr,
                frames_per_buffer=frames_per_buf,
                input=True,
                input_device_index=int(target_lb["index"]),
                stream_callback=_lb_cb,
            )
            self._stream.start_stream()
            self.ready = True
            self._log(f"[AEC] 外放回声抵消已启动 (WASAPI Loopback + WebRTC AEC3): {self.loopback_name} @ {self._lb_sr}Hz")
            return True
        except Exception as e:
            self._log(f"[AEC] 启动 WASAPI Loopback 失败，自动降级为普通录音: {e}")
            self.stop()
            return False

    def stop(self):
        self._running = False
        self.ready = False
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        with self._lock:
            self._far_chunks.clear()
            self._far_pending = np.zeros(0, dtype=np.float32)
            self.last_far_rms = 0.0

    def _pull_far_block(self, n_samples: int) -> np.ndarray:
        """从环形参考队列精确取出与当前麦克风块等长的外放参考信号（静音自动补 0）。"""
        with self._lock:
            now = time.monotonic()
            # 超过 0.35s 没有任何 loopback 回调说明系统当前静音
            if (now - self.last_far_ts) > 0.35 and not self._far_chunks and self._far_pending.size == 0:
                return np.zeros(n_samples, dtype=np.float32)

            if self._far_chunks:
                parts = [self._far_pending] if self._far_pending.size > 0 else []
                parts.extend(self._far_chunks)
                self._far_chunks.clear()
                self._far_pending = np.concatenate(parts)

            # 限制最大缓冲滞后 <= 0.35s，防止堆积漂移导致参考信号错位
            max_keep = self.TARGET_SR * 35 // 100
            if self._far_pending.size > max_keep:
                self._far_pending = self._far_pending[-max_keep:]

            if self._far_pending.size >= n_samples:
                out = self._far_pending[:n_samples].copy()
                self._far_pending = self._far_pending[n_samples:]
                return out
            elif self._far_pending.size > 0:
                pad = np.zeros(n_samples - self._far_pending.size, dtype=np.float32)
                out = np.concatenate([self._far_pending, pad])
                self._far_pending = np.zeros(0, dtype=np.float32)
                return out
            return np.zeros(n_samples, dtype=np.float32)

    def process_mic_block(self, mic_16k: np.ndarray) -> np.ndarray:
        """处理一段 16kHz 单声道麦克风音频，返回已消除外放串音与底噪的干净音频。"""
        mic = np.asarray(mic_16k, dtype=np.float32)
        if not self.enabled or not self.ready or self._ap is None or mic.size == 0:
            rms = float(np.sqrt(np.mean(mic * mic))) if mic.size else 0.0
            self.last_mic_rms = rms
            self.last_clean_rms = rms
            self.last_far_rms = 0.0
            return mic

        far = self._pull_far_block(mic.size)
        mic_rms = float(np.sqrt(np.mean(mic * mic)))
        far_rms = float(np.sqrt(np.mean(far * far)))

        try:
            clean = self._ap.process(mic, far)
            if not isinstance(clean, np.ndarray):
                clean = np.asarray(clean, dtype=np.float32)
            else:
                clean = clean.astype(np.float32, copy=False)
        except Exception:
            clean = mic

        clean_rms = float(np.sqrt(np.mean(clean * clean))) if clean.size else 0.0
        self.last_mic_rms = mic_rms
        self.last_far_rms = far_rms
        self.last_clean_rms = clean_rms
        return clean
