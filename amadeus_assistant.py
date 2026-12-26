import asyncio
import collections
import ctypes
from ctypes import wintypes
import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import queue
import random
import re
import site
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
import winreg

# 1. 环境初始化
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["PYTHONUTF8"] = "1"

_DEVNULL_STREAMS = []
for _stream_name in ("stdout", "stderr"):
    _stream = getattr(sys, _stream_name, None)
    if _stream is None:
        _f = open(os.devnull, "w", encoding="utf-8", errors="replace")
        _DEVNULL_STREAMS.append(_f)
        setattr(sys, _stream_name, _f)
    elif hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

for _sp in site.getsitepackages():
    _nv = os.path.join(_sp, "nvidia")
    if os.path.isdir(_nv):
        for _sub in os.listdir(_nv):
            _bin = os.path.join(_nv, _sub, "bin")
            if os.path.isdir(_bin):
                os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "")
                try:
                    os.add_dll_directory(_bin)
                except Exception:
                    pass

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import edge_tts
from faster_whisper import WhisperModel
import numpy as np
from PIL import Image, ImageDraw
import psutil
import pygame
import pystray
import sounddevice as sd
import soundfile as sf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
LOG_PATH = os.path.join(BASE_DIR, "amadeus.log")
PID_PATH = os.path.join(BASE_DIR, "amadeus.pid")
CACHE_DIR = os.path.join(BASE_DIR, "voice_cache")
TASK_NAME = "AmadeusVoiceAssistant"
STARTUP_VBS_NAME = "AmadeusVoiceAssistant.vbs"

os.makedirs(CACHE_DIR, exist_ok=True)

WHISPER_INITIAL_PROMPT = "Amadeus，牧濑红莉栖。"

HALLUCINATION_PHRASES = {
    "谢谢观看",
    "感谢观看",
    "谢谢大家",
    "字幕由",
    "字幕提供",
    "请不吝点赞",
    "订阅转发",
    "明镜与点点",
    "amara.org",
    "优优独播剧场",
}

PRESET_LINES = {
    "greeting": "Amadeus 系统已连接。我是牧濑红莉栖，有事的话随时叫我就好。",
    "wake_reply": "我在，请说。",
    "wake_christina": "都说了别加蒂娜！……算了，说吧，要我帮你做什么？",
    "ack_inline": "收到，稍等一下，我马上处理。",
    "ack_cmd": "明白，交给我吧。",
    "not_heard": "刚才没听清，有需要的话再叫我吧。",
    "cancelled": "好的，已经停下来了。",
    "reset_ok": "好的，之前的对话记录已经清空了。",
    "busy_working": "上一条指令还在处理中，稍等我一下；如果想中止可以说停一下。",
}

PRESET_LINES_JA = {
    "greeting": "Amadeusシステムに接続完了。牧瀬紅莉栖よ、何かあったらいつでも呼んで。",
    "wake_reply": "はい、何？",
    "wake_christina": "ティーナを付けるなって言ったでしょ！……まあいいわ、今日は何の用？",
    "ack_inline": "わかった、ちょっと待ってて、すぐやるわ。",
    "ack_cmd": "了解、私に任せて。",
    "not_heard": "今よく聞こえなかったわ、用があったらまた呼んでね。",
    "cancelled": "わかった、もう止めたわよ。",
    "reset_ok": "了解、さっきまでの会話履歴はリセットしておいたわ。",
    "busy_working": "前の指示をまだ処理中なの、少し待ってて。止めたかったら「止めて」って言ってね。",
}

THINKING_CUES_JA = {
    "think_1": "んー……",
    "think_2": "うーん……",
    "think_3": "んんー……",
}


def _strip_tool_call_json(text: str) -> tuple[str, str]:
    """过滤 AstrBot SSE plain 流偶发混入的工具调用/返回 JSON 块（如 {"id": "call_...", ...}）。

    返回 (已净化的可见文本, 末尾尚未闭合的半截工具 JSON 缓冲)。
    """
    if not text or "{" not in text:
        return text, ""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            # 仅针对形如 {"id": ...} 或 {"name": ...} 的工具调用 JSON 对象做配对花括号跳过
            m_head = re.match(r'\{\s*"(?:id|name)"\s*:', text[i:])
            if m_head:
                depth = 0
                in_str = False
                esc = False
                j = i
                closed = False
                while j < n:
                    c = text[j]
                    if in_str:
                        if esc:
                            esc = False
                        elif c == "\\":
                            esc = True
                        elif c == '"':
                            in_str = False
                    else:
                        if c == '"':
                            in_str = True
                        elif c == "{":
                            depth += 1
                        elif c == "}":
                            depth -= 1
                            if depth == 0:
                                closed = True
                                j += 1
                                break
                    j += 1
                if closed:
                    i = j
                    continue
                # 尚未闭合：保留到 trailing 缓冲等待后续 SSE 分片补齐
                return "".join(out), text[i:]
        out.append(ch)
        i += 1
    return "".join(out), ""


def _extract_ready_sentences(buf: str, is_first_emitted: bool) -> tuple[list[str], str]:
    """从流式 SSE 文本缓冲中提取已完整的可播报中文分句，同时过滤无中文的英文思考草稿段。"""
    ready: list[str] = []
    # 1) 丢弃以双换行分隔的纯非中文草稿段（如模型偶发混入 plain 流的 **Structuring response**\n\n）
    while "\n\n" in buf:
        block, rest = buf.split("\n\n", 1)
        if re.search(r"[\u4e00-\u9fff]", block):
            # 含中文的已完结段落交给下方分句逻辑处理，保留段落结束符作为断句点
            buf = block + "。" + rest
            break
        buf = rest.lstrip("\r\n ")

    # 2) 提取句末标点 [。！？!?] 完结的句子
    while True:
        m = re.search(r"[。！？!?]+", buf)
        if not m:
            break
        end_idx = m.end()
        cand = buf[:end_idx].strip()
        rest = buf[end_idx:]
        zh_cnt = len(re.findall(r"[\u4e00-\u9fff]", cand))
        if zh_cnt >= 2 or len(cand) >= 6:
            ready.append(cand)
            buf = rest.lstrip()
        else:
            # 极短感叹词并入下一句一起合成，避免孤立单字
            m2 = re.search(r"[。！？!?]+", rest)
            if not m2:
                break
            merged_end = end_idx + m2.end()
            ready.append(buf[:merged_end].strip())
            buf = buf[merged_end:].lstrip()

    # 3) 首句尚未遇到句号但长度已 >=26 且第 10 字后有逗号时，优先切第一短句极速开口
    if not is_first_emitted and not ready:
        cleaned_len = len(buf.strip())
        if cleaned_len >= 26:
            m_comma = re.search(r"[，,]", buf[10:])
            if m_comma:
                cut = 10 + m_comma.end()
                cand = buf[:cut].strip()
                if len(re.findall(r"[\u4e00-\u9fff]", cand)) >= 4:
                    ready.append(cand)
                    buf = buf[cut:].lstrip()

    return ready, buf


def _split_for_pipeline(text: str) -> list[str]:
    """将完整回复按句末标点切分为流水线分句列表（合并过短片段）。"""
    src = (text or "").strip()
    if not src:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", src) if p.strip()]
    if len(parts) <= 1:
        return [src]
    merged: list[str] = []
    for p in parts:
        if merged and (len(p) < 6 or len(merged[-1]) < 6):
            merged[-1] += p
        else:
            merged.append(p)
    return merged or [src]

_TRANSLATE_CACHE: dict[str, str] = {}
_TRANSLATE_CACHE_LOCK = threading.Lock()


