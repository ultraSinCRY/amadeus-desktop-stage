import argparse
import ctypes
import os
import sys
import time

# 开启 Windows Per-Monitor DPI 感知，确保高分屏及多显示器下截图、UIAutomation 与鼠标点击像素 1:1 对齐
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import pyautogui
import pyperclip
from PIL import ImageGrab

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.08


def cmd_screenshot(args):
    out_path = os.path.abspath(args.output)
    img = ImageGrab.grab(all_screens=args.all_screens)
    img.save(out_path)
    if args.all_screens:
        vx = ctypes.windll.user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
        vy = ctypes.windll.user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
        print(
            f"SCREENSHOT_SAVED={out_path} SIZE={img.width}x{img.height} "
            f"VIRTUAL_ORIGIN=({vx},{vy}) NOTE='click_x = image_x + {vx}, click_y = image_y + {vy}'"
        )
    else:
        print(f"SCREENSHOT_SAVED={out_path} SIZE={img.width}x{img.height} ORIGIN=(0,0)")


def cmd_windows(_args):
    import uiautomation as auto

    root = auto.GetRootControl()
    found = 0
    for win in root.GetChildren():
        name = (win.Name or "").strip()
        cls = (win.ClassName or "").strip()
        if not name or win.IsOffscreen:
            continue
        rect = win.BoundingRectangle
        if rect.width() <= 10 or rect.height() <= 10:
            continue
        found += 1
        print(
            f"[{found}] HWND=0x{win.NativeWindowHandle:X} | Title={name!r} | "
            f"Class={cls} | Rect=({rect.left},{rect.top},{rect.right},{rect.bottom})"
        )
    if found == 0:
        print("未检测到可见顶层窗口")


def _find_window(keyword: str):
    import uiautomation as auto

    kw = keyword.lower().strip()
    root = auto.GetRootControl()
    for win in root.GetChildren():
        name = (win.Name or "").strip()
        if kw in name.lower():
            return win
    return None


def cmd_focus(args):
    win = _find_window(args.keyword)
    if not win:
        print(f"NOT_FOUND: 未找到标题包含 {args.keyword!r} 的窗口")
        sys.exit(1)
    hwnd = win.NativeWindowHandle
    SW_RESTORE = 9
    if ctypes.windll.user32.IsIconic(hwnd):
        ctypes.windll.user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.15)
    try:
        win.SetFocus()
        win.SetActive()
    except Exception:
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)
    print(f"FOCUSED: {win.Name}")


def cmd_ui_tree(args):
    import uiautomation as auto

    if args.keyword:
        target = _find_window(args.keyword)
        if not target:
            print(f"NOT_FOUND: 未找到标题包含 {args.keyword!r} 的窗口")
            sys.exit(1)
    else:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        target = auto.ControlFromHandle(hwnd) if hwnd else auto.GetRootControl()

    interactive_types = {
        "ButtonControl",
        "EditControl",
        "MenuItemControl",
        "TabItemControl",
        "ListItemControl",
        "HyperlinkControl",
        "CheckBoxControl",
        "RadioButtonControl",
        "ComboBoxControl",
        "SplitButtonControl",
        "TreeItemControl",
    }

    print(f"WINDOW: {target.Name!r} ({target.ClassName})")
    count = 0

    def walk(ctrl, depth):
        nonlocal count
        if depth > args.max_depth or count >= args.limit:
            return
        try:
            children = ctrl.GetChildren()
        except Exception:
            return
        for ch in children:
            if count >= args.limit:
                return
            try:
                ctype = ch.ControlTypeName
                name = (ch.Name or "").strip()
                rect = ch.BoundingRectangle
                w, h = rect.width(), rect.height()
                if w > 2 and h > 2 and not ch.IsOffscreen:
                    if ctype in interactive_types or (name and depth <= 3):
                        cx = rect.left + w // 2
                        cy = rect.top + h // 2
                        count += 1
                        indent = "  " * depth
                        print(f"{indent}- [{ctype}] {name!r} -> center=({cx}, {cy}) size={w}x{h}")
                walk(ch, depth + 1)
            except Exception:
                continue

    walk(target, 1)
    if count == 0:
        print("未提取到标准 UIAutomation 子控件，请使用 screenshot 结合视觉定位。")


