import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import time
import urllib.request
import psutil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
PID_PATH = os.path.join(BASE_DIR, "stage_host.pid")
LOG_PATH = os.path.join(BASE_DIR, "amadeus.log")
PROFILE_DIR = os.path.join(BASE_DIR, "stage_edge_profile")
STAGE_TITLE = "Amadeus Stage // LabMem 004"

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

user32 = ctypes.windll.user32

# Win32 constants
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_POPUP = 0x80000000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_BORDER = 0x00800000
WS_EX_APPWINDOW = 0x00040000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_WINDOWEDGE = 0x00000100
WS_EX_CLIENTEDGE = 0x00000200
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SW_HIDE = 0
SW_SHOWNA = 8
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
MONITORINFOF_PRIMARY = 1
RDW_INVALIDATE = 0x0001
RDW_ERASE = 0x0004
RDW_ALLCHILDREN = 0x0080
RDW_UPDATENOW = 0x0100


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def log(msg: str):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [StageHost] {msg}"
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return {}


def find_edge() -> str:
    for p in EDGE_CANDIDATES:
        if os.path.exists(p):
            return p
    return "msedge.exe"


def get_monitors() -> list[dict]:
    mons = []
    MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )

    def _cb(hmon, _hdc, _lprect, _lparam):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcMonitor
            mons.append({
                "x": r.left,
                "y": r.top,
                "w": r.right - r.left,
                "h": r.bottom - r.top,
                "primary": bool(mi.dwFlags & MONITORINFOF_PRIMARY),
            })
        return True

    user32.EnumDisplayMonitors(0, 0, MONITORENUMPROC(_cb), 0)
    return mons


def get_target_monitor_rect(pref) -> dict:
    mons = get_monitors()
    if not mons:
        return {"x": 0, "y": 0, "w": 1920, "h": 1080, "primary": True}
    s = str(pref).strip().lower()
    if s in ("auto", "secondary", ""):
        for m in mons:
            if not m["primary"]:
                return m
        return mons[0]
    try:
        idx = int(s)
        if 0 <= idx < len(mons):
            return mons[idx]
    except Exception:
        pass
    return mons[0]


def get_window_text(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def find_stage_hwnd(timeout: float = 18.0) -> int:
    deadline = time.time() + timeout
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    while time.time() < deadline:
        found = [0]

        def _cb(hwnd, _lp):
            if user32.IsWindowVisible(hwnd) and get_class_name(hwnd) == "Chrome_WidgetWin_1":
                if STAGE_TITLE in get_window_text(hwnd):
                    found[0] = hwnd
                    return False
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        if found[0]:
            return found[0]
        time.sleep(0.35)
    return 0


def remove_from_taskbar(hwnd: int):
    """通过 Windows Shell COM 接口 ITaskbarList::DeleteTab 彻底移除任务栏按钮（如地球图标）。"""
    try:
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        CLSID_TaskbarList = GUID(0x56FDF344, 0xFD6D, 0x11D0, (ctypes.c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90))
        IID_ITaskbarList = GUID(0x56FDF342, 0xFD6D, 0x11D0, (ctypes.c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90))
        CLSCTX_INPROC_SERVER = 1

        ptr = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(
            ctypes.byref(CLSID_TaskbarList),
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(IID_ITaskbarList),
            ctypes.byref(ptr),
        )
        if hr == 0 and ptr.value:
            vtbl = ctypes.cast(ptr.value, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            hr_init = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[3])
            delete_tab = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.HWND)(vtbl[5])
            release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
            hr_init(ptr.value)
            delete_tab(ptr.value, hwnd)
            release(ptr.value)
    except Exception as e:
        log(f"remove_from_taskbar 提示: {e}")