def _load_deepseek_source(cmd_cfg_path: str) -> tuple[str, str]:
    """从 AstrBot cmd_config.json 动态读取 deepseek API base 和 key（不打印密钥）。"""
    if not cmd_cfg_path or not os.path.exists(cmd_cfg_path):
        return "", ""
    try:
        with open(cmd_cfg_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        for src in data.get("provider_sources", []):
            if isinstance(src, dict) and str(src.get("id", "")).lower() == "deepseek":
                api_base = str(src.get("api_base", "https://api.deepseek.com/v1")).rstrip("/")
                raw_key = src.get("key", "")
                if isinstance(raw_key, list):
                    key = str(raw_key[0]).strip() if raw_key else ""
                else:
                    key = str(raw_key or "").strip()
                return api_base, key
    except Exception:
        pass
    return "", ""


def translate_zh_to_kurisu_ja(zh_text: str, cfg: dict | None = None) -> str:
    """使用 deepseek-flash（关闭思考）将中文口语意译为自然的牧濑红莉栖日语台词。"""
    src = (zh_text or "").strip()
    if not src:
        return ""
    # 已含假名且基本无长中文特征时直接返回
    if re.search(r"[\u3040-\u30ff]", src) and not re.search(r"[的地得吗呢吧啊嘛着了过这那你我他她它们]", src):
        return src

    with _TRANSLATE_CACHE_LOCK:
        cached = _TRANSLATE_CACHE.get(src)
    if cached:
        return cached

    api_base = str((cfg or {}).get("translate_api_base", "")).strip().rstrip("/")
    api_key = str((cfg or {}).get("translate_api_key", "")).strip()
    if not api_base or not api_key:
        cmd_cfg_path = (cfg or {}).get("astrbot_cmd_config_path", "")
        if cmd_cfg_path and os.path.isfile(cmd_cfg_path):
            api_base, api_key = _load_deepseek_source(cmd_cfg_path)
    if not api_base or not api_key:
        log("[翻译提示] 未配置 translate_api_base/translate_api_key，跳过翻译。")
        return ""

    nick_zh = str((cfg or {}).get("user_nickname_zh", "")).strip()
    nick_ja = str((cfg or {}).get("user_nickname_ja", "")).strip()
    has_nick = bool(nick_zh and nick_ja and nick_zh.lower() in src.lower())
    nick_rule = (
        f"5) 原文出现的昵称「{nick_zh}」必须统一译作「{nick_ja}」。"
        if has_nick
        else ""
    )
    sys_prompt = (
        "你是《命运石之门》的牧濑红莉栖（Amadeus）。请把用户给出的中文句子意译成自然、口语化的日语台词。"
        "要求：1) 第一人称用「私」；2) 语气理性聪明、略带亲切和轻微傲娇（合适时可用「〜わ」「〜よ」「〜でしょ」「〜ね」等自然女声口吻）；"
        "3) 严格只输出翻译后的日语台词本身，不要任何解释、罗马音、括号、引号、表情或Markdown符号；"
        "4) 严格忠实原文，中文原文没有出现对方称呼或名字时，绝对不要凭空在句首或句尾添加任何对方称呼或名字。"
        + nick_rule
    )
    payload = json.dumps(
        {
            "model": "deepseek-flash",
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": src},
            ],
            "thinking": {"type": "disabled"},
            "temperature": 0.3,
            "max_tokens": 160,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    t0 = time.time()
    for use_proxy in (False, True):
        try:
            req = urllib.request.Request(f"{api_base}/chat/completions", data=payload, headers=headers, method="POST")
            opener = (
                urllib.request.build_opener()
                if use_proxy
                else urllib.request.build_opener(urllib.request.ProxyHandler({}))
            )
            with opener.open(req, timeout=12) as resp:
                obj = json.loads(resp.read().decode("utf-8"))
            ja = str(obj["choices"][0]["message"]["content"] or "").strip()
            ja = re.sub(r"^[「『\"']+|[」』\"']+$", "", ja).strip()
            ja = re.sub(r"[\*\#\_\`]+", "", ja).strip()
            if ja:
                with _TRANSLATE_CACHE_LOCK:
                    if len(_TRANSLATE_CACHE) > 256:
                        _TRANSLATE_CACHE.clear()
                    _TRANSLATE_CACHE[src] = ja
                log(f"[中→日翻译 {time.time() - t0:.2f}s] {ja}")
                return ja
        except Exception as e:
            if use_proxy:
                log(f"[中→日翻译异常] {e}")
    return ""


class BilingualSubtitleOverlay:
    """无焦点、鼠标穿透的屏幕底部半透明双语字幕条（中文 + 日语）。"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.cmd_q: queue.Queue = queue.Queue()
        self.ready = False
        threading.Thread(target=self._run_tk, daemon=True).start()

    def show(self, zh_text: str, ja_text: str = ""):
        if not self.cfg.get("subtitle_enabled", True):
            return
        self.cmd_q.put(("show", zh_text, ja_text))

    def schedule_hide(self, delay_sec: float = 4.0):
        self.cmd_q.put(("hide_after", max(0.5, float(delay_sec))))

    def hide_now(self):
        self.cmd_q.put(("hide_now",))

    def _run_tk(self):
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-alpha", 0.86)
            root.configure(bg="#D97706")

            inner = tk.Frame(root, bg="#141114", padx=20, pady=10)
            inner.pack(padx=2, pady=2, fill="both", expand=True)

            hdr = tk.Label(
                inner,
                text="AMADEUS // 牧濑红莉栖",
                fg="#F59E0B",
                bg="#141114",
                font=("Microsoft YaHei UI", 9, "bold"),
                anchor="center",
            )
            hdr.pack(fill="x", pady=(0, 3))

            lbl_zh = tk.Label(
                inner,
                text="",
                fg="#F9FAFB",
                bg="#141114",
                font=("Microsoft YaHei UI", 14, "bold"),
                wraplength=880,
                justify="center",
            )
            lbl_zh.pack(fill="x")

            lbl_ja = tk.Label(
                inner,
                text="",
                fg="#FCD34D",
                bg="#141114",
                font=("Yu Gothic UI", 11),
                wraplength=880,
                justify="center",
            )
            lbl_ja.pack(fill="x", pady=(4, 0))

            root.update_idletasks()
            try:
                hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
                GWL_EXSTYLE = -20
                WS_EX_LAYERED = 0x00080000
                WS_EX_TRANSPARENT = 0x00000020
                WS_EX_TOPMOST = 0x00000008
                WS_EX_TOOLWINDOW = 0x00000080
                WS_EX_NOACTIVATE = 0x08000000
                cur_style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                new_style = cur_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
            except Exception as e:
                log(f"[字幕窗口穿透设置提示] {e}")

            hide_after_id = [None]
            self.ready = True

            def _position_and_show(zh_t: str, ja_t: str):
                lbl_zh.config(text=zh_t or "")
                if ja_t:
                    lbl_ja.config(text=ja_t)
                    lbl_ja.pack(fill="x", pady=(4, 0))
                else:
                    lbl_ja.pack_forget()
                root.update_idletasks()
                sw = root.winfo_screenwidth()
                sh = root.winfo_screenheight()
                w = max(420, min(960, root.winfo_reqwidth()))
                h = max(68, root.winfo_reqheight())
                x = (sw - w) // 2
                y = sh - h - 78
                root.geometry(f"{w}x{h}+{x}+{y}")
                root.deiconify()
                root.attributes("-topmost", True)
                # 确保显示时绝对不抢占前台焦点
                try:
                    SWP_NOACTIVATE = 0x0010
                    SWP_NOMOVE = 0x0002
                    SWP_NOSIZE = 0x0001
                    SWP_SHOWWINDOW = 0x0040
                    HWND_TOPMOST = -1
                    hwnd_now = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
                    ctypes.windll.user32.SetWindowPos(
                        hwnd_now, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
                    )
                except Exception:
                    pass

            def _poll():
                while True:
                    try:
                        item = self.cmd_q.get_nowait()
                    except queue.Empty:
                        break
                    act = item[0]
                    if act == "show":
                        if hide_after_id[0] is not None:
                            try:
                                root.after_cancel(hide_after_id[0])
                            except Exception:
                                pass
                            hide_after_id[0] = None
                        _position_and_show(item[1], item[2])
                    elif act == "hide_after":
                        if hide_after_id[0] is not None:
                            try:
                                root.after_cancel(hide_after_id[0])
                            except Exception:
                                pass
                        ms = int(item[1] * 1000)
                        hide_after_id[0] = root.after(ms, root.withdraw)
                    elif act == "hide_now":
                        if hide_after_id[0] is not None:
                            try:
                                root.after_cancel(hide_after_id[0])
                            except Exception:
                                pass
                            hide_after_id[0] = None
                        root.withdraw()
                root.after(60, _poll)

            root.after(60, _poll)
            root.mainloop()
        except Exception as e:
            log(f"[双语字幕窗口初始化异常] {e}")


def log(msg: str):
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def sync_windows_proxy() -> dict:
    """自动同步 Windows 系统代理（如 127.0.0.1:7897），并验证代理端口实际存活，防止开机 Clash 未就绪时死锁。"""
    import socket
    from urllib.parse import urlparse

    env = os.environ.copy()
    applied = False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            if enabled and server:
                proxy = str(server).strip()
                if "=" in proxy:
                    parts = dict(p.split("=", 1) for p in proxy.split(";") if "=" in p)
                    proxy = parts.get("https") or parts.get("http") or proxy
                if not proxy.startswith("http"):
                    proxy = "http://" + proxy
                parsed = urlparse(proxy)
                host = parsed.hostname or "127.0.0.1"
                port = parsed.port or 7897
                with socket.create_connection((host, port), timeout=0.2):
                    pass
                os.environ["HTTP_PROXY"] = proxy
                os.environ["HTTPS_PROXY"] = proxy
                env["HTTP_PROXY"] = proxy
                env["HTTPS_PROXY"] = proxy
                applied = True
    except Exception:
        applied = False

    if not applied:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            os.environ.pop(k, None)
            env.pop(k, None)
    return env


def clean_for_tts(text: str) -> str:
    """清理 Markdown 符号并将百分比等符号转为自然中文读法。"""
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"百分之\1", text)
    text = re.sub(r"[#*~>_]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 240:
        text = text[:240] + "。详细内容已经记录在日志里了。"
    return text


def split_sentences(text: str) -> list[str]:
    """首句按短分句优先切出（约 12-24 字），使红莉栖开口延迟缩短一半，后续分句后台并行合成。"""
    if len(text) <= 22:
        return [text]
    parts = re.split(r"(?<=[。！？!?；;\n])", text)
    # 若第一句较长且含逗号，首段在第一个逗号处先切一刀以极速开口
    if parts and len(parts[0]) > 24 and ("，" in parts[0] or "," in parts[0]):
        first_split = re.split(r"(?<=[，,])", parts[0], maxsplit=1)
        if len(first_split) == 2 and len(first_split[0]) >= 8:
            parts = [first_split[0], first_split[1]] + parts[1:]
    merged: list[str] = []
    buf = ""
    for i, p in enumerate(parts):
        p = p.strip()
        if not p:
            continue
        limit = 24 if not merged else 42
        if buf and len(buf) + len(p) <= limit:
            buf += p
        elif not buf:
            buf = p
        else:
            merged.append(buf)
            buf = p
    if buf:
        merged.append(buf)
    return merged or [text]


def make_chime_wav(notes: list[tuple[float, float]], volume: float = 0.20) -> bytes:
    sr = 24000
    chunks = []
    for freq, dur in notes:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        wave_data = np.sin(2 * np.pi * freq * t) + 0.22 * np.sin(2 * np.pi * (freq * 2) * t)
        fade_len = min(int(sr * 0.02), len(t) // 3)
        env = np.ones_like(t)
        if fade_len > 0:
            env[:fade_len] = np.linspace(0, 1, fade_len)
            env[-fade_len:] = np.linspace(1, 0, fade_len)
        env *= np.exp(-2.2 * t / max(dur, 0.05))
        chunks.append((wave_data * env * volume).astype(np.float32))
    audio = np.concatenate(chunks)
    pcm16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def create_tray_icon(state: str) -> Image.Image:
    """绘制 Amadeus 主题风格托盘图标（琥珀金齿轮外环 + 深红核心 + 'A' 徽标）。"""
    palettes = {
        "listening": ("#991B1B", "#F59E0B"),  # Amadeus 经典深红 + 琥珀金环（待命监听）
        "command": ("#0369A1", "#38BDF8"),    # 科技青蓝（听取指令）
        "working": ("#065F46", "#34D399"),    # 翠绿（操控执行中）
        "paused": ("#374151", "#9CA3AF"),     # 暗灰（暂停）
    }
    core_color, ring_color = palettes.get(state, palettes["listening"])
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((3, 3, 61, 61), fill=core_color, outline=ring_color, width=4)
    draw.ellipse((9, 9, 55, 55), outline=ring_color, width=1)
    # 绘制 'A' (Amadeus) 几何字形
    draw.line((32, 14, 18, 48), fill="#FEF3C7", width=4)
    draw.line((32, 14, 46, 48), fill="#FEF3C7", width=4)
    draw.line((22, 37, 42, 37), fill=ring_color, width=3)
    return img


def get_startup_vbs_path() -> str:
    startup_dir = os.path.join(
        os.environ.get("APPDATA", ""),
        r"Microsoft\Windows\Start Menu\Programs\Startup",
    )
    return os.path.join(startup_dir, STARTUP_VBS_NAME)


def is_autostart_enabled() -> bool:
    if os.path.exists(get_startup_vbs_path()):
        return True
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0 and "Disabled" not in res.stdout and "禁用" not in res.stdout
    except Exception:
        return False


def set_autostart(enable: bool):
    vbs_path = get_startup_vbs_path()
    if os.path.exists(vbs_path):
        try:
            os.remove(vbs_path)
        except Exception:
            pass
    flag = "/ENABLE" if enable else "/DISABLE"
    res = subprocess.run(
        ["schtasks", "/Change", "/TN", TASK_NAME, flag],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if res.returncode != 0 and enable:
        pyw = os.path.join(BASE_DIR, ".venv", "Scripts", "pythonw.exe")
        if not os.path.exists(pyw):
            pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        script = os.path.join(BASE_DIR, "amadeus_assistant.py")
        content = (
            'Set WshShell = CreateObject("WScript.Shell")\r\n'
            f'WshShell.CurrentDirectory = "{BASE_DIR}"\r\n'
            f'WshShell.Run """{pyw}"" ""{script}""", 0, False\r\n'
        )
        with open(vbs_path, "w", encoding="ascii", errors="ignore") as f:
            f.write(content)
    log("已开启开机自动启动。" if enable else "已关闭开机自动启动。")


def normalize_tts_audio(audio: np.ndarray, cfg: dict | None = None) -> np.ndarray:
    """对红莉栖 TTS 音频做有效语音段 RMS 响度归一化与平滑软限幅，提升音量且防削波失真。"""
    if audio is None or audio.size == 0:
        return audio
    audio = np.asarray(audio, dtype=np.float32)
    try:
        latest = load_config()
    except Exception:
        latest = cfg or {}
    target_rms = float(latest.get("tts_target_rms", 0.16))
    user_gain = float(latest.get("tts_gain", 1.0))
    max_gain = float(latest.get("tts_max_gain", 6.0))

    abs_a = np.abs(audio)
    peak = float(np.max(abs_a))
    if peak < 1e-5:
        return audio

    active = audio[abs_a >= max(0.008, peak * 0.05)]
    if active.size < 64:
        active = audio
    cur_rms = float(np.sqrt(np.mean(active * active)))
    if cur_rms < 1e-6:
        return audio

    gain = min(max_gain, max(0.1, (target_rms * user_gain) / cur_rms))
    boosted = audio * gain

    # 对超过 0.85 的样点应用平滑 tanh 软限幅，保证峰值不超过 0.96 且无爆音
    knee = 0.85
    headroom = 0.11
    pos_mask = boosted > knee
    neg_mask = boosted < -knee
    if np.any(pos_mask):
        boosted[pos_mask] = knee + headroom * np.tanh((boosted[pos_mask] - knee) / headroom)
    if np.any(neg_mask):
        boosted[neg_mask] = -knee - headroom * np.tanh((-boosted[neg_mask] - knee) / headroom)
    return np.clip(boosted, -0.98, 0.98).astype(np.float32)


def _get_physical_free_vram_mib() -> int | None:
    """通过 nvidia-smi 获取真实物理空闲显存（MiB），避免 Windows WDDM 下 torch.cuda.mem_get_info() 虚高。"""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=5,
        ).strip()
        first = out.splitlines()[0].strip()
        return int(first)
    except Exception:
        return None


class KurisuTTSEngine:
    """基于开源 starrydark/Makise_Kurisu_Qwen3_TTS 的本地牧濑红莉栖语音合成引擎。"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = None
        self.lock = threading.Lock()
        self.ready = False

    def load(self):
        model_id = self.cfg.get("kurisu_model_id", "starrydark/Makise_Kurisu_Qwen3_TTS")
        sync_windows_proxy()
        t0 = time.time()
        try:
            import types
            import torch
            from huggingface_hub import snapshot_download

            # 屏蔽 25Hz 旧分词器模块顶层 import sox 触发的外部 cmd 探测弹窗
            if "sox" not in sys.modules:
                sys.modules["sox"] = types.ModuleType("sox")

            from qwen_tts import Qwen3TTSModel

            local_path = model_id
            if not os.path.isdir(model_id):
                try:
                    local_path = snapshot_download(repo_id=model_id, local_files_only=True)
                    log(f"使用本地缓存模型目录: {local_path}")
                except Exception:
                    local_path = snapshot_download(
                        repo_id=model_id,
                        ignore_patterns=["training_code/*", "training_data/*", "training_logs/*", "eval/*", "*.png"],
                    )

            if torch.cuda.is_available():
                from transformers import BitsAndBytesConfig

                phys_free = _get_physical_free_vram_mib()
                if phys_free is None:
                    free_bytes, _ = torch.cuda.mem_get_info()
                    phys_free = int(free_bytes // (1024 * 1024))
                quant_pref = str(self.cfg.get("kurisu_quant", "auto")).lower().strip()
                skip_mods = [
                    "speech_tokenizer",
                    "code_predictor",
                    "speaker_encoder",
                    "codec_head",
                    "lm_head",
                ]

                if quant_pref == "auto":
                    if phys_free >= 4500:
                        chosen = "bf16"
                    else:
                        chosen = "nf4"
                else:
                    chosen = quant_pref

                log(
                    f"检测到真实物理空闲显存 {phys_free} MiB，Qwen3-TTS 选用 {chosen.upper()} + SDPA 模式"
                )
                if chosen == "bf16":
                    self.model = Qwen3TTSModel.from_pretrained(
                        local_path,
                        device_map="cuda",
                        dtype=torch.bfloat16,
                        attn_implementation="sdpa",
                    )
                elif chosen == "int8":
                    bnb_cfg = BitsAndBytesConfig(
                        load_in_8bit=True,
                        llm_int8_skip_modules=skip_mods,
                    )
                    self.model = Qwen3TTSModel.from_pretrained(
                        local_path,
                        device_map="cuda",
                        dtype=torch.bfloat16,
                        attn_implementation="sdpa",
                        quantization_config=bnb_cfg,
                    )
                else:
                    bnb_cfg = BitsAndBytesConfig(
                        load_in_4bit=True,
                        bnb_4bit_quant_type="nf4",
                        bnb_4bit_use_double_quant=True,
                        bnb_4bit_compute_dtype=torch.bfloat16,
                        llm_int8_skip_modules=skip_mods,
                    )
                    self.model = Qwen3TTSModel.from_pretrained(
                        local_path,
                        device_map="cuda",
                        dtype=torch.bfloat16,
                        attn_implementation="sdpa",
                        quantization_config=bnb_cfg,
                    )
                self.active_quant = chosen
            else:
                self.model = Qwen3TTSModel.from_pretrained(
                    local_path,
                    device_map="cpu",
                    dtype=torch.float32,
                )
                self.active_quant = "cpu"
            self.ready = True
            alloc_mb = (
                torch.cuda.memory_allocated() / 1048576
                if torch.cuda.is_available()
                else 0.0
            )
            log(
                f"牧濑红莉栖 Qwen3-TTS ({self.active_quant}) 模型加载完成，耗时 {time.time() - t0:.2f}s，显存占用 {alloc_mb:.0f} MiB"
            )
        except Exception as e:
            log(f"[警告] 牧濑红莉栖 Qwen3-TTS 加载异常，将回退备用语音: {e}")
            self.ready = False

    def synthesize_to_wav(self, text: str, out_wav_path: str, speaker: str | None = None) -> bool:
        if not self.ready or self.model is None:
            return False
        spk = speaker or self.cfg.get("kurisu_speaker", "amadeus")
        lang = self.cfg.get("kurisu_language", "Chinese")
        with self.lock:
            try:
                import torch

                max_toks = min(420, max(72, len(text) * 10 + 48))
                wavs, sr = self.model.generate_custom_voice(
                    text=text,
                    speaker=spk,
                    language=lang,
                    max_new_tokens=max_toks,
                    do_sample=True,
                    temperature=0.9,
                    top_k=50,
                    repetition_penalty=1.05,
                )
                audio = np.asarray(wavs[0], dtype=np.float32)
                audio = normalize_tts_audio(audio, self.cfg)
                sf.write(out_wav_path, audio, sr)
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                return True
            except Exception as e:
                log(f"[红莉栖 TTS 合成异常] {e}")
                return False

    def get_or_create_preset(self, key: str, speaker: str | None = None) -> str | None:
        spk = speaker or self.cfg.get("kurisu_speaker", "amadeus")
        wav_path = os.path.join(CACHE_DIR, f"{spk}_{key}.wav")
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 1024:
            return wav_path
        text = PRESET_LINES.get(key)
        if not text:
            return None
        if self.synthesize_to_wav(text, wav_path, speaker=spk):
            return wav_path
        return None

    def prewarm_presets_background(self):
        def _warm():
            spk = self.cfg.get("kurisu_speaker", "amadeus")
            for k in PRESET_LINES:
                if not self.ready:
                    return
                p = os.path.join(CACHE_DIR, f"{spk}_{k}.wav")
                if not (os.path.exists(p) and os.path.getsize(p) > 1024):
                    self.get_or_create_preset(k, speaker=spk)
            log(f"牧濑红莉栖 ({spk}) 常用固定语音缓存预热完毕。")

        threading.Thread(target=_warm, daemon=True).start()


class GPTSoVITSKurisuEngine:
    """基于开源 FishelKET/KurisuMakiseTTS (GPT-SoVITS v5turbo/v5dev, 48kHz) 的牧濑红莉栖本地语音引擎。"""

    REF_PRESETS = {
        "ref1": (
            "ref1.wav",
            "あなたに会いに来たの、岡部凛太郎さん。じゃなくて…",
            "温柔略傲娇 (ref1)",
        ),
        "ref2": (
            "ref2.wav",
            "そうです。私が死んだのを見たっていうのが事実なのか。",
            "冷静知性 (ref2)",
        ),
        "ref3": (
            "ref3.wav",
            "でも、今のあなたの振る舞いで理解した。どうやら単なるセクハラだったみたい。",
            "毒舌吐槽 (ref3)",
        ),
    }

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pipeline = None
        self.lock = threading.Lock()
        self._prio_lock = threading.Lock()
        self._live_waiting = 0
        self._prewarm_gen = 0
        self.ready = False
        self.gsv_dir = os.path.join(BASE_DIR, "GPT-SoVITS")
        self.ref_dir = os.path.join(
            self.gsv_dir, "GPT_SoVITS", "pretrained_models", "kurisu", "ref_audio"
        )
        self.pro_ref_dir = os.path.join(
            self.gsv_dir, "GPT_SoVITS", "pretrained_models", "kurisu_pro", "ref_audio"
        )
        refs_json = os.path.join(self.pro_ref_dir, "refs_pro.json")
        if os.path.exists(refs_json):
            try:
                with open(refs_json, "r", encoding="utf-8") as f:
                    self.pro_refs = json.load(f)
            except Exception:
                self.pro_refs = {}
        else:
            self.pro_refs = {}

    def _get_active_variant(self) -> str:
        variant = self.cfg.get("gsv_variant", "ja_pure_v5dev")
        if variant not in ("v5turbo", "v5dev", "pro_v5dev", "ja_pure_v5dev"):
            ja_yaml = os.path.join(
                self.gsv_dir, "GPT_SoVITS", "configs", "tts_infer_kurisu_ja_pure_v5dev.yaml"
            )
            pro_yaml = os.path.join(
                self.gsv_dir, "GPT_SoVITS", "configs", "tts_infer_kurisu_pro_v5dev.yaml"
            )
            if os.path.exists(ja_yaml):
                variant = "ja_pure_v5dev"
            elif os.path.exists(pro_yaml):
                variant = "pro_v5dev"
            else:
                variant = "v5turbo"
        return variant

    def _get_active_ref(self, speaker: str | None = None) -> tuple[str, str, str, str]:
        variant = self._get_active_variant()
        if variant == "ja_pure_v5dev":
            default_ref = "ja_ref2"
        elif variant == "pro_v5dev" and "zh_warm" in self.pro_refs:
            default_ref = "zh_warm"
        else:
            default_ref = "ref1"
        ref_id = speaker or self.cfg.get("gsv_ref_style", default_ref)
        if ref_id in ("ja_ref1", "ja_ref2", "ja_ref3"):
            base_k = ref_id.replace("ja_", "")
            fname, ptext, _ = self.REF_PRESETS[base_k]
            return ref_id, os.path.join(self.ref_dir, fname), ptext, "ja"
        if ref_id in self.pro_refs:
            meta = self.pro_refs[ref_id]
            return ref_id, os.path.join(self.pro_ref_dir, meta["file"]), meta["text"], "zh"
        if ref_id in self.REF_PRESETS:
            fname, ptext, _ = self.REF_PRESETS[ref_id]
            return ref_id, os.path.join(self.ref_dir, fname), ptext, "ja"
        if variant == "ja_pure_v5dev":
            fname, ptext, _ = self.REF_PRESETS["ref2"]
            return "ja_ref2", os.path.join(self.ref_dir, fname), ptext, "ja"
        if variant == "pro_v5dev" and "zh_warm" in self.pro_refs:
            meta = self.pro_refs["zh_warm"]
            return "zh_warm", os.path.join(self.pro_ref_dir, meta["file"]), meta["text"], "zh"
        fname, ptext, _ = self.REF_PRESETS["ref1"]
        return "ref1", os.path.join(self.ref_dir, fname), ptext, "ja"

    def load(self):
        t0 = time.time()
        variant = self._get_active_variant()
        cfg_rel = f"GPT_SoVITS/configs/tts_infer_kurisu_{variant}.yaml"
        orig_cwd = os.getcwd()
        try:
            import torch
            import torchaudio

            # torchaudio 2.11+ 默认走 torchcodec，使用 soundfile 兼容垫片免额外依赖
            if not getattr(torchaudio.load, "_amadeus_sf_patched", False):
                def _sf_load(path, *args, **kwargs):
                    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
                    return torch.from_numpy(data.T.copy()), sr

                _sf_load._amadeus_sf_patched = True
                torchaudio.load = _sf_load

            gsv_sub = os.path.join(self.gsv_dir, "GPT_SoVITS")
            if self.gsv_dir not in sys.path:
                sys.path.insert(0, self.gsv_dir)
            if gsv_sub not in sys.path:
                sys.path.insert(0, gsv_sub)

            os.chdir(self.gsv_dir)
            from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

            tts_cfg = TTS_Config(cfg_rel)
            self.pipeline = TTS(tts_cfg)
            self.ready = True
            alloc_mb = (
                torch.cuda.memory_allocated() / 1048576
                if torch.cuda.is_available()
                else 0.0
            )
            log(
                f"牧濑红莉栖 GPT-SoVITS ({variant}, 48kHz) 加载完成，耗时 {time.time() - t0:.2f}s，显存占用 {alloc_mb:.0f} MiB"
            )
        except Exception as e:
            log(f"[警告] GPT-SoVITS ({variant}) 加载失败，将回退备用语音: {e}")
            self.ready = False
        finally:
            try:
                os.chdir(orig_cwd)
            except Exception:
                pass

    def synthesize_to_wav(
        self,
        text: str,
        out_wav_path: str,
        speaker: str | None = None,
        is_prewarm: bool = False,
        text_lang: str | None = None,
    ) -> bool:
        if not self.ready or self.pipeline is None:
            return False
        variant = self._get_active_variant()
        ref_id, ref_path, prompt_text, prompt_lang = self._get_active_ref(speaker)
        if not os.path.exists(ref_path):
            log(f"[GPT-SoVITS 警告] 缺少参考音频: {ref_path}")
            return False

        if not text_lang:
            out_pref = str(self.cfg.get("tts_output_lang", "ja" if variant == "ja_pure_v5dev" else "zh")).lower()
            text_lang = "ja" if (out_pref == "ja" or variant == "ja_pure_v5dev") else "zh"

        speed = float(self.cfg.get("gsv_speed_factor", 1.0))
        frag_interval = float(self.cfg.get("gsv_fragment_interval", 0.22))
        if variant == "v5turbo":
            sample_steps = 4
            cache_dit = "off"
        else:
            sample_steps = int(self.cfg.get("gsv_sample_steps", 16))
            cache_dit = str(self.cfg.get("gsv_cache_dit", "auto"))
        req = {
            "text": text,
            "text_lang": text_lang,
            "ref_audio_path": ref_path,
            "prompt_text": prompt_text,
            "prompt_lang": prompt_lang,
            "text_split_method": "cut5",
            "batch_size": 1,
            "fragment_interval": frag_interval,
            "speed_factor": speed,
            "parallel_infer": True,
            "use_cuda_graph": bool(self.cfg.get("gsv_use_cuda_graph", False)),
            "sample_steps": sample_steps,
            "cache_dit": cache_dit,
        }
        if not is_prewarm:
            with self._prio_lock:
                self._live_waiting += 1
        try:
            with self.lock:
                orig_cwd = os.getcwd()
                try:
                    import torch

                    os.chdir(self.gsv_dir)
                    cb = getattr(self, "on_tts_busy", None)
                    if cb is not None:
                        try:
                            cb(True)
                        except Exception:
                            pass
                    chunks = []
                    sr = 48000
                    for s, a in self.pipeline.run(req):
                        sr = s
                        if a is not None and len(a) > 0:
                            chunks.append(a)
                    if not chunks:
                        return False
                    audio = np.concatenate(chunks)
                    if audio.dtype == np.int16:
                        audio_f = audio.astype(np.float32) / 32768.0
                    else:
                        audio_f = audio.astype(np.float32)
                    audio_f = normalize_tts_audio(audio_f, self.cfg)
                    sf.write(out_wav_path, audio_f, sr)
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                    return True
                except Exception as e:
                    log(f"[GPT-SoVITS 合成异常 ({ref_id})] {e}")
                    return False
                finally:
                    cb = getattr(self, "on_tts_busy", None)
                    if cb is not None:
                        try:
                            cb(False)
                        except Exception:
                            pass
                    try:
                        os.chdir(orig_cwd)
                    except Exception:
                        pass
        finally:
            if not is_prewarm:
                with self._prio_lock:
                    self._live_waiting = max(0, self._live_waiting - 1)

    def get_or_create_preset(
        self, key: str, speaker: str | None = None, is_prewarm: bool = False
    ) -> str | None:
        variant = self._get_active_variant()
        ref_id, _, _, _ = self._get_active_ref(speaker)
        use_ja = (
            str(self.cfg.get("tts_output_lang", "ja" if variant == "ja_pure_v5dev" else "zh")).lower() == "ja"
            or variant == "ja_pure_v5dev"
        )
        wav_path = os.path.join(CACHE_DIR, f"gsv_{variant}_{ref_id}_{key}.wav")
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 1024:
            return wav_path
        text = PRESET_LINES_JA.get(key) if use_ja else PRESET_LINES.get(key)
        if not text:
            text = PRESET_LINES.get(key)
        if not text:
            return None
        t_lang = "ja" if use_ja else "zh"
        if self.synthesize_to_wav(text, wav_path, speaker=ref_id, is_prewarm=is_prewarm, text_lang=t_lang):
            return wav_path
        return None

    def get_or_create_thinking_cue(
        self, key: str, speaker: str | None = None, is_prewarm: bool = False
    ) -> str | None:
        variant = self._get_active_variant()
        ref_id, _, _, _ = self._get_active_ref(speaker)
        wav_path = os.path.join(CACHE_DIR, f"gsv_{variant}_{ref_id}_{key}.wav")
        if os.path.exists(wav_path) and os.path.getsize(wav_path) > 1024:
            try:
                dur = sf.info(wav_path).duration
                if 0.25 <= dur <= 2.8:
                    return wav_path
                os.remove(wav_path)
            except Exception:
                pass
        text = THINKING_CUES_JA.get(key)
        if not text:
            return None
        if self.synthesize_to_wav(text, wav_path, speaker=ref_id, is_prewarm=is_prewarm, text_lang="ja"):
            try:
                dur = sf.info(wav_path).duration
                if 0.25 <= dur <= 2.8:
                    return wav_path
                log(f"[思考气音缓存校验淘汰] {key} 时长异常 ({dur:.2f}s)，已移除。")
                os.remove(wav_path)
            except Exception:
                pass
        return None

    def get_cached_thinking_cue(self) -> str | None:
        """非阻塞随机返回已缓存且时长合法的日语思考气音 wav，绝不在实时对话时触发合成。"""
        variant = self._get_active_variant()
        ref_id, _, _, _ = self._get_active_ref()
        valid: list[str] = []
        for k in THINKING_CUES_JA:
            p = os.path.join(CACHE_DIR, f"gsv_{variant}_{ref_id}_{k}.wav")
            if os.path.exists(p) and os.path.getsize(p) > 1024:
                try:
                    dur = sf.info(p).duration
                    if 0.25 <= dur <= 2.8:
                        valid.append(p)
                except Exception:
                    pass
        if not valid:
            return None
        return random.choice(valid)

    def prewarm_presets_background(self):
        with self._prio_lock:
            self._prewarm_gen += 1
            my_gen = self._prewarm_gen

        def _warm():
            variant = self._get_active_variant()
            ref_id, _, _, _ = self._get_active_ref()
            for k in PRESET_LINES:
                if not self.ready:
                    return
                with self._prio_lock:
                    if my_gen != self._prewarm_gen:
                        return
                p = os.path.join(CACHE_DIR, f"gsv_{variant}_{ref_id}_{k}.wav")
                if not (os.path.exists(p) and os.path.getsize(p) > 1024):
                    while self.ready:
                        with self._prio_lock:
                            if my_gen != self._prewarm_gen:
                                return
                            live_busy = self._live_waiting > 0
                        if not live_busy:
                            break
                        time.sleep(0.2)
                    self.get_or_create_preset(k, speaker=ref_id, is_prewarm=True)
                    time.sleep(0.15)
            log(f"牧濑红莉栖 GPT-SoVITS ({variant}/{ref_id}) 常用固定语音缓存预热完毕。")

            use_ja = (
                str(self.cfg.get("tts_output_lang", "ja" if variant == "ja_pure_v5dev" else "zh")).lower() == "ja"
                or variant == "ja_pure_v5dev"
            )
            if use_ja:
                for k in THINKING_CUES_JA:
                    if not self.ready:
                        return
                    with self._prio_lock:
                        if my_gen != self._prewarm_gen:
                            return
                    p = os.path.join(CACHE_DIR, f"gsv_{variant}_{ref_id}_{k}.wav")
                    need = not (os.path.exists(p) and os.path.getsize(p) > 1024)
                    if not need:
                        try:
                            need = not (0.25 <= sf.info(p).duration <= 2.8)
                        except Exception:
                            need = True
                    if need:
                        while self.ready:
                            with self._prio_lock:
                                if my_gen != self._prewarm_gen:
                                    return
                                live_busy = self._live_waiting > 0
                            if not live_busy:
                                break
                            time.sleep(0.2)
                        self.get_or_create_thinking_cue(k, speaker=ref_id, is_prewarm=True)
                        time.sleep(0.15)
                log(f"牧濑红莉栖 GPT-SoVITS ({variant}/{ref_id}) 日语思考气音缓存预热完毕。")

        threading.Thread(target=_warm, daemon=True).start()


class AmadeusAssistant:
    def __init__(self):
        self.cfg = load_config()
        self.running = True
        self.paused = False
        self.is_speaking = False
        self.state = "listening"

        self.audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)
        self.manual_wake_event = threading.Event()
        self.stop_speaking_event = threading.Event()
        self.stream_restart_event = threading.Event()
        self._play_lock = threading.Lock()

        self.current_proc: subprocess.Popen | None = None
        self.proc_lock = threading.Lock()
        self.task_cancelled = False

        self.has_active_session = False
        self.last_task_ts = 0.0
        self.energy_threshold = float(self.cfg.get("min_energy_threshold", 0.0035))

        # AstrBot 聊天桥接 / 主动搭话 / 本地 TTS HTTP 服务状态
        self.last_interaction_ts = time.time()
        self.proactive_unanswered = 0
        self.next_proactive_ts = self._compute_next_proactive_ts()
        self.proactive_trigger_event = threading.Event()
        self._pending_proactive_text: str | None = None
        self._pending_proactive_lock = threading.Lock()
        self.tts_httpd: ThreadingHTTPServer | None = None
        self.subtitle = BilingualSubtitleOverlay(self.cfg)
        self.stage_server = None
        self.stage_host_proc: subprocess.Popen | None = None
        try:
            from stage_server import AmadeusStageServer
            self.stage_server = AmadeusStageServer(
                host="127.0.0.1",
                port=int(self.cfg.get("stage_port", 9882)),
                outfit_mode=str(self.cfg.get("stage_outfit", "auto")),
                activity_mode=str(self.cfg.get("stage_activity", "auto")),
                logger=log,
            )
        except Exception as e:
            log(f"[Stage 初始化提示] {e}")

        self.tray: pystray.Icon | None = None
        self.whisper: WhisperModel | None = None
        self.sensevoice = None
        self.aec = None
        try:
            from aec_filter import SystemEchoCanceller
            self.aec = SystemEchoCanceller(
                enabled=bool(self.cfg.get("aec_enabled", True)),
                stream_delay_ms=int(self.cfg.get("aec_delay_ms", 40)),
                logger=log,
            )
        except Exception as e:
            log(f"[AEC 初始化提示] {e}")
        self.tts_engine_name = self.cfg.get("tts_engine", "gpt_sovits_kurisu")
        if self.tts_engine_name == "gpt_sovits_kurisu":
            self.kurisu_tts = GPTSoVITSKurisuEngine(self.cfg)
            if self.stage_server is not None:
                self.kurisu_tts.on_tts_busy = self.stage_server.set_tts_busy
            pygame.mixer.init(frequency=48000, channels=1)
        else:
            self.kurisu_tts = KurisuTTSEngine(self.cfg)
            pygame.mixer.init(frequency=24000, channels=1)
        self.chimes = {
            "wake": pygame.mixer.Sound(file=io.BytesIO(make_chime_wav([(587.33, 0.07), (880.0, 0.12)]))),
            "done": pygame.mixer.Sound(file=io.BytesIO(make_chime_wav([(659.25, 0.08), (987.77, 0.12)], 0.17))),
            "close": pygame.mixer.Sound(file=io.BytesIO(make_chime_wav([(587.33, 0.08), (440.0, 0.11)], 0.15))),
            "think": pygame.mixer.Sound(file=io.BytesIO(make_chime_wav([(523.25, 0.05), (659.25, 0.07)], 0.11))),
        }

    def _sync_stage_state(self):
        if not self.stage_server:
            return
        st_map = {
            "listening": "idle",
            "command": "listening",
            "working": "thinking",
            "paused": "idle",
        }
        self.stage_server.push_state(st_map.get(self.state, "idle"))

    def set_state(self, new_state: str):
        self.state = new_state
        self._sync_stage_state()
        if self.tray:
            if self.tts_engine_name == "gpt_sovits_kurisu":
                spk = f"v5:{self.cfg.get('gsv_ref_style', 'ref1')}"
            else:
                spk = self.cfg.get("kurisu_speaker", "amadeus")
            titles = {
                "listening": f"Amadeus (牧濑红莉栖:{spk}) - 正在监听唤醒词",
                "command": "Amadeus - 正在听取你的指令...",
                "working": "Amadeus - 正在操控电脑执行任务...",
                "paused": "Amadeus - 已暂停语音监听",
            }
            try:
                self.tray.icon = create_tray_icon(new_state)
                self.tray.title = titles.get(new_state, "Amadeus 语音助手")
            except Exception:
                pass

    def drain_audio_queue(self):
        while not self.audio_queue.empty():
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                break

    def play_chime(self, name: str):
        self.is_speaking = True
        try:
            snd = self.chimes.get(name)
            if snd:
                ch = snd.play()
                while ch and ch.get_busy():
                    time.sleep(0.03)
        except Exception:
            pass
        finally:
            time.sleep(0.15)
            self.drain_audio_queue()
            self.is_speaking = False

    def _play_audio_file(self, path: str):
        with self._play_lock:
            lip_stop = None
            try:
                latest = load_config()
                vol = float(latest.get("tts_playback_volume", 1.0))
                pygame.mixer.music.set_volume(min(1.0, max(0.05, vol)))
            except Exception:
                pass
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            if self.stage_server:
                lip_stop = self.stage_server.start_lipsync_for_wav(path, self.stop_speaking_event)
            try:
                while pygame.mixer.music.get_busy():
                    if self.stop_speaking_event.is_set() or not self.running:
                        pygame.mixer.music.stop()
                        break
                    time.sleep(0.04)
            finally:
                if lip_stop is not None:
                    lip_stop.set()
                if self.stage_server:
                    self.stage_server.stop_lipsync()
                pygame.mixer.music.unload()

    def _play_thinking_cue_async(self) -> threading.Thread | None:
        """收到用户聊天后 0ms 异步播放极短日语思考气音或柔和提示音，消除等待空白感。"""
        mode = str(self.cfg.get("thinking_cue_mode", "voice")).lower().strip()
        if mode == "off":
            return None

        def _worker():
            with self._play_lock:
                if self.stop_speaking_event.is_set() or not self.running:
                    return
                try:
                    wav = None
                    if mode == "voice" and self.kurisu_tts.ready and hasattr(self.kurisu_tts, "get_cached_thinking_cue"):
                        wav = self.kurisu_tts.get_cached_thinking_cue()
                    if wav and os.path.exists(wav):
                        lip_stop = None
                        try:
                            latest = load_config()
                            vol = float(latest.get("tts_playback_volume", 1.0))
                            pygame.mixer.music.set_volume(min(1.0, max(0.05, vol * 0.92)))
                        except Exception:
                            pass
                        if self.stage_server:
                            self.stage_server.push_state("thinking")
                        pygame.mixer.music.load(wav)
                        pygame.mixer.music.play()
                        if self.stage_server:
                            lip_stop = self.stage_server.start_lipsync_for_wav(wav, self.stop_speaking_event)
                        try:
                            while pygame.mixer.music.get_busy():
                                if self.stop_speaking_event.is_set() or not self.running:
                                    pygame.mixer.music.stop()
                                    break
                                time.sleep(0.04)
                        finally:
                            if lip_stop is not None:
                                lip_stop.set()
                            if self.stage_server:
                                self.stage_server.stop_lipsync()
                            pygame.mixer.music.unload()
                    else:
                        snd = self.chimes.get("think")
                        if snd:
                            ch = snd.play()
                            while ch and ch.get_busy():
                                if self.stop_speaking_event.is_set() or not self.running:
                                    snd.stop()
                                    break
                                time.sleep(0.03)
                except Exception as e:
                    log(f"[思考过渡音提示] {e}")

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return t

    def _show_subtitles(self, zh: str, ja: str = ""):
        """舞台在线时仅显示舞台内置双语字幕，舞台关闭/离线时自动回退桌面悬浮字幕条，彻底避免两条字幕重叠。"""
        if not self.cfg.get("subtitle_enabled", True):
            return
        stage_active = bool(
            self.cfg.get("stage_enabled", True)
            and self.stage_server
            and len(getattr(self.stage_server, "_clients", ())) > 0
        )
        if stage_active:
            self.subtitle.hide_now()
            self.stage_server.push_subtitle(zh, ja, True)
        else:
            self.subtitle.show(zh, ja)

    def speak_preset(self, preset_key: str):
        """优先播放预合成的牧濑红莉栖零延迟本地缓存语音，并同步显示双语字幕。"""
        text = PRESET_LINES.get(preset_key, "")
        ja_text = PRESET_LINES_JA.get(preset_key, "")
        use_ja = (
            str(self.cfg.get("tts_output_lang", "zh")).lower() == "ja"
            or self.cfg.get("gsv_variant") == "ja_pure_v5dev"
        )
        if self.kurisu_tts.ready:
            self.is_speaking = True
            self.stop_speaking_event.clear()
            try:
                wav_path = self.kurisu_tts.get_or_create_preset(preset_key)
                if wav_path and os.path.exists(wav_path):
                    log(f"[Amadeus 红莉栖播报(缓存)] {text}")
                    self._show_subtitles(text, ja_text if use_ja else "")
                    if self.stage_server:
                        self.stage_server.push_state("speaking")
                        self.stage_server.push_emotion(self.stage_server.infer_emotion(text))
                    self._play_audio_file(wav_path)
                    return
            except Exception as e:
                log(f"[缓存播放回退] {e}")
            finally:
                if self.cfg.get("subtitle_enabled", True):
                    self.subtitle.schedule_hide(3.5)
                if self.stage_server:
                    if self.state in ("listening", "paused"):
                        self.stage_server.push_subtitle("", "", False)
                    self._sync_stage_state()
                time.sleep(0.28)
                self.drain_audio_queue()
                self.is_speaking = False
        if text:
            self.speak(text)

    def speak(self, text: str):
        clean = clean_for_tts(text)
        if not clean:
            return
        log(f"[Amadeus 红莉栖播报] {clean}")
        self.is_speaking = True
        self.stop_speaking_event.clear()
        temp_files: list[str] = []
        shown_sub = False
        try:
            engine_name = self.cfg.get("tts_engine", "gpt_sovits_kurisu")
            if engine_name == "gpt_sovits_kurisu" and self.kurisu_tts.ready:
                sents = _split_for_pipeline(clean)
                if len(sents) >= 2:
                    sq: queue.Queue = queue.Queue()
                    for s in sents:
                        sq.put(s)
                    sq.put(None)
                    cnt = self._speak_sentences_pipelined(sq, time.time())
                    if cnt > 0:
                        shown_sub = True
                        return
                use_ja = (
                    str(self.cfg.get("tts_output_lang", "zh")).lower() == "ja"
                    or self.cfg.get("gsv_variant") == "ja_pure_v5dev"
                )
                synth_text = clean
                synth_lang = "zh"
                ja_sub = ""
                if use_ja:
                    ja_text = translate_zh_to_kurisu_ja(clean, self.cfg)
                    if ja_text:
                        synth_text = ja_text
                        synth_lang = "ja"
                        ja_sub = ja_text
                # 单句直接送入 GPT-SoVITS 合成
                fd, wpath = tempfile.mkstemp(suffix=".wav", prefix="amadeus_gsv_")
                os.close(fd)
                temp_files.append(wpath)
                if self.kurisu_tts.synthesize_to_wav(synth_text, wpath, text_lang=synth_lang):
                    self._show_subtitles(clean, ja_sub)
                    shown_sub = True
                    if self.stage_server:
                        self.stage_server.push_state("speaking")
                        self.stage_server.push_emotion(self.stage_server.infer_emotion(clean))
                    self._play_audio_file(wpath)
                    return
            elif engine_name == "qwen3_kurisu" and self.kurisu_tts.ready:
                # 彻底取消半句逗号硬切与边算边播队列：整句/整段连贯合成后一次性流畅播放
                if len(clean) <= 60:
                    fd, wpath = tempfile.mkstemp(suffix=".wav", prefix="amadeus_tts_")
                    os.close(fd)
                    temp_files.append(wpath)
                    if self.kurisu_tts.synthesize_to_wav(clean, wpath):
                        self._play_audio_file(wpath)
                        return
                else:
                    raw_sents = [
                        s.strip()
                        for s in re.split(r"(?<=[。！？!?])", clean)
                        if s.strip()
                    ]
                    if not raw_sents:
                        raw_sents = [clean]
                    combined_chunks: list[np.ndarray] = []
                    out_sr = 24000
                    for sent in raw_sents:
                        if self.stop_speaking_event.is_set() or not self.running:
                            return
                        fd, spath = tempfile.mkstemp(suffix=".wav", prefix="amadeus_seg_")
                        os.close(fd)
                        temp_files.append(spath)
                        if self.kurisu_tts.synthesize_to_wav(sent, spath):
                            seg_audio, seg_sr = sf.read(spath, dtype="float32")
                            out_sr = seg_sr
                            if combined_chunks:
                                # 完整句子间加入 0.18s 自然换气静音
                                combined_chunks.append(
                                    np.zeros(int(out_sr * 0.18), dtype=np.float32)
                                )
                            combined_chunks.append(seg_audio)
                    if combined_chunks:
                        fd, final_wpath = tempfile.mkstemp(
                            suffix=".wav", prefix="amadeus_full_"
                        )
                        os.close(fd)
                        temp_files.append(final_wpath)
                        sf.write(
                            final_wpath, np.concatenate(combined_chunks), out_sr
                        )
                        self._play_audio_file(final_wpath)
                        return

            # 备用回退：Edge-TTS -> 本地 SAPI
            sync_windows_proxy()
            fd, mp3_path = tempfile.mkstemp(suffix=".mp3", prefix="amadeus_edge_")
            os.close(fd)
            temp_files.append(mp3_path)
            voice = self.cfg.get("fallback_edge_voice", "zh-CN-XiaoxiaoNeural")
            log(f"[TTS 回退至 Edge-TTS] {voice}")
            asyncio.run(edge_tts.Communicate(clean, voice=voice, rate="+6%").save(mp3_path))
            self._play_audio_file(mp3_path)
        except Exception as e:
            log(f"[TTS 回退至本地 SAPI] {e}")
            try:
                safe = clean.replace("'", " ")
                subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-Command",
                        f"(New-Object -ComObject SAPI.SpVoice).Speak('{safe}') | Out-Null",
                    ],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    timeout=30,
                )
            except Exception:
                pass
        finally:
            if shown_sub:
                self.subtitle.schedule_hide(4.0)
            for tf in temp_files:
                if os.path.exists(tf):
                    try:
                        os.remove(tf)
                    except Exception:
                        pass
            time.sleep(0.30)
            self.drain_audio_queue()
            self.is_speaking = False

    def _init_whisper(self, w_model: str, device: str, compute_type: str, **kwargs) -> WhisperModel:
        try:
            return WhisperModel(
                w_model,
                device=device,
                compute_type=compute_type,
                local_files_only=True,
                **kwargs,
            )
        except Exception:
            sync_windows_proxy()
            return WhisperModel(
                w_model,
                device=device,
                compute_type=compute_type,
                local_files_only=False,
                **kwargs,
            )

    def load_models(self):
        # 1) 双引擎 CPU 语音识别（0 显存占用）：
        #    - 唤醒阶段优先保留 Faster-Whisper（英文唤醒词 "Amadeus" 最稳）
        #    - 指令/连续对话阶段优先使用 SenseVoiceSmall INT8（中文日常口语极准，单句 ~40ms）
        asr_engine = str(self.cfg.get("asr_engine", "sensevoice")).lower().strip()
        if asr_engine in ("sensevoice", "hybrid"):
            sv_dir = os.path.join(BASE_DIR, "models", "sense-voice")
            sv_model = os.path.join(sv_dir, "model.int8.onnx")
            sv_tokens = os.path.join(sv_dir, "tokens.txt")
            if os.path.isfile(sv_model) and os.path.isfile(sv_tokens):
                try:
                    import sherpa_onnx
                    t_sv = time.time()
                    self.sensevoice = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                        model=sv_model,
                        tokens=sv_tokens,
                        num_threads=6,
                        use_itn=True,
                        language="zh",
                        provider="cpu",
                    )
                    log(f"指令识别模型 (SenseVoiceSmall INT8) 已离线加载至 Ryzen CPU (0显存占用)，耗时 {time.time() - t_sv:.2f}s")
                except Exception as e:
                    log(f"[SenseVoice 加载失败，回退 Whisper] {e}")
                    self.sensevoice = None

        w_model = self.cfg.get("whisper_model", "small")
        w_dev = self.cfg.get("whisper_device", "cpu")
        t0 = time.time()
        if w_dev == "cuda":
            try:
                self.whisper = self._init_whisper(w_model, device="cuda", compute_type="float16")
                log(f"唤醒识别模型 ({w_model}) 已离线加载至 GPU，耗时 {time.time() - t0:.2f}s")
            except Exception:
                self.whisper = self._init_whisper(w_model, device="cpu", compute_type="int8", cpu_threads=6)
                log(f"唤醒识别模型 ({w_model}) 已回退加载至 CPU，耗时 {time.time() - t0:.2f}s")
        else:
            self.whisper = self._init_whisper(w_model, device="cpu", compute_type="int8", cpu_threads=6)
            log(f"唤醒识别模型 ({w_model}) 已离线加载至 Ryzen CPU (int8, 0显存占用)，耗时 {time.time() - t0:.2f}s")

        # 2) 加载牧濑红莉栖本地 TTS 模型并预热常用台词
        if self.cfg.get("tts_engine", "gpt_sovits_kurisu") in (
            "gpt_sovits_kurisu",
            "qwen3_kurisu",
        ):
            self.kurisu_tts.load()
            if self.kurisu_tts.ready:
                self.kurisu_tts.get_or_create_preset("wake_reply")
                self.kurisu_tts.prewarm_presets_background()

    @staticmethod
    def _preprocess_asr_audio(audio_16k: np.ndarray) -> np.ndarray:
        """去直流偏置 + 轻量高通滤波(~100Hz 去低频嗡嗡声) + 温和自动增益(AGC)。"""
        x = np.asarray(audio_16k, dtype=np.float32)
        if x.size == 0:
            return x
        x = x - float(np.mean(x))
        if x.size > 1:
            try:
                from scipy.signal import lfilter
                x = lfilter([0.96, -0.96], [1.0, -0.96], x).astype(np.float32)
            except Exception:
                pass
        peak = float(np.max(np.abs(x)))
        if 0.008 < peak < 0.65:
            gain = min(8.0, 0.65 / peak)
            x = x * gain
        return np.clip(x, -0.98, 0.98).astype(np.float32)

    def transcribe_audio(self, audio_16k: np.ndarray, mode: str = "wake") -> str:
        if len(audio_16k) < 4800:
            return ""
        proc = self._preprocess_asr_audio(audio_16k)

        # 指令/连续对话优先走 SenseVoiceSmall INT8（中文口语极准、~40ms、0 显存）
        if mode == "cmd" and self.sensevoice is not None:
            try:
                stream = self.sensevoice.create_stream()
                stream.accept_waveform(16000, proc)
                self.sensevoice.decode_stream(stream)
                raw = stream.result.text or ""
                text = re.sub(r"<\|[^|]+\|>", "", raw).strip()
                low = text.lower()
                for h in HALLUCINATION_PHRASES:
                    if h in low and len(text) <= len(h) + 6:
                        return ""
                return text
            except Exception as e:
                log(f"[SenseVoice 识别异常，回退 Whisper] {e}")

        if self.whisper is None:
            return ""
        try:
            beam = int(self.cfg.get("whisper_beam_size", 1))
            segments, _ = self.whisper.transcribe(
                proc,
                language="zh",
                initial_prompt=WHISPER_INITIAL_PROMPT,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 380, "speech_pad_ms": 250},
                condition_on_previous_text=False,
                no_speech_threshold=0.55,
                beam_size=beam,
            )
            valid_parts = []
            for seg in segments:
                # 过滤低置信度或高静音概率的 Whisper 幻觉片段，显著降低误触发
                if getattr(seg, "no_speech_prob", 0.0) > 0.45:
                    continue
                if getattr(seg, "avg_logprob", 0.0) < -1.05:
                    continue
                valid_parts.append(seg.text)
            text = "".join(valid_parts).strip()
            low = text.lower()
            for h in HALLUCINATION_PHRASES:
                if h in low and len(text) <= len(h) + 6:
                    return ""
            return text
        except Exception as e:
            log(f"[识别异常] {e}")
            return ""

    def calibrate_noise(self):
        self.drain_audio_queue()
        samples = []
        deadline = time.time() + 1.1
        while time.time() < deadline and len(samples) < 10:
            try:
                blk = self.audio_queue.get(timeout=0.2)
                samples.append(float(np.sqrt(np.mean(blk**2))))
            except queue.Empty:
                break
        min_t = float(self.cfg.get("min_energy_threshold", 0.0035))
        max_t = float(self.cfg.get("max_energy_threshold", 0.035))
        if samples:
            ambient = float(np.median(samples))
            self.energy_threshold = min(max_t, max(min_t, ambient * 3.5))
            log(f"环境底噪校准完成: ambient_rms={ambient:.6f} -> 触发阈值={self.energy_threshold:.6f}")
        else:
            self.energy_threshold = min_t

    def capture_utterance(
        self,
        silence_duration: float,
        wait_start_timeout: float | None,
        max_seconds: float,
        allow_manual_interrupt: bool = True,
    ) -> np.ndarray | None:
        pre_roll = collections.deque(maxlen=5)
        frames: list[np.ndarray] = []
        started = False
        silence_blocks = 0
        needed_silence_blocks = max(3, int(round(silence_duration / 0.1)))
        max_blocks = int(round(max_seconds / 0.1))
        t_begin = time.time()

        while self.running and not self.stream_restart_event.is_set():
            if self.paused:
                return None
            if allow_manual_interrupt and self.manual_wake_event.is_set():
                return None
            if not started and wait_start_timeout is not None:
                if time.time() - t_begin > wait_start_timeout:
                    return None
            try:
                block = self.audio_queue.get(timeout=0.15)
            except queue.Empty:
                continue

            if self.is_speaking:
                pre_roll.clear()
                continue

            rms = float(np.sqrt(np.mean(block**2)))
            eff_thr = self.energy_threshold
            if self.aec is not None and self.aec.ready and self.aec.enabled:
                # 电脑正在明显外放直播/视频时略抬高唤醒门槛，过滤残余回声空转
                far_rms = self.aec.last_far_rms
                if far_rms > 0.015:
                    eff_thr = max(eff_thr, min(0.032, far_rms * 0.22))
            if not started:
                pre_roll.append(block)
                if rms >= eff_thr:
                    started = True
                    frames.extend(pre_roll)
                    pre_roll.clear()
                    silence_blocks = 0
            else:
                frames.append(block)
                if rms < eff_thr * 0.82:
                    silence_blocks += 1
                    if silence_blocks >= needed_silence_blocks:
                        break
                else:
                    silence_blocks = 0
                if len(frames) >= max_blocks:
                    break

        if not started or len(frames) < 3:
            return None
        return np.concatenate(frames)

    def parse_wake_word(self, text: str) -> tuple[bool, str, str]:
        wake_words = [w.lower() for w in self.cfg.get("wake_words", ["amadeus"])]
        low = text.lower()
        best_idx = None
        best_len = 0
        matched_word = ""
        for w in wake_words:
            idx = low.find(w)
            if idx != -1 and (best_idx is None or idx < best_idx or (idx == best_idx and len(w) > best_len)):
                best_idx = idx
                best_len = len(w)
                matched_word = w
        # 仅当唤醒词出现在句首（前 6 个字符内，允许“嘿/喂 Amadeus”）时才触发，避免句子中间误唤醒
        if best_idx is None or best_idx > 6:
            return False, "", ""
        tail = text[best_idx + best_len :].lstrip(" \t，,。！!？?、：:；;—-~～")
        return True, tail, matched_word

    def is_cancel_phrase(self, text: str) -> bool:
        low = text.lower()
        return any(w.lower() in low for w in self.cfg.get("cancel_words", []))

    def is_reset_phrase(self, text: str) -> bool:
        low = text.lower()
        return any(w.lower() in low for w in self.cfg.get("reset_words", []))

    def abort_current_task(self):
        with self.proc_lock:
            proc = self.current_proc
            if proc and proc.poll() is None:
                self.task_cancelled = True
                log(f"[中断任务] 正在终止 agy 进程树 PID={proc.pid}...")
                try:
                    parent = psutil.Process(proc.pid)
                    for ch in parent.children(recursive=True):
                        try:
                            ch.kill()
                        except Exception:
                            pass
                    parent.kill()
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass

    def try_handle_self_volume(self, user_cmd: str) -> bool:
        """秒级原生处理针对 Amadeus 自身说话音量的调节请求，免去启动外部 Agent 改代码与重启。"""
        cmd = user_cmd.lower()
        is_self = any(k in cmd for k in ("你的声音", "自己的声音", "你声音", "说话声音", "语音声音", "播报声音"))
        if not is_self:
            return False
        up = any(k in cmd for k in ("大", "响", "高", "听不清", "太小", "太轻"))
        down = any(k in cmd for k in ("小", "轻", "低", "太响", "太大", "吵"))
        if not (up or down):
            return False

        cfg = load_config()
        cur_gain = float(cfg.get("tts_gain", 1.0))
        cur_vol = float(cfg.get("tts_playback_volume", 1.0))
        if up:
            if cur_vol < 1.0:
                new_vol = min(1.0, round(cur_vol + 0.25, 2))
                new_gain = round(min(2.5, cur_gain * 1.25), 2)
            else:
                new_vol = 1.0
                new_gain = round(min(2.5, cur_gain * 1.35), 2)
            msg = "好的，我已经把自己的说话音量又调高了一档，现在听起来清楚些了吗？"
        else:
            if cur_gain > 1.05:
                new_gain = round(max(0.5, cur_gain * 0.72), 2)
                new_vol = cur_vol
            else:
                new_gain = cur_gain
                new_vol = round(max(0.2, cur_vol * 0.72), 2)
            msg = "明白，我已经把自己的说话声音调轻了一些。"

        cfg["tts_gain"] = new_gain
        cfg["tts_playback_volume"] = new_vol
        save_config(cfg)
        self.cfg.update(cfg)
        self.kurisu_tts.cfg.update(cfg)
        log(f"[自身语音音量调节] tts_gain={cur_gain}->{new_gain}, playback_vol={cur_vol}->{new_vol}")
        self.play_chime("done")
        self.speak(msg)
        return True

    def execute_command(self, user_cmd: str):
        if self.is_reset_phrase(user_cmd):
            self.has_active_session = False
            self.speak_preset("reset_ok")
            return

        if self.try_handle_self_volume(user_cmd):
            self.set_state("paused" if self.paused else "listening")
            return

        log(f"[Amadeus 开始执行指令] {user_cmd}")
        self.set_state("working")
        self.task_cancelled = False

        try:
            latest_cfg = load_config()
            self.cfg["agy_model"] = latest_cfg.get("agy_model", "gemini-4-neon-high")
            self.cfg["keep_context_minutes"] = latest_cfg.get("keep_context_minutes", 15)
        except Exception:
            pass

        keep_mins = float(self.cfg.get("keep_context_minutes", 15))
        use_continue = self.has_active_session and (time.time() - self.last_task_ts < keep_mins * 60)

        agy_bin = self.cfg.get("agy_bin", "")
        agy_model = self.cfg.get("agy_model", "gemini-4-neon-high")

        prompt = (
            f"用户刚刚通过语音向你（Amadeus / 牧濑红莉栖）下达了电脑操作指令：「{user_cmd}」。\n"
            "请立即在当前 Windows 电脑上执行并完成该操作（可调用本目录 desktop_ctl.py 控制窗口、UI 控件、截图、鼠标、中文输入与系统音量，或用 PowerShell / Python 完成系统与文件操作）。"
            "完成后以牧濑红莉栖（Amadeus）自然干练的口吻，用 1 到 2 句、35 字以内的简短中文口语汇报结果，严禁输出任何 Markdown 符号。"
        )

        cmd_args = [agy_bin, "--dangerously-skip-permissions", "--model", agy_model]
        if use_continue:
            cmd_args.append("-c")
        cmd_args.extend(["-p", prompt])

        env = sync_windows_proxy()
        stdout_holder = {"out": "", "err": "", "code": -1}

        def _runner():
            try:
                proc = subprocess.Popen(
                    cmd_args,
                    cwd=BASE_DIR,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                with self.proc_lock:
                    self.current_proc = proc
                timeout_s = int(self.cfg.get("task_timeout_seconds", 300))
                out, err = proc.communicate(timeout=timeout_s)
                stdout_holder["out"] = (out or "").strip()
                stdout_holder["err"] = (err or "").strip()
                stdout_holder["code"] = proc.returncode
            except subprocess.TimeoutExpired:
                self.abort_current_task()
                stdout_holder["err"] = "任务执行超时"
            except Exception as e:
                stdout_holder["err"] = str(e)
            finally:
                with self.proc_lock:
                    self.current_proc = None

        worker = threading.Thread(target=_runner, daemon=True)
        worker.start()

        self.drain_audio_queue()
        while worker.is_alive() and self.running:
            if self.manual_wake_event.is_set():
                self.manual_wake_event.clear()
                self.abort_current_task()
                break
            clip = self.capture_utterance(
                silence_duration=0.75,
                wait_start_timeout=0.5,
                max_seconds=6.0,
                allow_manual_interrupt=True,
            )
            if clip is not None and worker.is_alive():
                heard = self.transcribe_audio(clip)
                if heard:
                    log(f"[执行期监听] {heard}")
                    if self.is_cancel_phrase(heard):
                        self.abort_current_task()
                        break
                    if self.parse_wake_word(heard)[0]:
                        self.speak_preset("busy_working")

        worker.join(timeout=3.0)

        if self.task_cancelled:
            self.play_chime("close")
            self.speak_preset("cancelled")
            self.set_state("paused" if self.paused else "listening")
            return

        out = stdout_holder["out"]
        err = stdout_holder["err"]
        log(f"[agy 返回码={stdout_holder['code']}] 输出: {out or err}")

        if stdout_holder["code"] == 0 and out:
            self.has_active_session = True
            self.last_task_ts = time.time()
            self.play_chime("done")
            self.speak(out)
        elif use_continue and not out:
            log("[会话续接为空，自动开启新会话重试]")
            self.has_active_session = False
            self.execute_command(user_cmd)
            return
        else:
            reply = out if out else f"执行时出了点状况：{err[:100]}"
            self.speak(reply)

        self.set_state("paused" if self.paused else "listening")

    def _compute_next_proactive_ts(self) -> float:
        mn = max(10.0, float(self.cfg.get("proactive_min_interval_minutes", 60)))
        mx = max(mn, float(self.cfg.get("proactive_max_interval_minutes", 150)))
        return time.time() + random.uniform(mn * 60.0, mx * 60.0)

    @staticmethod
    def _clean_text_for_tts(text: str) -> str:
        """清洗 QQ 风格文本中的 Markdown、URL、表情占位符和动作括号，保留自然口语。"""
        if not text:
            return ""
        s = str(text)
        s, _ = _strip_tool_call_json(s)
        s = re.sub(r"```[\s\S]*?```", " ", s)
        s = re.sub(r"`([^`]*)`", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = re.sub(r"https?://\S+", "", s)
        s = re.sub(r"\[(?:图片|表情|语音|视频|文件|动画表情|emoji|CQ:[^\]]*|sticker[^\]]*|meme[^\]]*)\]", "", s, flags=re.I)
        s = re.sub(r"[\*\#\_\>\~\|\^]+", "", s)
        # 移除短括号动作描写，如 (轻笑) / （叹气）
        s = re.sub(r"[（(][^（）()\n]{1,12}[）)]", "", s)
        # 过滤部分常见 emoji / 图形符号
        s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

    @staticmethod
    def _is_pc_control_command(text: str) -> bool:
        """区分电脑操控/查资料指令与日常聊天。"""
        low = text.lower().strip()
        keywords = (
            "打开", "关闭", "关掉", "启动", "音量", "静音", "截图", "截屏",
            "点击", "双击", "右键", "输入", "打字", "搜索", "搜一下", "查一下", "查下",
            "天气", "几点", "时间", "帮我写", "写代码", "改代码", "新建", "删除",
            "整理", "文件", "桌面", "浏览器", "音乐", "播放", "暂停", "切歌",
            "下一首", "上一首", "窗口", "最小化", "最大化", "关机", "重启", "锁屏",
            "休眠", "显存", "显卡", "进程", "任务", "下载", "记事本", "计算器",
            "终端", "目录", "网站", "网页", "屏幕", "帮我开", "帮我关", "帮我调",
            "帮我改", "帮我做", "帮我找", "帮我发", "帮我算", "换个歌", "放首歌",
            "打开一下", "开一下", "关一下", "调大", "调小", "声音", "硬盘", "内存",
            "cpu", "gpu", "qq音乐", "微信", "bilibili", "b站", "steam",
        )
        return any(k in low for k in keywords)

    @staticmethod
    def _is_followup_exit(text: str) -> bool:
        s = text.strip(" \t，,。！!？?~～").lower()
        exits = ("先这样", "没事了", "拜拜", "再见", "好了", "回待命", "不聊了", "去忙了", "谢谢你", "谢谢")
        return s in exits or (len(s) <= 8 and any(e in s for e in exits))

    @staticmethod
    def _get_user_idle_seconds() -> float:
        try:
            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                tick = ctypes.windll.kernel32.GetTickCount()
                return max(0.0, ((tick - lii.dwTime) & 0xFFFFFFFF) / 1000.0)
        except Exception:
            pass
        return 0.0

    @staticmethod
    def _is_workstation_locked() -> bool:
        try:
            hdesk = ctypes.windll.user32.OpenInputDesktop(0, False, 0x0100)
            if not hdesk:
                return True
            ctypes.windll.user32.CloseDesktop(hdesk)
            return False
        except Exception:
            return False

    def _chat_with_astrbot(self, user_text: str, is_proactive: bool = False) -> str | None:
        if not self.cfg.get("astrbot_enabled", True):
            return None
        api_base = str(self.cfg.get("astrbot_api_base", "http://127.0.0.1:6185")).rstrip("/")
        api_key = str(self.cfg.get("astrbot_api_key", "")).strip()
        username = str(self.cfg.get("astrbot_username", "user")).strip()
        session_id = str(self.cfg.get("astrbot_session_id", "desk-pet")).strip()
        timeout = float(self.cfg.get("astrbot_timeout_seconds", 45))
        if not api_key:
            log("[AstrBot 提示] 未配置 astrbot_api_key，回退至本地流程。")
            return None

        if is_proactive:
            now_s = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            msg = (
                f"[桌面语音主动搭话 | 当前时间 {now_s} | 连续未回应 {self.proactive_unanswered} 次]\n"
                "现在你在用户电脑桌面旁边通过语音主动找他搭话。请结合你们最近聊过的话题或记忆，"
                "自然地说 1 到 2 句简短口语开场白（40字以内，不要Markdown、不要表情符号、不要括号动作）。"
            )
        else:
            msg = (
                "[桌面实时语音对话：请用1到2句简短自然的简体中文口语直接回复，45字以内，"
                "不要输出Markdown、表情符号、动作括号或图片标记]\n"
                f"{user_text}"
            )

        payload = json.dumps(
            {
                "username": username,
                "session_id": session_id,
                "message": msg,
                "enable_streaming": True,
                "flags": {"enable_reasoning": False},
            },
            ensure_ascii=False,
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{api_base}/api/v1/chat",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        t0 = time.time()
        parts: list[str] = []
        complete_text: str | None = None
        try:
            with opener.open(req, timeout=timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        evt = json.loads(data_str)
                    except Exception:
                        continue
                    etype = str(evt.get("type", "")).lower()
                    if etype in ("heartbeat", "end", "reasoning", "think", "session_id"):
                        continue
                    if etype == "error":
                        log(f"[AstrBot 聊天返回错误] {evt.get('data')}")
                        return None
                    if etype == "plain":
                        val = evt.get("data", "")
                        if isinstance(val, str) and val:
                            parts.append(val)
                        elif isinstance(val, dict) and isinstance(val.get("text"), str):
                            parts.append(val["text"])
                    elif etype == "complete":
                        d = evt.get("data")
                        if isinstance(d, str) and d.strip():
                            complete_text = d.strip()
                        elif isinstance(d, list):
                            c = "".join(
                                str(x.get("text", ""))
                                for x in d
                                if isinstance(x, dict) and x.get("type") == "plain"
                            ).strip()
                            if c:
                                complete_text = c
            reply = ("".join(parts).strip() or (complete_text or "")).strip()
            reply, _ = _strip_tool_call_json(reply)
            reply = reply.strip()
            # 过滤部分模型偶发混入 plain 流的英文思考草稿前导段（如 **Structuring response**\n\n...）
            if "\n\n" in reply:
                blocks = [b.strip() for b in re.split(r"\n\s*\n", reply) if b.strip()]
                zh_blocks = [b for b in blocks if re.search(r"[\u4e00-\u9fff]", b)]
                if zh_blocks:
                    reply = " ".join(zh_blocks)
            log(f"[AstrBot 聊天回复 {time.time() - t0:.2f}s] {reply}")
            if self.stage_server and reply:
                self.stage_server.sync_activity_from_text(reply)
            return reply or None
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", errors="ignore")[:240]
            except Exception:
                body = ""
            log(f"[AstrBot HTTP 错误 {e.code}] {body}")
            return None
        except Exception as e:
            log(f"[AstrBot 连接异常，回退本地流程] {e}")
            return None

    def _followup_chat_loop(self, from_proactive: bool = False):
        """回复结束后开启短暂免唤醒连续聊天窗口，可直接接话（单线程安全消费 audio_queue）。"""
        base_win = float(self.cfg.get("chat_followup_seconds", 15.0))
        win_sec = min(10.0, base_win) if from_proactive else base_win
        if win_sec <= 0:
            return
        while self.running and not self.paused and not self.stream_restart_event.is_set():
            if self.manual_wake_event.is_set():
                break
            self.set_state("command")
            self.drain_audio_queue()
            clip = self.capture_utterance(
                silence_duration=float(self.cfg.get("silence_duration_cmd", 1.0)),
                wait_start_timeout=win_sec,
                max_seconds=float(self.cfg.get("max_record_seconds", 25.0)),
                allow_manual_interrupt=True,
            )
            if clip is None:
                break
            cmd = self.transcribe_audio(clip, mode="cmd").strip(" \t，,。！!？?")
            if not cmd:
                break
            core_cmd = re.sub(r"[\s，,。！!？?、~～…\.]+", "", cmd)
            if len(core_cmd) < 2:
                log(f"[连续对话忽略过短杂音] {cmd!r}")
                break
            log(f"[连续对话识别] {cmd!r}")
            self.proactive_unanswered = 0
            self.last_interaction_ts = time.time()
            if self._is_followup_exit(cmd):
                self.play_chime("close")
                break
            if self.is_cancel_phrase(cmd):
                self.play_chime("close")
                self.speak_preset("cancelled")
                break
            keep_going = self._handle_user_utterance(cmd, from_inline=False, from_followup=True)
            if not keep_going:
                break
        self.set_state("paused" if self.paused else "listening")

    def _speak_sentences_pipelined(
        self,
        sentence_q: queue.Queue,
        start_ts: float,
        thinking_thread: threading.Thread | None = None,
    ) -> int:
        """分句流水线：边收句边翻译边合成边播，将后续句子合成时间藏进首句播放时间里。"""
        play_q: queue.Queue = queue.Queue(maxsize=4)
        temp_files: list[str] = []
        temp_lock = threading.Lock()
        use_ja = (
            str(self.cfg.get("tts_output_lang", "zh")).lower() == "ja"
            or self.cfg.get("gsv_variant") == "ja_pure_v5dev"
        )

        def _synth_worker():
            try:
                idx = 0
                while True:
                    raw_sent = sentence_q.get()
                    if raw_sent is None:
                        break
                    if self.stop_speaking_event.is_set() or not self.running:
                        break
                    clean_zh = clean_for_tts(self._clean_text_for_tts(raw_sent))
                    if not clean_zh:
                        continue
                    idx += 1
                    synth_text = clean_zh
                    synth_lang = "zh"
                    ja_sub = ""
                    if use_ja:
                        ja_text = translate_zh_to_kurisu_ja(clean_zh, self.cfg)
                        if ja_text:
                            synth_text = ja_text
                            synth_lang = "ja"
                            ja_sub = ja_text
                    if self.stop_speaking_event.is_set() or not self.running:
                        break
                    fd, wpath = tempfile.mkstemp(suffix=".wav", prefix=f"amadeus_pipe_{idx}_")
                    os.close(fd)
                    with temp_lock:
                        temp_files.append(wpath)
                    t_s = time.time()
                    ok = self.kurisu_tts.synthesize_to_wav(synth_text, wpath, text_lang=synth_lang)
                    if ok and os.path.exists(wpath):
                        log(f"[TTS 分句{idx} 合成 {time.time() - t_s:.2f}s] {synth_text}")
                        play_q.put((clean_zh, ja_sub, wpath))
                    else:
                        try:
                            os.remove(wpath)
                        except Exception:
                            pass
            except Exception as e:
                log(f"[流水线合成异常] {e}")
            finally:
                play_q.put(None)

        synth_t = threading.Thread(target=_synth_worker, daemon=True)
        synth_t.start()
        spoken_count = 0
        try:
            while True:
                item = play_q.get()
                if item is None:
                    break
                clean_zh, ja_sub, wpath = item
                if self.stop_speaking_event.is_set() or not self.running:
                    break
                if spoken_count == 0:
                    if thinking_thread is not None and thinking_thread.is_alive():
                        thinking_thread.join(timeout=2.2)
                    log(f"[流式首句开口总耗时 {time.time() - start_ts:.2f}s]")
                self._show_subtitles(clean_zh, ja_sub)
                if self.stage_server:
                    self.stage_server.push_state("speaking")
                    self.stage_server.push_emotion(self.stage_server.infer_emotion(clean_zh))
                self._play_audio_file(wpath)
                spoken_count += 1
                try:
                    os.remove(wpath)
                except Exception:
                    pass
                with temp_lock:
                    if wpath in temp_files:
                        temp_files.remove(wpath)
        finally:
            synth_t.join(timeout=1.5)
            with temp_lock:
                for tf in list(temp_files):
                    if os.path.exists(tf):
                        try:
                            os.remove(tf)
                        except Exception:
                            pass
                temp_files.clear()
        return spoken_count

    def _chat_and_speak_astrbot(self, user_text: str, is_proactive: bool = False) -> bool:
        """流式直连 AstrBot：SSE 刚吐出首句即刻触发翻译与合成播报，并行播放极短思考过渡音。"""
        if not self.cfg.get("astrbot_enabled", True):
            return False
        engine_name = self.cfg.get("tts_engine", "gpt_sovits_kurisu")
        if engine_name != "gpt_sovits_kurisu" or not self.kurisu_tts.ready:
            reply = self._chat_with_astrbot(user_text, is_proactive=is_proactive)
            if reply:
                spoken = self._clean_text_for_tts(reply)
                if spoken:
                    self.speak(spoken)
                    return True
            return False

        api_base = str(self.cfg.get("astrbot_api_base", "http://127.0.0.1:6185")).rstrip("/")
        api_key = str(self.cfg.get("astrbot_api_key", "")).strip()
        username = str(self.cfg.get("astrbot_username", "user")).strip()
        session_id = str(self.cfg.get("astrbot_session_id", "desk-pet")).strip()
        timeout = float(self.cfg.get("astrbot_timeout_seconds", 45))
        if not api_key:
            log("[AstrBot 提示] 未配置 astrbot_api_key，回退至本地流程。")
            return False

        if is_proactive:
            now_s = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            msg = (
                f"[桌面语音主动搭话 | 当前时间 {now_s} | 连续未回应 {self.proactive_unanswered} 次]\n"
                "现在你在用户电脑桌面旁边通过语音主动找他搭话。请结合你们最近聊过的话题或记忆，"
                "自然地说 1 到 2 句简短口语开场白（40字以内，不要Markdown、不要表情符号、不要括号动作）。"
            )
        else:
            msg = (
                "[桌面实时语音对话：请用1到2句简短自然的简体中文口语直接回复，45字以内，"
                "不要输出Markdown、表情符号、动作括号或图片标记]\n"
                f"{user_text}"
            )

        payload = json.dumps(
            {
                "username": username,
                "session_id": session_id,
                "message": msg,
                "enable_streaming": True,
                "flags": {"enable_reasoning": False},
            },
            ensure_ascii=False,
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{api_base}/api/v1/chat",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        t0 = time.time()
        sentence_q: queue.Queue = queue.Queue()
        self.is_speaking = True
        self.stop_speaking_event.clear()
        thinking_thread = None if is_proactive else self._play_thinking_cue_async()
        spoken_count = 0

        def _sse_producer():
            parts: list[str] = []
            complete_text: str | None = None
            buf = ""
            raw_tool_buf = ""
            emitted_any = False
            try:
                with opener.open(req, timeout=timeout) as resp:
                    for raw_line in resp:
                        if self.stop_speaking_event.is_set() or not self.running:
                            break
                        line = raw_line.decode("utf-8", errors="ignore").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            evt = json.loads(data_str)
                        except Exception:
                            continue
                        etype = str(evt.get("type", "")).lower()
                        if etype in ("heartbeat", "end", "reasoning", "think", "session_id"):
                            continue
                        if etype == "error":
                            log(f"[AstrBot 聊天返回错误] {evt.get('data')}")
                            return
                        if etype == "plain":
                            val = evt.get("data", "")
                            chunk = ""
                            if isinstance(val, str) and val:
                                chunk = val
                            elif isinstance(val, dict) and isinstance(val.get("text"), str):
                                chunk = val["text"]
                            if chunk:
                                parts.append(chunk)
                                cleaned_chunk, raw_tool_buf = _strip_tool_call_json(raw_tool_buf + chunk)
                                if cleaned_chunk:
                                    buf += cleaned_chunk
                                    ready_sents, buf = _extract_ready_sentences(buf, emitted_any)
                                    for s in ready_sents:
                                        cleaned_s = self._clean_text_for_tts(s)
                                        if cleaned_s:
                                            sentence_q.put(cleaned_s)
                                            emitted_any = True
                        elif etype == "complete":
                            d = evt.get("data")
                            if isinstance(d, str) and d.strip():
                                complete_text = d.strip()
                            elif isinstance(d, list):
                                c = "".join(
                                    str(x.get("text", ""))
                                    for x in d
                                    if isinstance(x, dict) and x.get("type") == "plain"
                                ).strip()
                                if c:
                                    complete_text = c

                # 处理流结束时残留文本或仅返回 complete 事件的情况
                tail = buf.strip()
                if not emitted_any and not parts and complete_text:
                    tail, _ = _strip_tool_call_json(complete_text)
                    tail = tail.strip()
                if tail:
                    if "\n\n" in tail:
                        blocks = [b.strip() for b in re.split(r"\n\s*\n", tail) if b.strip()]
                        zh_blocks = [b for b in blocks if re.search(r"[\u4e00-\u9fff]", b)]
                        tail = " ".join(zh_blocks) if zh_blocks else ""
                    elif not re.search(r"[\u4e00-\u9fff]", tail) and not emitted_any:
                        tail = ""
                    if tail:
                        for s in _split_for_pipeline(tail):
                            cleaned_s = self._clean_text_for_tts(s)
                            if cleaned_s:
                                sentence_q.put(cleaned_s)
                                emitted_any = True

                full_reply = ("".join(parts).strip() or (complete_text or "")).strip()
                full_reply, _ = _strip_tool_call_json(full_reply)
                full_reply = full_reply.strip()
                if "\n\n" in full_reply:
                    blocks = [b.strip() for b in re.split(r"\n\s*\n", full_reply) if b.strip()]
                    zh_blocks = [b for b in blocks if re.search(r"[\u4e00-\u9fff]", b)]
                    if zh_blocks:
                        full_reply = " ".join(zh_blocks)
                log(f"[AstrBot 聊天回复 {time.time() - t0:.2f}s] {full_reply}")
                if self.stage_server and full_reply:
                    self.stage_server.sync_activity_from_text(full_reply)
            except urllib.error.HTTPError as e:
                try:
                    body = e.read().decode("utf-8", errors="ignore")[:240]
                except Exception:
                    body = ""
                log(f"[AstrBot HTTP 错误 {e.code}] {body}")
            except Exception as e:
                log(f"[AstrBot 连接异常，回退本地流程] {e}")
            finally:
                sentence_q.put(None)

        sse_t = threading.Thread(target=_sse_producer, daemon=True)
        sse_t.start()
        try:
            spoken_count = self._speak_sentences_pipelined(
                sentence_q, t0, thinking_thread=thinking_thread
            )
            return spoken_count > 0
        finally:
            if thinking_thread is not None and thinking_thread.is_alive():
                thinking_thread.join(timeout=1.5)
            sse_t.join(timeout=1.0)
            if spoken_count > 0 and self.cfg.get("subtitle_enabled", True):
                self.subtitle.schedule_hide(3.8)
            if self.stage_server:
                if spoken_count > 0 and not is_proactive:
                    # 回复完毕后保持近景处于聆听态，配合 15s 连续对话窗口
                    self.stage_server.push_state("listening")
                else:
                    self._sync_stage_state()
            time.sleep(0.42)
            self.drain_audio_queue()
            self.is_speaking = False

    def _handle_user_utterance(self, cmd: str, from_inline: bool = False, from_followup: bool = False) -> bool:
        """统一分流：闲聊直连 AstrBot（无机械回执），电脑操控走 agy.exe。返回是否继续连续对话窗口。"""
        self.proactive_unanswered = 0
        self.last_interaction_ts = time.time()

        if self.is_reset_phrase(cmd):
            self.has_active_session = False
            self.speak_preset("reset_ok")
            return False

        if self.try_handle_self_volume(cmd):
            self.set_state("paused" if self.paused else "listening")
            return False

        if not self._is_pc_control_command(cmd) and self.cfg.get("astrbot_enabled", True):
            self.set_state("working")
            if self._chat_and_speak_astrbot(cmd, is_proactive=False):
                self.last_interaction_ts = time.time()
                return True
            # AstrBot 不可用或空回复时透明回退本地流程
            log("[AstrBot 无有效回复，自动回退本地执行]")

        self.speak_preset("ack_inline" if from_inline else "ack_cmd")
        self.execute_command(cmd)
        return False

    def start_local_tts_server(self):
        """在 127.0.0.1:9881 暴露 OpenAI 兼容 TTS 接口，供 QQ Bot 零额外显存共享 48kHz 红莉栖声音。"""
        if not self.cfg.get("local_tts_server_enabled", True):
            return
        if self.tts_engine_name != "gpt_sovits_kurisu":
            return
        host = str(self.cfg.get("local_tts_server_host", "127.0.0.1"))
        port = int(self.cfg.get("local_tts_server_port", 9881))
        assistant = self

        class _TTSHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/health"):
                    body = json.dumps(
                        {"ok": True, "ready": bool(assistant.kurisu_tts.ready), "engine": assistant.tts_engine_name}
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                if not self.path.startswith("/v1/audio/speech"):
                    self.send_response(404)
                    self.end_headers()
                    return
                if not assistant.kurisu_tts.ready:
                    self.send_response(503)
                    self.end_headers()
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                    text = assistant._clean_text_for_tts(str(data.get("input", "")))
                    if not text:
                        self.send_response(400)
                        self.end_headers()
                        return
                    fd, tmp_wav = tempfile.mkstemp(suffix=".wav", prefix="amadeus_api_tts_")
                    os.close(fd)
                    try:
                        use_ja = (
                            str(assistant.cfg.get("tts_output_lang", "zh")).lower() == "ja"
                            or assistant.cfg.get("gsv_variant") == "ja_pure_v5dev"
                        )
                        synth_text = text
                        synth_lang = "zh"
                        if use_ja:
                            ja_text = translate_zh_to_kurisu_ja(text, assistant.cfg)
                            if ja_text:
                                synth_text = ja_text
                                synth_lang = "ja"
                        # is_prewarm=True 确保桌面实时对话永远优先抢占推理锁
                        ok = assistant.kurisu_tts.synthesize_to_wav(
                            synth_text, tmp_wav, speaker=None, is_prewarm=True, text_lang=synth_lang
                        )
                        if not ok or not os.path.exists(tmp_wav):
                            self.send_response(503)
                            self.end_headers()
                            return
                        with open(tmp_wav, "rb") as f:
                            wav_bytes = f.read()
                        self.send_response(200)
                        self.send_header("Content-Type", "audio/wav")
                        self.send_header("Content-Length", str(len(wav_bytes)))
                        self.end_headers()
                        self.wfile.write(wav_bytes)
                    finally:
                        if os.path.exists(tmp_wav):
                            try:
                                os.remove(tmp_wav)
                            except Exception:
                                pass
                except Exception as e:
                    log(f"[本地 TTS HTTP 服务异常] {e}")
                    try:
                        self.send_response(500)
                        self.end_headers()
                    except Exception:
                        pass

        try:
            self.tts_httpd = ThreadingHTTPServer((host, port), _TTSHandler)
            threading.Thread(target=self.tts_httpd.serve_forever, daemon=True).start()
            log(f"本地共享 TTS 服务已启动: http://{host}:{port}/v1/audio/speech (0 额外显存)")
        except Exception as e:
            log(f"[提示] 本地共享 TTS 服务启动失败 ({host}:{port}): {e}")

    def proactive_chat_loop(self):
        """桌面主动搭话循环：复用 AstrBot 记忆与红莉栖人设，用户活跃且空闲时主动开口。"""
        while self.running:
            time.sleep(5.0)
            manual = self.proactive_trigger_event.is_set()
            if manual:
                self.proactive_trigger_event.clear()
            if not manual:
                if not self.cfg.get("proactive_chat_enabled", True):
                    continue
                if self.paused or self.is_speaking or self.state != "listening":
                    continue
                if not self.kurisu_tts.ready:
                    continue
                max_un = int(self.cfg.get("proactive_max_unanswered", 2))
                if self.proactive_unanswered >= max_un:
                    continue
                if time.time() < self.next_proactive_ts:
                    continue
                if self.cfg.get("proactive_require_user_active", True):
                    if self._is_workstation_locked() or self._get_user_idle_seconds() > 1200:
                        self.next_proactive_ts = time.time() + 300.0
                        continue

            log(f"[桌面主动搭话触发] manual={manual}, unanswered={self.proactive_unanswered}")
            reply = self._chat_with_astrbot("", is_proactive=True)
            self.next_proactive_ts = self._compute_next_proactive_ts()
            if not reply:
                continue
            spoken = self._clean_text_for_tts(reply)
            if not spoken:
                continue
            if not manual:
                self.proactive_unanswered += 1
            # 交由主线程 assistant_loop 统一播报与进入连续对话，杜绝双线程抢读 audio_queue
            with self._pending_proactive_lock:
                self._pending_proactive_text = spoken

    def prompt_and_listen_command(self, matched_wake: str = ""):
        self.set_state("command")
        self.play_chime("wake")
        if matched_wake in ("克里斯蒂娜", "christina"):
            self.speak_preset("wake_christina")
        else:
            self.speak_preset("wake_reply")
        self.drain_audio_queue()
        clip = self.capture_utterance(
            silence_duration=float(self.cfg.get("silence_duration_cmd", 0.65)),
            wait_start_timeout=float(self.cfg.get("cmd_wait_timeout", 10.0)),
            max_seconds=float(self.cfg.get("max_record_seconds", 25.0)),
            allow_manual_interrupt=False,
        )
        if clip is None:
            log("[唤醒后未检测到语音指令，返回待命]")
            self.play_chime("close")
            self.set_state("paused" if self.paused else "listening")
            return
        cmd = self.transcribe_audio(clip, mode="cmd").strip(" \t，,。！!？?")
        log(f"[识别到指令] {cmd!r}")
        if not cmd:
            self.speak_preset("not_heard")
            self.set_state("paused" if self.paused else "listening")
            return
        if self.is_cancel_phrase(cmd):
            self.play_chime("close")
            self.speak_preset("cancelled")
            self.set_state("paused" if self.paused else "listening")
            return
        keep_going = self._handle_user_utterance(cmd, from_inline=False, from_followup=False)
        if keep_going:
            self._followup_chat_loop()
        else:
            self.set_state("paused" if self.paused else "listening")

    def open_input_stream(self):
        dev = self.cfg.get("input_device", None)
        if dev is None:
            try:
                def_idx = sd.default.device[0]
                def_name = sd.query_devices(def_idx)["name"]
                if "nvidia broadcast" in def_name.lower():
                    nb_running = any(
                        (p.info.get("name") or "").lower() == "nvidia broadcast.exe"
                        for p in psutil.process_iter(["name"])
                    )
                    if not nb_running:
                        for idx, info in enumerate(sd.query_devices()):
                            nm = info["name"].lower()
                            if (
                                info["max_input_channels"] > 0
                                and info["hostapi"] == 0
                                and idx > 0
                                and "nvidia broadcast" not in nm
                                and "声音映射器" not in nm
                            ):
                                dev = idx
                                log(f"检测到 NVIDIA Broadcast 未运行，自动切换至物理麦克风: [{idx}] {info['name']}")
                                break
            except Exception:
                pass
        target_sr = 16000
        try:
            stream = sd.InputStream(
                samplerate=target_sr,
                blocksize=1600,
                channels=1,
                dtype="float32",
                device=dev,
                callback=self._make_audio_callback(target_sr),
            )
            if self.aec is not None and self.aec.enabled:
                self.aec.start()
            stream.start()
            dev_info = sd.query_devices(stream.device)
            log(f"麦克风监听已开启: [{stream.device}] {dev_info['name']} @ 16000Hz")
            return stream
        except Exception as e:
            info = sd.query_devices(dev, "input")
            native_sr = int(info["default_samplerate"])
            log(f"16kHz 直采回退至设备原生采样率 {native_sr}Hz ({e})")
            stream = sd.InputStream(
                samplerate=native_sr,
                blocksize=int(native_sr * 0.1),
                channels=1,
                dtype="float32",
                device=dev,
                callback=self._make_audio_callback(native_sr),
            )
            stream.start()
            return stream

    def _make_audio_callback(self, sr: int):
        def _cb(indata, _frames, _time_info, _status):
            if self.is_speaking or self.paused:
                return
            mono = indata[:, 0].copy()
            if sr != 16000:
                new_len = int(round(len(mono) * 16000 / sr))
                mono = np.interp(
                    np.linspace(0, len(mono) - 1, new_len),
                    np.arange(len(mono)),
                    mono,
                ).astype(np.float32)
            if self.aec is not None and self.aec.ready and self.aec.enabled:
                mono = self.aec.process_mic_block(mono)
            try:
                self.audio_queue.put_nowait(mono)
            except queue.Full:
                try:
                    self.audio_queue.get_nowait()
                    self.audio_queue.put_nowait(mono)
                except Exception:
                    pass

        return _cb

    def assistant_loop(self):
        while self.running and self.whisper is None:
            try:
                self.load_models()
            except BaseException:
                import traceback

                log(f"[模型初始化异常，4秒后自动重试]\n{traceback.format_exc()}")
                if self.tray:
                    try:
                        self.tray.title = "Amadeus - 正在等待驱动/音频就绪并重试加载..."
                    except Exception:
                        pass
                time.sleep(4.0)

        self.set_state("paused" if self.paused else "listening")
        while self.running:
            self.stream_restart_event.clear()
            stream = None
            try:
                stream = self.open_input_stream()
                self.calibrate_noise()
                skip_flag = os.path.join(BASE_DIR, ".skip_greeting_once")
                if os.path.exists(skip_flag):
                    try:
                        os.remove(skip_flag)
                    except Exception:
                        pass
                    self.cfg["startup_greeting"] = False
                if self.cfg.get("startup_greeting", True):
                    self.cfg["startup_greeting"] = False
                    self.play_chime("wake")
                    self.speak_preset("greeting")

                while self.running and not self.stream_restart_event.is_set():
                    pending_pro = None
                    with self._pending_proactive_lock:
                        if self._pending_proactive_text is not None:
                            pending_pro = self._pending_proactive_text
                            self._pending_proactive_text = None
                    if pending_pro:
                        if self.paused or self.manual_wake_event.is_set():
                            continue
                        self.play_chime("wake")
                        self.speak(pending_pro)
                        self._followup_chat_loop(from_proactive=True)
                        continue

                    if self.manual_wake_event.is_set():
                        self.manual_wake_event.clear()
                        if self.paused:
                            self.paused = False
                        self.prompt_and_listen_command()
                        continue

                    if self.paused:
                        time.sleep(0.2)
                        continue

                    clip = self.capture_utterance(
                        silence_duration=float(self.cfg.get("silence_duration_wake", 0.85)),
                        wait_start_timeout=1.0,
                        max_seconds=float(self.cfg.get("max_record_seconds", 25.0)),
                        allow_manual_interrupt=True,
                    )
                    if clip is None:
                        continue

                    text = self.transcribe_audio(clip)
                    if not text:
                        continue
                    log(f"[环境语音识别] {text}")

                    woke, inline_cmd, matched_wake = self.parse_wake_word(text)
                    if not woke:
                        continue

                    if len(inline_cmd) >= 2:
                        log(f"[连贯唤醒({matched_wake})+指令] {inline_cmd}")
                        self.play_chime("wake")
                        keep_going = self._handle_user_utterance(inline_cmd, from_inline=True, from_followup=False)
                        if keep_going:
                            self._followup_chat_loop()
                        else:
                            self.set_state("paused" if self.paused else "listening")
                    else:
                        self.prompt_and_listen_command(matched_wake=matched_wake)
            except Exception as e:
                log(f"[音频监听循环异常，2秒后自动恢复] {e}")
                time.sleep(2.0)
            finally:
                if stream is not None:
                    try:
                        stream.stop()
                        stream.close()
                    except Exception:
                        pass

    def hotkey_loop(self):
        """注册全局热键 Alt+Shift+A（避开 QQ Ctrl+Alt+A 截图冲突）：一键唤醒 Amadeus 或中断播报。"""
        user32 = ctypes.windll.user32
        MOD_ALT = 0x0001
        MOD_SHIFT = 0x0004
        MOD_NOREPEAT = 0x4000
        WM_HOTKEY = 0x0312
        VK_A = 0x41

        if not user32.RegisterHotKey(None, 1, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, VK_A):
            log("[提示] 全局热键 Alt+Shift+A 已被占用，仍可使用语音唤醒与托盘菜单。")
            return
        log("全局热键 Alt+Shift+A 已注册。")
        msg = wintypes.MSG()
        try:
            while self.running:
                if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == WM_HOTKEY and msg.wParam == 1:
                        log("[触发全局热键 Alt+Shift+A]")
                        self.stop_speaking_event.set()
                        self.manual_wake_event.set()
                else:
                    time.sleep(0.05)
        finally:
            user32.UnregisterHotKey(None, 1)

    # ---------------- 系统托盘菜单回调 ----------------
    def on_manual_wake(self, _icon=None, _item=None):
        self.stop_speaking_event.set()
        self.manual_wake_event.set()

    def on_toggle_pause(self, _icon=None, _item=None):
        self.paused = not self.paused
        self.set_state("paused" if self.paused else "listening")
        log("已暂停语音监听。" if self.paused else "已恢复语音监听。")

    def on_abort_task(self, _icon=None, _item=None):
        self.stop_speaking_event.set()
        self.abort_current_task()

    def on_reset_session(self, _icon=None, _item=None):
        self.has_active_session = False
        log("已手动重置对话上下文。")

    def _make_speaker_selector(self, spk_id: str):
        def _select(_icon, _item):
            saved = load_config()
            if self.tts_engine_name == "gpt_sovits_kurisu":
                saved["gsv_ref_style"] = spk_id
                save_config(saved)
                self.cfg["gsv_ref_style"] = spk_id
                self.kurisu_tts.cfg["gsv_ref_style"] = spk_id
            else:
                saved["kurisu_speaker"] = spk_id
                save_config(saved)
                self.cfg["kurisu_speaker"] = spk_id
                self.kurisu_tts.cfg["kurisu_speaker"] = spk_id
            self.set_state(self.state)
            log(f"已切换牧濑红莉栖音色/语气模式为: {spk_id}")
            self.kurisu_tts.prewarm_presets_background()

        return _select

    def _is_speaker_checked(self, spk_id: str):
        if self.tts_engine_name == "gpt_sovits_kurisu":
            v = self.cfg.get("gsv_variant")
            default_ref = "ja_ref2" if v == "ja_pure_v5dev" else ("zh_warm" if v == "pro_v5dev" else "ref1")
            return lambda _item: self.cfg.get("gsv_ref_style", default_ref) == spk_id
        return lambda _item: self.cfg.get("kurisu_speaker", "amadeus") == spk_id

    def build_speaker_submenu(self) -> pystray.Menu:
        if self.tts_engine_name == "gpt_sovits_kurisu":
            v = self.cfg.get("gsv_variant")
            if v == "ja_pure_v5dev":
                styles = [
                    ("ja_ref2", "日语原声·冷静知性 (ja_ref2 · 纯日语版)"),
                    ("ja_ref1", "日语原声·温柔略傲娇 (ja_ref1 · 纯日语版)"),
                    ("ja_ref3", "日语原声·毒舌吐槽 (ja_ref3 · 纯日语版)"),
                ]
            elif v == "pro_v5dev":
                styles = [
                    ("zh_warm", "中文·温柔日常 (zh_warm · Pro v5dev)"),
                    ("zh_calm", "中文·冷静知性 (zh_calm · Pro v5dev)"),
                    ("zh_tsun", "中文·微傲娇吐槽 (zh_tsun · Pro v5dev)"),
                    ("ja_ref1", "日语原声参考 (ja_ref1 · Pro v5dev)"),
                ]
            else:
                styles = [
                    ("ref1", "温柔略傲娇 (ref1 · GPT-SoVITS v5)"),
                    ("ref2", "冷静知性 (ref2 · GPT-SoVITS v5)"),
                    ("ref3", "毒舌吐槽 (ref3 · GPT-SoVITS v5)"),
                ]
        else:
            styles = [
                ("amadeus", "Amadeus 系统终端音色 (STEINS;GATE 0)"),
                ("kurisu", "牧濑红莉栖 录音室纯净原声"),
                ("phone", "手机通话听筒滤波音色"),
            ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_speaker_selector(sid),
                    checked=self._is_speaker_checked(sid),
                    radio=True,
                )
                for sid, label in styles
            ]
        )

    def _make_steps_selector(self, steps: int):
        def _select(_icon, _item):
            saved = load_config()
            saved["gsv_sample_steps"] = int(steps)
            save_config(saved)
            self.cfg["gsv_sample_steps"] = int(steps)
            self.kurisu_tts.cfg["gsv_sample_steps"] = int(steps)
            log(f"已切换 GPT-SoVITS 推理步数 gsv_sample_steps={steps}")

        return _select

    def build_quality_submenu(self) -> pystray.Menu:
        opts = [
            (10, "10 步 · 极速推荐 (当前试用)"),
            (12, "12 步 · 均衡模式"),
            (16, "16 步 · 原版高质 (一键还原)"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_steps_selector(steps),
                    checked=lambda _item, s=steps: int(self.cfg.get("gsv_sample_steps", 10)) == s,
                    radio=True,
                )
                for steps, label in opts
            ]
        )

    def _make_thinking_cue_selector(self, mode: str):
        def _select(_icon, _item):
            saved = load_config()
            saved["thinking_cue_mode"] = mode
            save_config(saved)
            self.cfg["thinking_cue_mode"] = mode
            log(f"已切换思考过渡提示模式: {mode}")

        return _select

    def build_thinking_cue_submenu(self) -> pystray.Menu:
        opts = [
            ("voice", "日语思考气音 (んー… / ふむ…)"),
            ("chime", "柔和提示音"),
            ("off", "关闭过渡提示"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_thinking_cue_selector(mode),
                    checked=lambda _item, m=mode: str(self.cfg.get("thinking_cue_mode", "voice")).lower() == m,
                    radio=True,
                )
                for mode, label in opts
            ]
        )

    def on_open_log(self, _icon=None, _item=None):
        subprocess.Popen(
            [
                "powershell",
                "-NoExit",
                "-Command",
                f"$Host.UI.RawUI.WindowTitle='Amadeus 实时运行日志'; Get-Content -LiteralPath '{LOG_PATH}' -Tail 50 -Wait",
            ]
        )

    def on_open_config(self, _icon=None, _item=None):
        os.startfile(CONFIG_PATH)

    def on_reload_config(self, _icon=None, _item=None):
        try:
            new_cfg = load_config()
            new_cfg["startup_greeting"] = False
            self.cfg = new_cfg
            self.kurisu_tts.cfg = new_cfg
            self.stream_restart_event.set()
            self.set_state(self.state)
            log("已重新加载 config.json 配置。")
        except Exception as e:
            log(f"重新加载配置失败: {e}")

    def on_toggle_autostart(self, _icon=None, _item=None):
        set_autostart(not is_autostart_enabled())

    def on_toggle_proactive(self, _icon=None, _item=None):
        saved = load_config()
        new_val = not bool(saved.get("proactive_chat_enabled", True))
        saved["proactive_chat_enabled"] = new_val
        save_config(saved)
        self.cfg["proactive_chat_enabled"] = new_val
        if new_val:
            self.proactive_unanswered = 0
            self.next_proactive_ts = self._compute_next_proactive_ts()
        log("已开启桌面主动搭话。" if new_val else "已关闭桌面主动搭话。")

    def on_trigger_proactive_now(self, _icon=None, _item=None):
        self.proactive_unanswered = 0
        self.proactive_trigger_event.set()
        log("[托盘手动触发主动搭话]")

    def on_toggle_subtitle(self, _icon=None, _item=None):
        saved = load_config()
        new_val = not bool(saved.get("subtitle_enabled", True))
        saved["subtitle_enabled"] = new_val
        save_config(saved)
        self.cfg["subtitle_enabled"] = new_val
        if not new_val:
            self.subtitle.hide_now()
            if self.stage_server:
                self.stage_server.push_subtitle("", "", False)
        log("已开启桌面双语字幕。" if new_val else "已关闭桌面双语字幕。")

    def _make_mic_selector(self, dev_idx: int | None):
        def _select(_icon, _item):
            saved = load_config()
            saved["input_device"] = dev_idx
            save_config(saved)
            self.cfg["input_device"] = dev_idx
            self.cfg["startup_greeting"] = False
            self.stream_restart_event.set()
            log(f"已切换麦克风设备为: {dev_idx}")

        return _select

    def _is_mic_checked(self, dev_idx: int | None):
        return lambda _item: self.cfg.get("input_device", None) == dev_idx

    def build_mic_submenu(self) -> pystray.Menu:
        items = [
            pystray.MenuItem(
                "系统默认麦克风",
                self._make_mic_selector(None),
                checked=self._is_mic_checked(None),
                radio=True,
            )
        ]
        try:
            for idx, dev in enumerate(sd.query_devices()):
                if dev["max_input_channels"] > 0 and dev["hostapi"] == 0 and idx > 0:
                    items.append(
                        pystray.MenuItem(
                            f"[{idx}] {dev['name']}",
                            self._make_mic_selector(idx),
                            checked=self._is_mic_checked(idx),
                            radio=True,
                        )
                    )
        except Exception:
            pass
        return pystray.Menu(*items)

    def _start_stage_host(self):
        if not self.cfg.get("stage_enabled", True):
            return
        try:
            pyw = os.path.join(BASE_DIR, ".venv", "Scripts", "pythonw.exe")
            if not os.path.exists(pyw):
                pyw = sys.executable
            host_script = os.path.join(BASE_DIR, "stage_host.py")
            if os.path.exists(host_script):
                self.stage_host_proc = subprocess.Popen(
                    [pyw, host_script],
                    cwd=BASE_DIR,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                log(f"已启动 Live2D 副屏舞台宿主 (mode={self.cfg.get('stage_mode', 'wallpaper')}, monitor={self.cfg.get('stage_monitor', 'auto')})")
        except Exception as e:
            log(f"[Stage 宿主启动提示] {e}")

    def _stop_stage_host(self):
        try:
            host_script = os.path.join(BASE_DIR, "stage_host.py")
            subprocess.run(
                [sys.executable, host_script, "--stop"],
                cwd=BASE_DIR,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=8,
            )
        except Exception:
            pass
        self.stage_host_proc = None

    def on_toggle_stage(self, _icon=None, _item=None):
        saved = load_config()
        new_val = not bool(saved.get("stage_enabled", True))
        saved["stage_enabled"] = new_val
        save_config(saved)
        self.cfg["stage_enabled"] = new_val
        if new_val:
            self._start_stage_host()
            log("已开启副屏 Live2D 舞台。")
        else:
            self._stop_stage_host()
            log("已关闭副屏 Live2D 舞台。")

    def _make_stage_mode_selector(self, mode: str):
        def _select(_icon, _item):
            saved = load_config()
            saved["stage_mode"] = mode
            save_config(saved)
            self.cfg["stage_mode"] = mode
            log(f"已切换舞台显示模式: {mode}")

        return _select

    def build_stage_mode_submenu(self) -> pystray.Menu:
        opts = [
            ("wallpaper", "壁纸层模式 (嵌入桌面底层·推荐)"),
            ("window", "独立无边框窗口"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_stage_mode_selector(m),
                    checked=lambda _item, md=m: str(self.cfg.get("stage_mode", "wallpaper")).lower() == md,
                    radio=True,
                )
                for m, label in opts
            ]
        )

    def _make_stage_monitor_selector(self, mon: str):
        def _select(_icon, _item):
            saved = load_config()
            saved["stage_monitor"] = mon
            save_config(saved)
            self.cfg["stage_monitor"] = mon
            log(f"已切换舞台所在屏幕: {mon}")

        return _select

    def build_stage_monitor_submenu(self) -> pystray.Menu:
        opts = [
            ("auto", "自动优先副屏"),
            ("0", "显示器 1 (主屏)"),
            ("1", "显示器 2 (副屏)"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_stage_monitor_selector(m),
                    checked=lambda _item, mn=m: str(self.cfg.get("stage_monitor", "auto")).lower() == mn,
                    radio=True,
                )
                for m, label in opts
            ]
        )

    def _make_stage_outfit_selector(self, outfit: str):
        def _select(_icon, _item):
            saved = load_config()
            saved["stage_outfit"] = outfit
            save_config(saved)
            self.cfg["stage_outfit"] = outfit
            if self.stage_server:
                self.stage_server.set_outfit_mode(outfit)
            log(f"已切换红莉栖服装模式: {outfit}")

        return _select

    def build_stage_outfit_submenu(self) -> pystray.Menu:
        opts = [
            ("auto", "自动随场景切换 (实验白大褂/日常外套)"),
            ("classic", "经典露肩棕外套"),
            ("labcoat", "白大褂"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_stage_outfit_selector(m),
                    checked=lambda _item, om=m: str(self.cfg.get("stage_outfit", "auto")).lower() == om,
                    radio=True,
                )
                for m, label in opts
            ]
        )

    def _make_stage_activity_selector(self, act: str):
        def _select(_icon, _item):
            saved = load_config()
            saved["stage_activity"] = act
            save_config(saved)
            self.cfg["stage_activity"] = act
            if self.stage_server:
                self.stage_server.set_activity_mode(act)
            log(f"已切换房间日常状态模式: {act}")

        return _select

    def build_stage_activity_submenu(self) -> pystray.Menu:
        opts = [
            ("auto", "自动作息调度 (10 状态 × 22 动作)"),
            ("experiment", "🔬 核心实验"),
            ("coding", "💻 论文与演算"),
            ("gadget", "⚡ 未来道具调试"),
            ("dr_pepper", "🥤 喝胡椒博士"),
            ("cup_noodle", "🍜 吃杯面 / 宵夜"),
            ("reading", "📖 沙发研读"),
            ("phone", "📱 偷偷刷 @channel"),
            ("tidying", "🧹 整理书架与论文"),
            ("window", "🪟 窗边眺望秋叶原"),
            ("resting", "💤 犯困与小憩"),
        ]
        return pystray.Menu(
            *[
                pystray.MenuItem(
                    label,
                    self._make_stage_activity_selector(m),
                    checked=lambda _item, am=m: str(self.cfg.get("stage_activity", "auto")).lower() == am,
                    radio=True,
                )
                for m, label in opts
            ]
        )

    def on_toggle_aec(self, _icon=None, _item=None):
        saved = load_config()
        new_val = not bool(saved.get("aec_enabled", True))
        saved["aec_enabled"] = new_val
        save_config(saved)
        self.cfg["aec_enabled"] = new_val
        if self.aec is not None:
            self.aec.enabled = new_val
            if new_val:
                self.aec.start()
            else:
                self.aec.stop()
        log("已开启外放回声抵消 (防直播/视频串音)。" if new_val else "已关闭外放回声抵消。")

    def on_quit(self, _icon=None, _item=None):
        log("正在退出 Amadeus 语音助手...")
        self.running = False
        self.stop_speaking_event.set()
        self.abort_current_task()
        if self.aec is not None:
            self.aec.stop()
        self._stop_stage_host()
        if self.stage_server:
            self.stage_server.stop()
        if self.tray:
            self.tray.stop()

    def run(self):
        with open(PID_PATH, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))

        log("==================================================")
        log(f"Amadeus (牧濑红莉栖) 语音电脑操控系统启动 (PID={os.getpid()})")
        log(f"唤醒词: {self.cfg.get('wake_words')} | 全局热键: Alt+Shift+A")
        log("==================================================")

        t_worker = threading.Thread(target=self.assistant_loop, daemon=True)
        t_worker.start()

        t_hotkey = threading.Thread(target=self.hotkey_loop, daemon=True)
        t_hotkey.start()

        self.start_local_tts_server()

        if self.stage_server:
            self.stage_server.start()
            self._start_stage_host()

        t_proactive = threading.Thread(target=self.proactive_chat_loop, daemon=True)
        t_proactive.start()

        menu = pystray.Menu(
            pystray.MenuItem("立即呼叫 Amadeus (Alt+Shift+A)", self.on_manual_wake, default=True),
            pystray.MenuItem("让红莉栖现在搭话", self.on_trigger_proactive_now),
            pystray.MenuItem(
                "主动找我聊天",
                self.on_toggle_proactive,
                checked=lambda _item: bool(self.cfg.get("proactive_chat_enabled", True)),
            ),
            pystray.MenuItem(
                "外放回声抵消 (防直播/视频串音)",
                self.on_toggle_aec,
                checked=lambda _item: bool(self.cfg.get("aec_enabled", True)),
            ),
            pystray.MenuItem(
                "显示双语字幕",
                self.on_toggle_subtitle,
                checked=lambda _item: bool(self.cfg.get("subtitle_enabled", True)),
            ),
            pystray.MenuItem(
                "副屏 Live2D 舞台",
                self.on_toggle_stage,
                checked=lambda _item: bool(self.cfg.get("stage_enabled", True)),
            ),
            pystray.MenuItem("舞台显示模式", self.build_stage_mode_submenu()),
            pystray.MenuItem("舞台所在屏幕", self.build_stage_monitor_submenu()),
            pystray.MenuItem("红莉栖服装切换", self.build_stage_outfit_submenu()),
            pystray.MenuItem("房间日常状态", self.build_stage_activity_submenu()),
            pystray.MenuItem(
                "暂停语音监听",
                self.on_toggle_pause,
                checked=lambda _item: self.paused,
            ),
            pystray.MenuItem("中断当前任务", self.on_abort_task),
            pystray.MenuItem("重置对话记忆", self.on_reset_session),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("红莉栖音色风格切换", self.build_speaker_submenu()),
            pystray.MenuItem("语音速度/画质 (步数切换)", self.build_quality_submenu()),
            pystray.MenuItem("思考过渡提示", self.build_thinking_cue_submenu()),
            pystray.MenuItem("切换麦克风设备", self.build_mic_submenu()),
            pystray.MenuItem("查看实时运行日志", self.on_open_log),
            pystray.MenuItem("编辑配置文件 (config.json)", self.on_open_config),
            pystray.MenuItem("重新加载配置", self.on_reload_config),
            pystray.MenuItem(
                "开机自动启动",
                self.on_toggle_autostart,
                checked=lambda _item: is_autostart_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 Amadeus 系统", self.on_quit),
        )

        self.tray = pystray.Icon(
            "AmadeusVoiceAssistant",
            create_tray_icon("listening"),
            "Amadeus (牧濑红莉栖) - 正在加载语音模型...",
            menu,
        )
        try:
            self.tray.run()
        finally:
            self.running = False
            if os.path.exists(PID_PATH):
                try:
                    os.remove(PID_PATH)
                except Exception:
                    pass


def stop_existing_instance():
    if os.path.exists(PID_PATH):
        try:
            pid = int(open(PID_PATH, "r", encoding="utf-8").read().strip())
            if psutil.pid_exists(pid):
                p = psutil.Process(pid)
                if "python" in p.name().lower():
                    for ch in p.children(recursive=True):
                        try:
                            ch.kill()
                        except Exception:
                            pass
                    p.kill()
                    print(f"已停止运行中的 Amadeus 进程 (PID={pid})")
        except Exception as e:
            print(f"停止进程提示: {e}")
        try:
            os.remove(PID_PATH)
        except Exception:
            pass


def main():
    if "--stop" in sys.argv:
        stop_existing_instance()
        return

    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\AmadeusVoiceAssistantMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:
        log("检测到 Amadeus 已在后台运行中，无需重复启动。")
        ctypes.windll.user32.MessageBoxW(
            0,
            "Amadeus (牧濑红莉栖) 已经在系统托盘后台运行中！\n\n"
            "• 直接喊「Amadeus」「红莉栖」或「克里斯蒂娜」即可唤醒\n"
            "• 按 Alt + Shift + A 可随时手动呼叫\n"
            "• 右键右下角托盘『A』字图标可切换红莉栖三种音色或退出",
            "Amadeus 系统运行中",
            0x40,
        )
        return

    app = AmadeusAssistant()
    if "--no-greeting" in sys.argv:
        app.cfg["startup_greeting"] = False
    app.run()
    _ = mutex


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback

        log("FATAL_EXIT:\n" + traceback.format_exc())
        raise