def cmd_click(args):
    orig_x, orig_y = pyautogui.position()
    btn = args.button
    if args.double:
        pyautogui.doubleClick(x=args.x, y=args.y, button=btn)
        action_str = "DOUBLE_CLICKED"
    else:
        pyautogui.click(x=args.x, y=args.y, button=btn)
        action_str = "CLICKED"
    if not args.keep_cursor:
        time.sleep(0.05)
        pyautogui.moveTo(orig_x, orig_y)
    print(f"{action_str} ({args.x}, {args.y}) button={btn} cursor_restored={not args.keep_cursor}")


def cmd_type(args):
    old_clip = None
    try:
        old_clip = pyperclip.paste()
    except Exception:
        pass
    pyperclip.copy(args.text)
    time.sleep(0.08)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.08)
    if args.enter:
        pyautogui.press("enter")
    if old_clip is not None:
        time.sleep(0.12)
        try:
            pyperclip.copy(old_clip)
        except Exception:
            pass
    print(f"TYPED length={len(args.text)} enter={args.enter}")


def cmd_hotkey(args):
    keys = [k.strip().lower() for k in args.keys.replace("-", "+").split("+") if k.strip()]
    pyautogui.hotkey(*keys)
    print(f"HOTKEY {'+'.join(keys)}")


def cmd_volume(args):
    from pycaw.pycaw import AudioUtilities

    device = AudioUtilities.GetSpeakers()
    volume = device.EndpointVolume
    action = args.action.lower().strip()

    if action == "get":
        cur = round(volume.GetMasterVolumeLevelScalar() * 100)
        muted = bool(volume.GetMute())
        print(f"VOLUME={cur}% MUTED={muted}")
    elif action == "mute":
        volume.SetMute(1, None)
        print("VOLUME_MUTED=True")
    elif action == "unmute":
        volume.SetMute(0, None)
        print("VOLUME_MUTED=False")
    elif action == "up":
        cur = volume.GetMasterVolumeLevelScalar()
        nxt = min(1.0, cur + 0.10)
        volume.SetMute(0, None)
        volume.SetMasterVolumeLevelScalar(nxt, None)
        print(f"VOLUME={round(nxt * 100)}%")
    elif action == "down":
        cur = volume.GetMasterVolumeLevelScalar()
        nxt = max(0.0, cur - 0.10)
        volume.SetMasterVolumeLevelScalar(nxt, None)
        print(f"VOLUME={round(nxt * 100)}%")
    else:
        val = max(0, min(100, int(action)))
        volume.SetMute(0, None)
        volume.SetMasterVolumeLevelScalar(val / 100.0, None)
        print(f"VOLUME={val}%")


def main():
    parser = argparse.ArgumentParser(description="Sky Windows Desktop Controller")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_shot = sub.add_parser("screenshot")
    p_shot.add_argument("output", nargs="?", default="last_screen.png")
    p_shot.add_argument("--all-screens", action="store_true", help="截取双屏/多屏完整桌面")
    p_shot.set_defaults(func=cmd_screenshot)

    p_win = sub.add_parser("windows")
    p_win.set_defaults(func=cmd_windows)

    p_foc = sub.add_parser("focus")
    p_foc.add_argument("keyword")
    p_foc.set_defaults(func=cmd_focus)

    p_tree = sub.add_parser("ui-tree")
    p_tree.add_argument("keyword", nargs="?", default="")
    p_tree.add_argument("--max-depth", type=int, default=5)
    p_tree.add_argument("--limit", type=int, default=120)
    p_tree.set_defaults(func=cmd_ui_tree)

    p_clk = sub.add_parser("click")
    p_clk.add_argument("x", type=int)
    p_clk.add_argument("y", type=int)
    p_clk.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p_clk.add_argument("--double", action="store_true")
    p_clk.add_argument("--keep-cursor", action="store_true", help="点击后不将鼠标移回原位置")
    p_clk.set_defaults(func=cmd_click)

    p_typ = sub.add_parser("type")
    p_typ.add_argument("text")
    p_typ.add_argument("--enter", action="store_true")
    p_typ.set_defaults(func=cmd_type)

    p_hk = sub.add_parser("hotkey")
    p_hk.add_argument("keys")
    p_hk.set_defaults(func=cmd_hotkey)

    p_vol = sub.add_parser("volume")
    p_vol.add_argument("action", help="0-100 | up | down | mute | unmute | get")
    p_vol.set_defaults(func=cmd_volume)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