def attach_to_wallpaper(hwnd: int, rect: dict) -> str:
    """Windows 11 24H2/26H2 Raised Desktop 优先路径 + 传统 WorkerW 回退路径。"""
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    progman = user32.FindWindowW("Progman", "Program Manager")
    if not progman:
        return "no_progman"
    res = ctypes.c_ulong()
    user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, ctypes.byref(res))
    time.sleep(0.15)

    # 先隐藏窗口再修改样式并挂载父级，避免 Explorer 保留旧任务栏图标
    user32.ShowWindow(hwnd, SW_HIDE)
    remove_from_taskbar(hwnd)

    # 去除边框与任务栏按钮
    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    style &= ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU | WS_BORDER)
    style |= (WS_CHILD | WS_VISIBLE)
    user32.SetWindowLongW(hwnd, GWL_STYLE, style)

    exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    exstyle &= ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE)
    exstyle |= (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exstyle)

    rx = rect["x"] - vx
    ry = rect["y"] - vy

    defview = user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
    if defview:
        user32.SetParent(hwnd, progman)
        user32.SetWindowPos(
            hwnd, defview, rx, ry, rect["w"], rect["h"],
            SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        user32.ShowWindow(hwnd, SW_SHOWNA)
        remove_from_taskbar(hwnd)
        time.sleep(0.3)
        remove_from_taskbar(hwnd)
        return "progman_raised_desktop"

    # Legacy WorkerW fallback
    target_workerw = [0]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _find_worker(w, _lp):
        if user32.FindWindowExW(w, 0, "SHELLDLL_DefView", None):
            target_workerw[0] = user32.FindWindowExW(0, w, "WorkerW", None)
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(_find_worker), 0)
    if target_workerw[0]:
        user32.SetParent(hwnd, target_workerw[0])
        user32.SetWindowPos(
            hwnd, 0, rx, ry, rect["w"], rect["h"],
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        user32.ShowWindow(hwnd, SW_SHOWNA)
        remove_from_taskbar(hwnd)
        time.sleep(0.3)
        remove_from_taskbar(hwnd)
        return "legacy_workerw"

    return "fallback_failed"


def attach_as_window(hwnd: int, rect: dict):
    user32.SetParent(hwnd, 0)
    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    style &= ~(WS_CHILD | WS_CAPTION | WS_THICKFRAME | WS_BORDER)
    style |= (WS_POPUP | WS_VISIBLE)
    user32.SetWindowLongW(hwnd, GWL_STYLE, style)
    exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    exstyle |= WS_EX_TOOLWINDOW
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exstyle)
    user32.SetWindowPos(
        hwnd, 0, rect["x"], rect["y"], rect["w"], rect["h"],
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
    )


def refresh_desktop():
    progman = user32.FindWindowW("Progman", "Program Manager")
    if progman:
        user32.RedrawWindow(progman, None, None, RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW)


def stop_existing():
    if os.path.exists(PID_PATH):
        try:
            pid = int(open(PID_PATH, "r", encoding="utf-8").read().strip())
            if psutil.pid_exists(pid) and pid != os.getpid():
                p = psutil.Process(pid)
                for ch in p.children(recursive=True):
                    try:
                        ch.kill()
                    except Exception:
                        pass
                p.kill()
        except Exception:
            pass
        try:
            os.remove(PID_PATH)
        except Exception:
            pass
    # 清理残余使用 stage_edge_profile 的 Edge 进程
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cl = " ".join(proc.info.get("cmdline") or [])
            if "stage_edge_profile" in cl:
                proc.kill()
        except Exception:
            pass
    refresh_desktop()


def send_gaze(port: int, nx: float, ny: float, opener):
    body = json.dumps({"type": "gaze", "x": round(nx, 3), "y": round(ny, 3)}).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/event",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        opener.open(req, timeout=0.6).read()
    except Exception:
        pass


