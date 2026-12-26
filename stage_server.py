import asyncio
import datetime
import json
import mimetypes
import os
import random
import threading
import time
import numpy as np
import soundfile as sf
from aiohttp import WSMsgType, web
from tha3_engine import THA3NeuralRig

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE_DIR = os.path.join(BASE_DIR, "stage")
ROOMS_DIR = os.path.join(STAGE_DIR, "assets", "anime", "rooms")

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/jpeg", ".jpg")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/webm", ".webm")

# 10 大房间状态 × 22 种动作姿势清单（新增图放入 stage/assets/anime/rooms/ 即自动点亮）
ROOM_CATALOG = {
    "experiment": {
        "label": "🔬 实验室 · 核心实验",
        "fallback": "room_experiment.jpg",
        "poses": [
            {"id": "exp_typing",       "label": "双屏敲键盘记笔记",     "file": "room_experiment.jpg"},
            {"id": "exp_oscilloscope", "label": "俯身调示波器旋钮",     "file": "room_exp_oscilloscope.jpg"},
            {"id": "exp_whiteboard",   "label": "白板演算神经公式",     "file": "room_exp_whiteboard.jpg"},
        ],
    },
    "coding": {
        "label": "💻 实验室 · 论文与演算",
        "fallback": "room_experiment.jpg",
        "poses": [
            {"id": "code_thinking",    "label": "托腮盯屏幕思考",       "file": "room_code_thinking.jpg"},
            {"id": "code_stretch",     "label": "久坐伸懒腰揉肩膀",     "file": "room_code_stretch.jpg"},
        ],
    },
    "gadget": {
        "label": "⚡ 实验室 · 未来道具调试",
        "fallback": "room_experiment.jpg",
        "poses": [
            {"id": "gadget_microwave", "label": "观察电话微波炉",       "file": "room_gadget_microwave.jpg"},
            {"id": "gadget_circuit",   "label": "检测电路板与零件",     "file": "room_gadget_circuit.jpg"},
        ],
    },
    "dr_pepper": {
        "label": "🥤 实验室 · 喝胡椒博士",
        "fallback": "room_snack.jpg",
        "poses": [
            {"id": "dp_desk",          "label": "桌前小口喝胡椒博士",   "file": "room_snack.jpg"},
            {"id": "dp_window",        "label": "窗边惬意喝饮料",       "file": "room_dp_window.jpg"},
        ],
    },
    "cup_noodle": {
        "label": "🍜 实验室 · 吃杯面/宵夜",
        "fallback": "room_snack.jpg",
        "poses": [
            {"id": "noodle_eating",    "label": "筷子夹杯面吃宵夜",     "file": "room_noodle_eating.jpg"},
            {"id": "noodle_waiting",   "label": "等泡面三分钟",         "file": "room_noodle_waiting.jpg"},
        ],
    },
    "reading": {
        "label": "📖 实验室 · 沙发研读",
        "fallback": "room_reading.jpg",
        "poses": [
            {"id": "read_sofa",        "label": "窗边沙发捧书研读",     "file": "room_reading.jpg"},
            {"id": "read_notes",       "label": "翻期刊做批注",         "file": "room_read_notes.jpg"},
        ],
    },
    "phone": {
        "label": "📱 实验室 · 偷偷刷 @channel",
        "fallback": "room_reading.jpg",
        "poses": [
            {"id": "phone_smirk",      "label": "沙发低头偷笑刷帖",     "file": "room_phone_smirk.jpg"},
            {"id": "phone_startled",   "label": "像被抓包慌忙收手机",   "file": "room_phone_startled.jpg"},
        ],
    },
    "tidying": {
        "label": "🧹 实验室 · 整理书架与论文",
        "fallback": "room_experiment.jpg",
        "poses": [
            {"id": "tidy_shelf",       "label": "踮脚拿高处参考书",     "file": "room_tidy_shelf.jpg"},
            {"id": "tidy_desk",        "label": "整理桌面草稿纸",       "file": "room_tidy_desk.jpg"},
        ],
    },
    "window": {
        "label": "🪟 实验室 · 窗边眺望秋叶原",
        "fallback": "room_reading.jpg",
        "poses": [
            {"id": "win_gaze",         "label": "百叶窗边托腮远眺",     "file": "room_win_gaze.jpg"},
            {"id": "win_sigh",         "label": "靠墙抱臂轻叹气",       "file": "room_win_sigh.jpg"},
        ],
    },
    "resting": {
        "label": "💤 实验室 · 犯困与小憩",
        "fallback": "room_reading.jpg",
        "poses": [
            {"id": "rest_desk",        "label": "趴桌安静小憩",         "file": "room_rest_desk.jpg"},
            {"id": "rest_sofa",        "label": "蜷在沙发上小睡",       "file": "room_rest_sofa.jpg"},
            {"id": "rest_yawn",        "label": "刚醒揉眼睛打哈欠",     "file": "room_rest_yawn.jpg"},
        ],
    },
}


