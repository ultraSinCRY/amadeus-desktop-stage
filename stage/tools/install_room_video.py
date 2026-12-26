import argparse
import glob
import json
import os
import urllib.request
from fractions import Fraction

import av
import numpy as np
from PIL import Image

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOMS_DIR = os.path.join(BASE_DIR, "stage", "assets", "anime", "rooms")


def match_room_jpg(first_frame: np.ndarray) -> tuple[str, float]:
    f0_s = np.asarray(Image.fromarray(first_frame).resize((160, 90), Image.Resampling.BILINEAR), dtype=np.float32)
    best_path, best_mad = "", 1e9
    for p in sorted(glob.glob(os.path.join(ROOMS_DIR, "room_*.jpg"))):
        r_s = np.asarray(Image.open(p).convert("RGB").resize((160, 90), Image.Resampling.BILINEAR), dtype=np.float32)
        mad = float(np.mean(np.abs(f0_s - r_s)))
        if mad < best_mad:
            best_mad = mad
            best_path = p
    return best_path, best_mad


def build_corner_mask(h: int, w: int, x_frac: float = 0.78, y_frac: float = 0.90, feather: int = 18) -> np.ndarray:
    """生成右下角水印区域的羽化贴片权重蒙版 (H, W, 1), 值域 [0, 1]。"""
    x0 = int(w * x_frac)
    y0 = int(h * y_frac)
    mask_x = np.zeros(w, dtype=np.float32)
    mask_x[x0:] = 1.0
    if feather > 0 and x0 + feather < w:
        mask_x[x0 : x0 + feather] = np.linspace(0.0, 1.0, feather, dtype=np.float32)
    mask_y = np.zeros(h, dtype=np.float32)
    mask_y[y0:] = 1.0
    if feather > 0 and y0 + feather < h:
        mask_y[y0 : y0 + feather] = np.linspace(0.0, 1.0, feather, dtype=np.float32)
    return (mask_y[:, None] * mask_x[None, :])[:, :, None]


def notify_stage_reload(port: int = 9882):
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/event",
            data=json.dumps({"type": "reload_manifest"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=2):
            print("[Stage] 已发送 reload_manifest 热刷新信号")
    except Exception:
        pass


def install_one(src_mp4: str, target_name: str = "", clean_watermark: bool = True) -> str:
    c = av.open(src_mp4)
    st = c.streams.video[0]
    w, h = st.width, st.height
    fps_frac = st.average_rate if st.average_rate else Fraction(24, 1)
    fps_int = int(round(float(fps_frac)))
    frames = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
    c.close()

    if not frames:
        raise RuntimeError(f"Empty video: {src_mp4}")

    if target_name:
        if not target_name.endswith(".jpg"):
            target_name = os.path.splitext(target_name)[0] + ".jpg"
        ref_jpg = os.path.join(ROOMS_DIR, target_name)
        mad = 0.0
    else:
        ref_jpg, mad = match_room_jpg(frames[0])

    if not os.path.isfile(ref_jpg):
        raise FileNotFoundError(f"Reference image not found: {ref_jpg}")

    stem = os.path.splitext(os.path.basename(ref_jpg))[0]
    out_mp4 = os.path.join(ROOMS_DIR, stem + ".mp4")
    print(f"[Match] {os.path.basename(src_mp4)} -> {stem}.mp4 (MAD={mad:.2f}, {w}x{h}@{fps_int}fps, {len(frames)} frames)")

    # 检查并去除重复尾帧，确保无缝循环无 1 帧停顿
    loop_mad = float(np.mean(np.abs(frames[0].astype(np.float32) - frames[-1].astype(np.float32))))
    if len(frames) > 20 and loop_mad < 5.0:
        frames = frames[:-1]
        print(f"[Loop] 检测到首尾闭合 (MAD={loop_mad:.2f})，已去掉重复尾帧 -> {len(frames)} 帧")

    # 固定机位无损原图贴片去右下角平台水印
    patch_applied = False
    mask = None
    ref_arr = None
    if clean_watermark:
        ref_arr = np.asarray(Image.open(ref_jpg).convert("RGB").resize((w, h), Image.Resampling.LANCZOS), dtype=np.float32)
        y_chk, x_chk = int(h * 0.90), int(w * 0.78)
        diff_br = float(np.mean(np.abs(frames[0][y_chk:, x_chk:].astype(np.float32) - ref_arr[y_chk:, x_chk:])))
        print(f"[Watermark Check] bottom-right diff={diff_br:.2f}")
        if diff_br > 2.5:
            # 用更宽的右下角羽化区覆盖 可灵AI 4.5 Preview / 即梦 / 海螺 等角标文字
            mask = build_corner_mask(h, w, x_frac=0.78, y_frac=0.90, feather=18)
            patch_applied = True
            print("[Watermark Clean] 已启用无损原图羽化贴片覆盖右下角角标")

    tmp_mp4 = out_mp4 + ".tmp.mp4"
    out_c = av.open(tmp_mp4, mode="w", format="mp4", options={"movflags": "+faststart"})
    out_s = out_c.add_stream("libx264", rate=fps_int)
    out_s.width = w
    out_s.height = h
    out_s.pix_fmt = "yuv420p"
    out_s.time_base = Fraction(1, fps_int)
    out_s.options = {"crf": "17", "preset": "medium"}

    for fi, arr in enumerate(frames):
        if patch_applied:
            comp = np.clip(arr.astype(np.float32) * (1.0 - mask) + ref_arr * mask, 0, 255).astype(np.uint8)
        else:
            comp = arr
        vf = av.VideoFrame.from_ndarray(comp, format="rgb24")
        vf.pts = fi
        vf.time_base = Fraction(1, fps_int)
        for pkt in out_s.encode(vf):
            out_c.mux(pkt)
    for pkt in out_s.encode():
        out_c.mux(pkt)
    out_c.close()

    if os.path.exists(out_mp4):
        os.remove(out_mp4)
    os.replace(tmp_mp4, out_mp4)
    print(f"[DONE] {out_mp4} ({os.path.getsize(out_mp4)/1048576:.2f} MB)")
    return out_mp4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", help="输入视频路径（或目录，配合 --batch）")
    ap.add_argument("--target", default="", help="手动指定目标 room_*.jpg 文件名")
    ap.add_argument("--no-clean", action="store_true", help="跳过去角标水印")
    ap.add_argument("--batch", action="store_true", help="批量导入目录内全部 .mp4")
    args = ap.parse_args()

    if args.batch and os.path.isdir(args.video):
        files = sorted(glob.glob(os.path.join(args.video, "*.mp4")))
        for fp in files:
            install_one(fp, clean_watermark=not args.no_clean)
    else:
        install_one(args.video, target_name=args.target, clean_watermark=not args.no_clean)
    notify_stage_reload()


if __name__ == "__main__":
    main()