def main():
    if "--stop" in sys.argv:
        stop_existing()
        return

    stop_existing()
    with open(PID_PATH, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))

    cfg = load_config()
    port = int(cfg.get("stage_port", 9882))
    mode = str(cfg.get("stage_mode", "wallpaper")).lower().strip()
    mon_pref = cfg.get("stage_monitor", "auto")
    rect = get_target_monitor_rect(mon_pref)

    os.makedirs(PROFILE_DIR, exist_ok=True)
    edge = find_edge()
    cmd = [
        edge,
        f"--app=http://127.0.0.1:{port}/",
        "--kiosk",
        "--edge-kiosk-type=fullscreen",
        f"--user-data-dir={PROFILE_DIR}",
        "--autoplay-policy=no-user-gesture-required",
        "--no-first-run",
        "--disable-session-crashed-bubble",
        "--disable-infobars",
        f"--window-position={rect['x']},{rect['y']}",
        f"--window-size={rect['w']},{rect['h']}",
    ]
    edge_proc = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NO_WINDOW)
    log(f"已启动 Edge 舞台窗口 (mode={mode}, monitor={rect['w']}x{rect['h']}@({rect['x']},{rect['y']}))")

    hwnd = find_stage_hwnd(timeout=18.0)
    if not hwnd:
        log("未找到 Live2D 舞台窗口 HWND，退出宿主。")
        try:
            edge_proc.terminate()
        except Exception:
            pass
        return

    if mode == "wallpaper":
        how = attach_to_wallpaper(hwnd, rect)
        log(f"舞台窗口已嵌入桌面壁纸层: hwnd={hex(hwnd)} mode={how}")
    else:
        attach_as_window(hwnd, rect)
        log(f"舞台窗口以独立无边框模式运行: hwnd={hex(hwnd)}")

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    pt = POINT()
    last_xy = (-99999, -99999)
    last_check = time.time()
    last_mode = mode
    last_mon_pref = str(mon_pref)
    last_rect = rect
    tb_cleanup_done = False
    attach_ts = time.time()

    try:
        while user32.IsWindow(hwnd):
            if mode == "wallpaper" and not tb_cleanup_done and (time.time() - attach_ts) >= 2.0:
                remove_from_taskbar(hwnd)
                tb_cleanup_done = True
            # 1) 15Hz 转发全局鼠标位置驱动 Live2D 眼神与轻微转头
            if user32.GetCursorPos(ctypes.byref(pt)):
                if abs(pt.x - last_xy[0]) >= 6 or abs(pt.y - last_xy[1]) >= 6:
                    last_xy = (pt.x, pt.y)
                    cx = last_rect["x"] + last_rect["w"] * 0.5
                    cy = last_rect["y"] + last_rect["h"] * 0.45
                    nx = max(-1.0, min(1.0, (pt.x - cx) / max(1.0, last_rect["w"] * 0.6)))
                    ny = max(-1.0, min(1.0, (pt.y - cy) / max(1.0, last_rect["h"] * 0.6)))
                    send_gaze(port, nx, ny, opener)

            # 2) 每 2.5s 热检测屏幕插拔或 config.json 切换
            now = time.time()
            if now - last_check >= 2.5:
                last_check = now
                cur_cfg = load_config()
                if not cur_cfg.get("stage_enabled", True):
                    log("配置已关闭舞台，退出宿主。")
                    break
                cur_mode = str(cur_cfg.get("stage_mode", "wallpaper")).lower().strip()
                cur_mon = str(cur_cfg.get("stage_monitor", "auto"))
                cur_rect = get_target_monitor_rect(cur_mon)
                if cur_mode != last_mode or cur_mon != last_mon_pref or cur_rect != last_rect:
                    last_mode = cur_mode
                    last_mon_pref = cur_mon
                    last_rect = cur_rect
                    if cur_mode == "wallpaper":
                        how = attach_to_wallpaper(hwnd, cur_rect)
                        log(f"热更新为壁纸层模式 ({how}): {cur_rect}")
                    else:
                        attach_as_window(hwnd, cur_rect)
                        log(f"热更新为独立窗口模式: {cur_rect}")
            time.sleep(0.066)
    finally:
        try:
            edge_proc.terminate()
        except Exception:
            pass
        refresh_desktop()
        if os.path.exists(PID_PATH):
            try:
                os.remove(PID_PATH)
            except Exception:
                pass


if __name__ == "__main__":
    main()
