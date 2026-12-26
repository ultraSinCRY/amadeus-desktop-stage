import os
import sys
import urllib.request
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageFilter

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(BASE_DIR, "stage", "tools")
ASSETS_DIR = os.path.join(BASE_DIR, "stage", "assets", "anime")
ROOMS_DIR = os.path.join(ASSETS_DIR, "rooms")
ONNX_PATH = os.path.join(TOOLS_DIR, "isnet-anime.onnx")
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx"


def ensure_model():
    os.makedirs(TOOLS_DIR, exist_ok=True)
    if os.path.exists(ONNX_PATH) and os.path.getsize(ONNX_PATH) > 100_000_000:
        print(f"MODEL_EXISTS: {ONNX_PATH} ({os.path.getsize(ONNX_PATH)} bytes)")
        return
    print(f"DOWNLOADING: {MODEL_URL}")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"})
    )
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "Mozilla/5.0"})
    with opener.open(req, timeout=180) as resp, open(ONNX_PATH, "wb") as f:
        total = 0
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    print(f"DOWNLOADED: {total} bytes")


def build_empty_room_bg():
    """利用 room_reading.jpg 左半部(空椅+书架+桌面) 与 room_experiment.jpg 右半部(空沙发+百叶窗) 无缝合成空实验室背景。"""
    p_left = os.path.join(ROOMS_DIR, "room_reading.jpg")
    p_right = os.path.join(ROOMS_DIR, "room_experiment.jpg")
    out_p = os.path.join(ROOMS_DIR, "bg_empty_lab.jpg")
    im_l = np.array(Image.open(p_left).convert("RGB"), dtype=np.float32)
    im_r = np.array(Image.open(p_right).convert("RGB"), dtype=np.float32)
    h, w, _ = im_l.shape
    # 在 x=940..972 做 32px 平滑羽化过渡
    alpha = np.zeros((1, w, 1), dtype=np.float32)
    x0, x1 = 940, 972
    alpha[:, x1:, :] = 1.0
    ramp = np.linspace(0.0, 1.0, x1 - x0, dtype=np.float32)[None, :, None]
    alpha[:, x0:x1, :] = ramp
    merged = np.clip(im_l * (1.0 - alpha) + im_r * alpha, 0, 255).astype(np.uint8)
    Image.fromarray(merged, "RGB").save(out_p, "JPEG", quality=94)
    print(f"EMPTY_LAB_BG_SAVED: {out_p} ({w}x{h})")
    return out_p


def segment_foreground(session: ort.InferenceSession, img_path: str, out_png: str):
    im = Image.open(img_path).convert("RGB")
    orig_w, orig_h = im.size
    inp_meta = session.get_inputs()[0]
    inp_name = inp_meta.name
    shape = inp_meta.shape
    th = shape[2] if isinstance(shape[2], int) else 1024
    tw = shape[3] if isinstance(shape[3], int) else 1024

    resized = im.resize((tw, th), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    # isnet-anime standard normalization
    arr = (arr - 0.5) / 1.0
    arr = np.transpose(arr, (2, 0, 1))[None, ...]

    outputs = session.run(None, {inp_name: arr})
    pred = outputs[0]
    if pred.ndim == 4:
        mask = pred[0, 0]
    elif pred.ndim == 3:
        mask = pred[0]
    else:
        mask = pred

    mn, mx = float(mask.min()), float(mask.max())
    mask = (mask - mn) / max(1e-6, mx - mn)
    # 干净锐利的动漫描边对比曲线：消除背景灰雾，实体区域 100% 不透明
    mask = np.clip((mask - 0.12) / (0.84 - 0.12), 0.0, 1.0)
    mask_u8 = (mask * 255.0).astype(np.uint8)
    mask_im = Image.fromarray(mask_u8, "L").resize((orig_w, orig_h), Image.Resampling.LANCZOS)
    # 轻微收缩 1px 边缘避免带出背景亮边
    mask_im = mask_im.filter(ImageFilter.MinFilter(3))

    rgba = im.convert("RGBA")
    rgba.putalpha(mask_im)
    rgba.save(out_png, "PNG")
    fg_ratio = float((np.asarray(mask_im) > 128).mean())
    print(f"CUTOUT_SAVED: {out_png} ({orig_w}x{orig_h}, fg_ratio={fg_ratio:.3f})")


def main():
    ensure_model()
    bg_path = build_empty_room_bg()

    providers = ["CPUExecutionProvider"]
    if "CUDAExecutionProvider" in ort.get_available_providers():
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    print("ORT_PROVIDERS:", providers)
    sess = ort.InferenceSession(ONNX_PATH, providers=providers)

    targets = [
        (os.path.join(ASSETS_DIR, "classic", "neutral_closed.jpg"), os.path.join(ASSETS_DIR, "classic", "fg.png")),
        (os.path.join(ASSETS_DIR, "labcoat", "neutral_closed.jpg"), os.path.join(ASSETS_DIR, "labcoat", "fg.png")),
    ]
    if len(sys.argv) >= 3:
        targets = [(sys.argv[1], sys.argv[2])]

    for src, dst in targets:
        if os.path.exists(src):
            segment_foreground(sess, src, dst)

    # 生成可视化校验拼图 cutout_verify.png
    if len(sys.argv) < 3:
        verify_dir = os.path.join(BASE_DIR, "stage", "tools", "_verify")
        os.makedirs(verify_dir, exist_ok=True)
        bg = Image.open(bg_path).convert("RGB").resize((480, 270))
        teal = Image.new("RGB", (480, 270), (24, 62, 74))
        c_fg = Image.open(os.path.join(ASSETS_DIR, "classic", "fg.png")).convert("RGBA").resize((480, 270))
        l_fg = Image.open(os.path.join(ASSETS_DIR, "labcoat", "fg.png")).convert("RGBA").resize((480, 270))
        t1 = teal.copy(); t1.paste(c_fg, (0, 0), c_fg)
        t2 = teal.copy(); t2.paste(l_fg, (0, 0), l_fg)
        sheet = Image.new("RGB", (1440, 270))
        sheet.paste(bg, (0, 0))
        sheet.paste(t1, (480, 0))
        sheet.paste(t2, (960, 0))
        out_sheet = os.path.join(verify_dir, "cutout_verify.png")
        sheet.save(out_sheet)
        print("CUTOUT_VERIFY_SAVED:", out_sheet)


if __name__ == "__main__":
    main()