class AmadeusStageServer:
    """本地轻量 HTTP + WebSocket 舞台服务，驱动 2.5D 骨骼动画舞台、10 状态 × 22 动作自主作息与日语 5 元音口型。"""

    VALID_OUTFITS = ("auto", "classic", "labcoat")
    VALID_ACTIVITIES = tuple(ROOM_CATALOG.keys())

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9882,
        outfit_mode: str = "auto",
        activity_mode: str = "auto",
        logger=None,
    ):
        self.host = host
        self.port = int(port)
        self._log = logger or (lambda msg: None)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._scheduler_task: asyncio.Task | None = None
        self._clients: set[web.WebSocketResponse] = set()
        self._ready = threading.Event()
        self._lip_gen = 0
        self._lip_lock = threading.Lock()
        self._frame_sending = False
        self._tha3: THA3NeuralRig | None = THA3NeuralRig(
            frame_callback=self._broadcast_frame_bytes,
            has_clients_fn=lambda: bool(self._clients),
            target_fps=28.0,
            logger=self._log,
        )

        om = str(outfit_mode or "auto").lower().strip()
        if om not in self.VALID_OUTFITS:
            om = "auto"
        am = str(activity_mode or "auto").lower().strip()
        if am == "snack":
            am = "dr_pepper"
        if am != "auto" and am not in self.VALID_ACTIVITIES:
            am = "auto"

        init_act = self._pick_auto_activity() if am == "auto" else am
        init_pose = self._pick_pose_for_activity(init_act)
        self.state = {
            "state": "idle",
            "activity": init_act,
            "pose": init_pose,
            "activity_mode": am,
            "outfit_mode": om,
            "emotion": "neutral",
            "subtitle": {"zh": "", "ja": "", "show": False},
        }

    @staticmethod
    def build_manifest() -> dict:
        states = {}
        total_poses = 0
        available_poses = 0
        available_videos = 0
        for st_id, meta in ROOM_CATALOG.items():
            fb = f"/assets/anime/rooms/{meta['fallback']}"
            poses_out = []
            for p in meta["poses"]:
                total_poses += 1
                fp = os.path.join(ROOMS_DIR, p["file"])
                exists = os.path.exists(fp)
                if exists:
                    available_poses += 1
                stem = os.path.splitext(p["file"])[0]
                video_url = ""
                for ext in (".mp4", ".webm"):
                    vp = os.path.join(ROOMS_DIR, stem + ext)
                    if os.path.exists(vp) and os.path.getsize(vp) > 10_000:
                        video_url = f"/assets/anime/rooms/{stem}{ext}"
                        available_videos += 1
                        break
                poses_out.append({
                    "id": p["id"],
                    "label": p["label"],
                    "file_url": f"/assets/anime/rooms/{p['file']}",
                    "exists": exists,
                    "video_url": video_url,
                    "has_video": bool(video_url),
                    "fallback_url": fb,
                })
            states[st_id] = {
                "id": st_id,
                "label": meta["label"],
                "fallback_url": fb,
                "poses": poses_out,
            }
        return {
            "states": states,
            "total_states": len(states),
            "total_poses": total_poses,
            "available_poses": available_poses,
            "available_videos": available_videos,
            "empty_bg_exists": os.path.exists(os.path.join(ROOMS_DIR, "bg_empty_lab.jpg")),
            "classic_fg_exists": os.path.exists(os.path.join(STAGE_DIR, "assets", "anime", "classic", "fg.png")),
            "labcoat_fg_exists": os.path.exists(os.path.join(STAGE_DIR, "assets", "anime", "labcoat", "fg.png")),
        }

    @staticmethod
    def _pick_pose_for_activity(activity: str, exclude_pose: str | None = None) -> str:
        meta = ROOM_CATALOG.get(activity) or ROOM_CATALOG["experiment"]
        poses = [p["id"] for p in meta["poses"]]
        if exclude_pose and len(poses) > 1 and exclude_pose in poses:
            poses = [p for p in poses if p != exclude_pose]
        return random.choice(poses)

    @staticmethod
    def _pick_auto_activity() -> str:
        now = datetime.datetime.now()
        hm = now.hour * 60 + now.minute
        if 390 <= hm < 690:  # 06:30–11:30
            pool = [("experiment", 40), ("coding", 20), ("gadget", 15), ("dr_pepper", 10), ("tidying", 8), ("window", 7)]
        elif (690 <= hm < 810) or (1080 <= hm < 1200):  # 11:30–13:30 / 18:00–20:00
            pool = [("cup_noodle", 35), ("dr_pepper", 25), ("phone", 15), ("reading", 15), ("window", 10)]
        elif 810 <= hm < 1080:  # 13:30–18:00
            pool = [("experiment", 30), ("coding", 20), ("gadget", 15), ("dr_pepper", 12), ("reading", 10), ("tidying", 7), ("phone", 6)]
        elif 1200 <= hm < 1380:  # 20:00–23:00
            pool = [("reading", 25), ("phone", 20), ("experiment", 20), ("cup_noodle", 15), ("window", 12), ("coding", 8)]
        else:  # 23:00–06:30
            pool = [("resting", 50), ("phone", 18), ("reading", 15), ("cup_noodle", 10), ("window", 7)]
        names = [p[0] for p in pool]
        weights = [p[1] for p in pool]
        return random.choices(names, weights=weights, k=1)[0]

    @staticmethod
    def infer_emotion(text: str) -> str:
        s = (text or "").strip()
        if not s:
            return "neutral"
        if any(k in s for k in ("才不是", "笨蛋", "变态", "哼", "少来", "克里斯蒂娜", "助手", "烦死", "真是的", "别误会", "别盯着")):
            return "tsundere"
        if any(k in s for k in ("谢谢", "害羞", "脸红", "栗悟饭", "龟派气功", "别、别", "谢、谢", "算、算了", "才、才没有", "不好意思")):
            return "shy"
        if any(k in s for k in ("什么", "居然", "不会吧", "诶", "啊？", "！？", "竟然", "真的吗", "吓")):
            return "surprised"
        if any(k in s for k in ("开心", "不错", "早安", "早啊", "晚安", "哈哈", "很好", "恭喜", "加油", "喜欢", "Dr Pepper", "胡椒博士")):
            return "happy"
        if any(k in s for k in ("实验", "数据", "逻辑", "分析", "时间", "记忆", "脑科学", "提醒", "注意", "重要", "结论", "确认")):
            return "serious"
        return "neutral"

    def sync_activity_from_text(self, text: str):
        if self.state.get("activity_mode") != "auto":
            return
        s = (text or "").strip()
        if not s:
            return
        new_act = None
        if any(k in s for k in ("微波炉", "未来道具", "香蕉", "电路", "万用表")):
            new_act = "gadget"
        elif any(k in s for k in ("胡椒博士", "Dr Pepper", "dr pepper", "可乐", "汽水")):
            new_act = "dr_pepper"
        elif any(k in s for k in ("杯面", "泡面", "宵夜", "饿", "吃饭", "早饭", "午饭", "晚饭")):
            new_act = "cup_noodle"
        elif any(k in s for k in ("论坛", "@channel", "栗悟饭", "手机", "帖子")):
            new_act = "phone"
        elif any(k in s for k in ("论文", "代码", "公式", "演算", "写完")):
            new_act = "coding"
        elif any(k in s for k in ("整理", "书架", "收拾", "找书")):
            new_act = "tidying"
        elif any(k in s for k in ("窗外", "天气", "秋叶原", "发呆", "阳光")):
            new_act = "window"
        elif any(k in s for k in ("困", "睡", "晚安", "熬夜", "累", "哈欠")):
            new_act = "resting"
        elif any(k in s for k in ("看书", "沙发", "期刊", "文献")):
            new_act = "reading"
        elif any(k in s for k in ("实验", "数据", "示波器", "脑波", "研究")):
            new_act = "experiment"

        if new_act and new_act != self.state["activity"]:
            self.state["activity"] = new_act
            self.state["pose"] = self._pick_pose_for_activity(new_act)
            self.broadcast({
                "type": "state",
                "state": self.state["state"],
                "activity": new_act,
                "pose": self.state["pose"],
            })

    def _resolve_active_outfit(self) -> str:
        om = self.state.get("outfit_mode", "auto")
        if om in ("classic", "labcoat"):
            return om
        act = self.state.get("activity", "experiment")
        return "labcoat" if act in ("experiment", "coding", "gadget", "tidying") else "classic"

    def _sync_tha3(self):
        if self._tha3 is None:
            return
        self._tha3.update_state(self.state.get("state", "idle"))
        self._tha3.update_emotion(self.state.get("emotion", "neutral"))
        self._tha3.update_outfit(self._resolve_active_outfit())

    def _broadcast_frame_bytes(self, raw_bytes: bytes):
        if not self._clients or self._loop is None or not self._loop.is_running():
            return
        if self._frame_sending:
            return
        self._frame_sending = True
        asyncio.run_coroutine_threadsafe(self._broadcast_bytes_async(raw_bytes), self._loop)

    async def _broadcast_bytes_async(self, raw_bytes: bytes):
        try:
            if not self._clients:
                return
            dead = []
            for ws in list(self._clients):
                try:
                    await ws.send_bytes(raw_bytes)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._clients.discard(ws)
        finally:
            self._frame_sending = False

    def set_outfit_mode(self, mode: str):
        m = str(mode or "auto").lower().strip()
        if m not in self.VALID_OUTFITS:
            m = "auto"
        self.state["outfit_mode"] = m
        self._sync_tha3()
        self.broadcast({
            "type": "config",
            "outfit_mode": self.state["outfit_mode"],
            "activity_mode": self.state["activity_mode"],
            "activity": self.state["activity"],
            "pose": self.state["pose"],
        })

    def set_activity_mode(self, mode: str):
        m = str(mode or "auto").lower().strip()
        if m == "snack":
            m = "dr_pepper"
        if m != "auto" and m not in self.VALID_ACTIVITIES:
            m = "auto"
        self.state["activity_mode"] = m
        self.state["activity"] = self._pick_auto_activity() if m == "auto" else m
        self.state["pose"] = self._pick_pose_for_activity(self.state["activity"])
        self._sync_tha3()
        self.broadcast({
            "type": "config",
            "outfit_mode": self.state["outfit_mode"],
            "activity_mode": self.state["activity_mode"],
            "activity": self.state["activity"],
            "pose": self.state["pose"],
        })

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)

    def stop(self):
        if self._tha3 is not None:
            self._tha3.stop()
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._shutdown_async(), self._loop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    async def _shutdown_async(self):
        if self._scheduler_task and not self._scheduler_task.done():
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except Exception:
                pass
        for ws in list(self._clients):
            try:
                await ws.close()
            except Exception:
                pass
        self._clients.clear()
        if self._runner:
            try:
                await self._runner.cleanup()
            except Exception:
                pass
        if self._loop:
            self._loop.stop()

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._start_app())
            self._ready.set()
            loop.run_forever()
        except Exception as e:
            self._log(f"[Stage 服务异常] {e}")
            self._ready.set()
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _activity_loop(self):
        """自主作息调度器：每 4~7 分钟在当前状态内轮换动作姿势，每 2~3 轮切换一次房间状态。"""
        tick = 0
        while True:
            await asyncio.sleep(random.uniform(4 * 60, 7 * 60))
            if self.state.get("state") != "idle":
                continue
            tick += 1
            if self.state.get("activity_mode") == "auto" and tick % 3 == 0:
                new_act = self._pick_auto_activity()
                self.state["activity"] = new_act
                self.state["pose"] = self._pick_pose_for_activity(new_act)
                self._log(f"[Stage 自主作息切换] -> {new_act} ({self.state['pose']})")
            else:
                self.state["pose"] = self._pick_pose_for_activity(
                    self.state["activity"], exclude_pose=self.state.get("pose")
                )
            await self._broadcast_async({
                "type": "state",
                "state": self.state["state"],
                "activity": self.state["activity"],
                "pose": self.state["pose"],
            })

    async def _start_app(self):
        app = web.Application()
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/health", self._handle_health)
        app.router.add_get("/api/manifest", self._handle_manifest)
        app.router.add_get("/ws", self._handle_ws)
        app.router.add_post("/api/event", self._handle_event)
        app.router.add_get("/{tail:.*}", self._handle_static)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        await self._site.start()
        self._scheduler_task = asyncio.create_task(self._activity_loop())
        if self._tha3 is not None:
            self._sync_tha3()
            self._tha3.start_async()
        self._log(f"Amadeus THA3 神经骨骼舞台服务已启动: http://{self.host}:{self.port}/")

    async def _handle_index(self, _request: web.Request):
        p = os.path.join(STAGE_DIR, "index.html")
        if not os.path.exists(p):
            return web.Response(text="stage/index.html not found", status=404)
        return web.FileResponse(p, headers={"Cache-Control": "no-cache"})

    async def _handle_manifest(self, _request: web.Request):
        return web.json_response(self.build_manifest())

    async def _handle_health(self, _request: web.Request):
        return web.json_response({
            "ok": True,
            "clients": len(self._clients),
            "state": self.state["state"],
            "emotion": self.state["emotion"],
            "activity": self.state["activity"],
            "pose": self.state["pose"],
            "activity_mode": self.state["activity_mode"],
            "outfit_mode": self.state["outfit_mode"],
            "tha3_ready": bool(self._tha3 and self._tha3.ready),
            "tha3_alive": bool(self._tha3 and self._tha3._thread and self._tha3._thread.is_alive()),
            "tha3_active": bool(self._tha3 and self._tha3.active),
            "tha3_fps": float(self._tha3.fps) if self._tha3 else 0.0,
            "tha3_sr": bool(self._tha3 and self._tha3.sr_enabled),
            "tha3_size": int(self._tha3.out_size) if self._tha3 else 512,
            "tha3_error": (self._tha3.error if self._tha3 else None),
        })

    async def _handle_static(self, request: web.Request):
        tail = request.match_info.get("tail", "").lstrip("/\\")
        norm = os.path.normpath(os.path.join(STAGE_DIR, tail))
        if not norm.startswith(os.path.normpath(STAGE_DIR)) or not os.path.isfile(norm):
            return web.Response(status=404)
        headers = {}
        if norm.endswith((".html", ".js", ".css", ".json")):
            headers["Cache-Control"] = "no-cache"
        else:
            headers["Cache-Control"] = "public, max-age=86400"
        return web.FileResponse(norm, headers=headers)

    async def _handle_ws(self, request: web.Request):
        ws = web.WebSocketResponse(heartbeat=25)
        await ws.prepare(request)
        self._clients.add(ws)
        try:
            snap = {"type": "snapshot", **self.state}
            await ws.send_str(json.dumps(snap, ensure_ascii=False))
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                        if data.get("type") == "ping":
                            await ws.send_str('{"type":"pong"}')
                    except Exception:
                        pass
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            self._clients.discard(ws)
        return ws

    async def _handle_event(self, request: web.Request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid json"}, status=400)
        if not isinstance(data, dict):
            return web.json_response({"ok": False, "error": "dict required"}, status=400)
        if "state" in data and data.get("type") in (None, "state", "snapshot"):
            self.state["state"] = str(data["state"])
        if "activity" in data:
            act = str(data["activity"])
            if act == "snack":
                act = "dr_pepper"
            if act in self.VALID_ACTIVITIES:
                self.state["activity"] = act
                if "pose" not in data:
                    self.state["pose"] = self._pick_pose_for_activity(act)
        if "pose" in data:
            self.state["pose"] = str(data["pose"])
        if "activity_mode" in data:
            am = str(data["activity_mode"]).lower().strip()
            if am == "snack":
                am = "dr_pepper"
            if am == "auto" or am in self.VALID_ACTIVITIES:
                self.state["activity_mode"] = am
        if "outfit_mode" in data:
            om = str(data["outfit_mode"]).lower().strip()
            if om in self.VALID_OUTFITS:
                self.state["outfit_mode"] = om
        if "emotion" in data:
            self.state["emotion"] = str(data["emotion"])
        if "subtitle" in data and isinstance(data["subtitle"], dict):
            self.state["subtitle"] = data["subtitle"]
        if self._tha3 is not None:
            self._sync_tha3()
            if data.get("type") == "gaze":
                self._tha3.update_gaze(data.get("x", 0.0), data.get("y", 0.0))
            elif data.get("type") == "lip":
                self._tha3.update_lip(data.get("v", 0.0), data.get("viseme", "closed"))
            elif data.get("type") == "motion":
                self._tha3.trigger_motion(data.get("motion", ""))
        await self._broadcast_async(data)
        return web.json_response({"ok": True, "clients": len(self._clients)})

    async def _broadcast_async(self, payload: dict):
        if not self._clients:
            return
        raw = json.dumps(payload, ensure_ascii=False)
        dead = []
        for ws in list(self._clients):
            try:
                await ws.send_str(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    def broadcast(self, payload: dict):
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._broadcast_async(payload), self._loop)

    def push_state(self, state: str, activity: str | None = None):
        self.state["state"] = str(state)
        if activity is not None and activity in self.VALID_ACTIVITIES:
            self.state["activity"] = str(activity)
            self.state["pose"] = self._pick_pose_for_activity(activity)
        self._sync_tha3()
        self.broadcast({
            "type": "state",
            "state": self.state["state"],
            "activity": self.state["activity"],
            "pose": self.state["pose"],
        })

    def push_emotion(self, emotion: str):
        self.state["emotion"] = str(emotion)
        self._sync_tha3()
        self.broadcast({"type": "emotion", "emotion": self.state["emotion"]})

    def push_motion(self, motion: str):
        if self._tha3 is not None:
            self._tha3.trigger_motion(motion)
        self.broadcast({"type": "motion", "motion": str(motion)})

    def set_tts_busy(self, busy: bool):
        if self._tha3 is not None:
            self._tha3.set_tts_busy(busy)

    def push_subtitle(self, zh: str, ja: str = "", show: bool = True):
        sub = {"zh": str(zh or ""), "ja": str(ja or ""), "show": bool(show)}
        self.state["subtitle"] = sub
        self.broadcast({"type": "subtitle", **sub})

    def stop_lipsync(self):
        with self._lip_lock:
            self._lip_gen += 1
        if self._tha3 is not None:
            self._tha3.update_lip(0.0, "closed")
        self.broadcast({"type": "lip", "v": 0.0, "viseme": "closed"})

    @staticmethod
    def analyze_wav_visemes(wav_path: str, fps: float = 30.0) -> list[tuple[float, str]]:
        """分析本地日语 WAV 的 30fps 音节包络与共振峰频带，生成 (open_amt, viseme) 序列。"""
        audio, sr = sf.read(wav_path, dtype="float32")
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)
        hop = max(1, int(sr / fps))
        win_len = max(hop, int(sr * 0.025))
        if len(audio) < win_len:
            return [(0.0, "closed")]
        n_frames = max(1, len(audio) // hop)
        hann = np.hanning(win_len).astype(np.float32)
        freqs = np.fft.rfftfreq(win_len, d=1.0 / float(sr))
        m_low = (freqs >= 250.0) & (freqs < 650.0)
        m_mid1 = (freqs >= 650.0) & (freqs < 1150.0)
        m_mid2 = (freqs >= 1150.0) & (freqs < 1900.0)
        m_high = (freqs >= 1900.0) & (freqs <= 3400.0)

        rms_arr = np.zeros(n_frames, dtype=np.float32)
        vis_raw: list[str] = []
        for i in range(n_frames):
            center = i * hop + hop // 2
            s0 = max(0, center - win_len // 2)
            s1 = min(len(audio), s0 + win_len)
            seg = audio[s0:s1]
            if len(seg) < win_len:
                seg = np.pad(seg, (0, win_len - len(seg)))
            rms_arr[i] = float(np.sqrt(np.mean(seg * seg)))
            spec = np.abs(np.fft.rfft(seg * hann))
            e_low = float(np.mean(spec[m_low])) if np.any(m_low) else 0.0
            e_mid1 = float(np.mean(spec[m_mid1])) if np.any(m_mid1) else 0.0
            e_mid2 = float(np.mean(spec[m_mid2])) if np.any(m_mid2) else 0.0
            e_high = float(np.mean(spec[m_high])) if np.any(m_high) else 0.0

            if e_high / (e_mid1 + e_mid2 + 1e-6) > 0.42:
                vis_raw.append("i")
            elif e_mid1 > e_low * 0.75 and e_mid1 >= e_high:
                vis_raw.append("a")
            elif e_high > e_low * 0.35:
                vis_raw.append("e")
            elif e_low > e_mid2 * 1.15:
                vis_raw.append("o")
            else:
                vis_raw.append("u")

        peak = float(np.percentile(rms_arr, 96)) if len(rms_arr) > 0 else 0.1
        peak = max(peak, 0.035)
        norm = np.clip((rms_arr - peak * 0.10) / (peak * 0.90), 0.0, 1.0)
        k = 5
        local_mean = np.convolve(norm, np.ones(k, dtype=np.float32) / k, mode="same")
        out: list[tuple[float, str]] = []
        smooth = 0.0
        cur_vis = "closed"
        cand_vis = "closed"
        cand_cnt = 0
        for i in range(n_frames):
            raw_v = float(norm[i])
            if raw_v < 0.10:
                mod_v = 0.0
            else:
                dip = max(0.35, min(1.18, raw_v / max(0.08, float(local_mean[i]))))
                mod_v = min(1.0, raw_v * (0.72 + 0.38 * dip))
            smooth = smooth * 0.25 + mod_v * 0.75 if mod_v > smooth else smooth * 0.42 + mod_v * 0.58
            if smooth < 0.08:
                out.append((0.0, "closed"))
                cur_vis = "closed"
                cand_cnt = 0
            else:
                v_cand = vis_raw[i]
                if v_cand == cur_vis:
                    cand_cnt = 0
                else:
                    if v_cand == cand_vis:
                        cand_cnt += 1
                    else:
                        cand_vis = v_cand
                        cand_cnt = 1
                    if cur_vis == "closed" or cand_cnt >= 2:
                        cur_vis = v_cand
                        cand_cnt = 0
                out.append((round(min(1.0, max(0.0, smooth)), 3), cur_vis))
        return out

    def start_lipsync_for_wav(
        self, wav_path: str, stop_event: threading.Event | None = None
    ) -> threading.Event:
        local_stop = threading.Event()
        with self._lip_lock:
            self._lip_gen += 1
            my_gen = self._lip_gen

        def _worker():
            try:
                if not wav_path or not os.path.exists(wav_path):
                    return
                fps = 30.0
                frames = self.analyze_wav_visemes(wav_path, fps=fps)
                t0 = time.perf_counter()
                for i, (open_v, viseme) in enumerate(frames):
                    if local_stop.is_set() or (stop_event is not None and stop_event.is_set()):
                        break
                    with self._lip_lock:
                        if my_gen != self._lip_gen:
                            return
                    target_t = t0 + i / fps
                    wait = target_t - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
                    if self._tha3 is not None:
                        self._tha3.update_lip(open_v, viseme)
                    self.broadcast({"type": "lip", "v": open_v, "viseme": viseme})
            except Exception as e:
                self._log(f"[口型同步提示] {e}")
            finally:
                with self._lip_lock:
                    if my_gen == self._lip_gen:
                        if self._tha3 is not None:
                            self._tha3.update_lip(0.0, "closed")
                        self.broadcast({"type": "lip", "v": 0.0, "viseme": "closed"})

        threading.Thread(target=_worker, daemon=True).start()
        return local_stop
