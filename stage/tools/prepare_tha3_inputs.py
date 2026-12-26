import argparse
import os
import shutil
import zipfile
from PIL import Image
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS_DIR = os.path.join(BASE_DIR, "stage", "assets", "anime")


def prepare_one(fg_path: str, out_path: str, head_cx: float | None, head_cy: float | None, head_h: float | None):
    im = Image.open(fg_path).convert("RGBA")
    arr = np.array(im)
    ys, xs = np.where(arr[:, :, 3] > 20)
    if len(ys) == 0:
        raise RuntimeError(f"Empty alpha channel in {fg_path}")

    # 自动估算：以人物顶部往下约 24% 作为头部高度，居中对齐 THA3 规范框 (256, 128), head=128px
    top_y, bot_y = float(ys.min()), float(ys.max())
    fg_h = max(100.0, bot_y - top_y)
    if head_cx is None:
        top_ys = np.where((ys <= top_y + fg_h * 0.25))
        head_cx = float(np.median(xs[top_ys]))
    if head_h is None:
        head_h = fg_h * 0.28
    if head_cy is None:
        head_cy = top_y + head_h * 0.56

    side = int(round(head_h * 4.0))
    left = int(round(head_cx - side * 0.5))
    top = int(round(head_cy - side * 0.25))

    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sx0, sy0 = max(0, left), max(0, top)
    sx1, sy1 = min(im.width, left + side), min(im.height, top + side)
    canvas.paste(im.crop((sx0, sy0, sx1, sy1)), (sx0 - left, sy0 - top))
    out = canvas.resize((512, 512), Image.Resampling.LANCZOS)
    oarr = np.array(out)
    # THA3 规范：所有完全透明像素 RGB 必须置 0，防止边沿色溢
    oarr[oarr[:, :, 3] < 8] = 0
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    Image.fromarray(oarr, "RGBA").save(out_path)
    print(f"[OK] {out_path}  (head_cx={head_cx:.0f}, head_cy={head_cy:.0f}, head_h={head_h:.0f}, side={side})")


def main():
    ap = argparse.ArgumentParser(description="将任意透明背景动漫立绘按 THA3 规范裁剪为 512x512 RGBA")
    ap.add_argument("--input", default="", help="指定单张透明 PNG（留空则自动处理 classic/fg.png 与 labcoat/fg.png）")
    ap.add_argument("--output", default="", help="输出路径（搭配 --input 使用）")
    ap.add_argument("--head-cx", type=float, default=None)
    ap.add_argument("--head-cy", type=float, default=None)
    ap.add_argument("--head-h", type=float, default=None)
    args = ap.parse_args()

    if args.input:
        out_p = args.output or os.path.join(os.path.dirname(args.input), "tha3_512.png")
        prepare_one(args.input, out_p, args.head_cx, args.head_cy, args.head_h)
        return

    for outfit in ("classic", "labcoat"):
        fg = os.path.join(ASSETS_DIR, outfit, "fg.png")
        out_p = os.path.join(ASSETS_DIR, outfit, "tha3_512.png")
        if os.path.isfile(fg):
            prepare_one(fg, out_p, args.head_cx, args.head_cy, args.head_h)
        else:
            print(f"[SKIP] 未找到 {fg}")


if __name__ == "__main__":
    main()
