import os
import shutil
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or ""


def _opener():
    if PROXY:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener()


def download(url: str, dst: str, min_bytes: int = 1024):
    if os.path.isfile(dst) and os.path.getsize(dst) >= min_bytes:
        print(f"[SKIP] 已存在: {os.path.relpath(dst, ROOT)}")
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    print(f"[DOWN] {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    tmp = dst + ".part"
    with _opener().open(req, timeout=240) as resp, open(tmp, "wb") as f:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp, dst)
    print(f"[OK]   {os.path.relpath(dst, ROOT)} ({os.path.getsize(dst)/1048576:.1f} MB)")


def setup_tha3():
    tha_dir = os.path.join(ROOT, "stage", "tha3_repo")
    std_editor = os.path.join(tha_dir, "data", "models", "standard_half", "editor.pt")
    if not os.path.isfile(os.path.join(tha_dir, "tha3", "util.py")):
        z = os.path.join(tempfile.gettempdir(), "tha3_code.zip")
        download("https://github.com/pkhungurn/talking-head-anime-3-demo/archive/refs/heads/main.zip", z, 100_000)
        os.makedirs(tha_dir, exist_ok=True)
        with zipfile.ZipFile(z, "r") as zf:
            top = zf.namelist()[0].split("/")[0] + "/"
            for m in zf.namelist():
                if not m.startswith(top) or m.endswith("/"):
                    continue
                rel = m[len(top):]
                out = os.path.join(tha_dir, rel)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with zf.open(m) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        os.remove(z)
        # 兼容 PyTorch 2.6+ weights_only=False 并移除非必需 matplotlib 导入
        util_py = os.path.join(tha_dir, "tha3", "util.py")
        txt = open(util_py, "r", encoding="utf-8").read()
        txt = txt.replace("from matplotlib import cm\n", "")
        txt = txt.replace("torch.load(f)", "torch.load(f, weights_only=False)")
        open(util_py, "w", encoding="utf-8").write(txt)
        print("[PATCH] 已适配 tha3/util.py 兼容 PyTorch 2.6+")

    if not os.path.isfile(std_editor):
        mz = os.path.join(tempfile.gettempdir(), "tha3_models.zip")
        download("https://www.dropbox.com/s/y7b8jl4n2euv8xe/talking-head-anime-3-models.zip?dl=1", mz, 50_000_000)
        out_root = os.path.join(tha_dir, "data", "models")
        with zipfile.ZipFile(mz, "r") as zf:
            for name in zf.namelist():
                if ("separable_half/" in name or "standard_half/" in name) and name.endswith(".pt"):
                    variant = "standard_half" if "standard_half/" in name else "separable_half"
                    dst_dir = os.path.join(out_root, variant)
                    os.makedirs(dst_dir, exist_ok=True)
                    dst = os.path.join(dst_dir, os.path.basename(name))
                    with zf.open(name) as s, open(dst, "wb") as d:
                        shutil.copyfileobj(s, d)
        os.remove(mz)
        print("[OK] 已解压 THA3 standard_half & separable_half 权重")


def main():
    print(f"=== Amadeus Desktop Stage 开源模型下载 (proxy={PROXY or 'direct'}) ===")
    setup_tha3()
    download(
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-animevideov3.pth",
        os.path.join(ROOT, "stage", "tha3_repo", "data", "models", "sr", "realesr-animevideov3.pth"),
        2_000_000,
    )
    download(
        "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/model.int8.onnx",
        os.path.join(ROOT, "models", "sense-voice", "model.int8.onnx"),
        100_000_000,
    )
    download(
        "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/tokens.txt",
        os.path.join(ROOT, "models", "sense-voice", "tokens.txt"),
        100_000,
    )
    download(
        "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
        os.path.join(ROOT, "stage", "tools", "isnet-anime.onnx"),
        100_000_000,
    )
    print("=== 全部开源公共模型准备完毕 ===")


if __name__ == "__main__":
    main()
