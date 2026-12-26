import argparse
import os
import zipfile

DEFAULT_SRC = r"C:\Users\Admin\.gemini\antigravity\scratch\amadeus-assistant"
DEFAULT_OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "character_pack_export.zip")


def collect_files(src_dir: str) -> list[tuple[str, str]]:
    """收集可解耦分发的用户角色素材（严禁包含 config.json / API Key / 日志 / 聊天记录）。"""
    pairs: list[tuple[str, str]] = []
    anime_dir = os.path.join(src_dir, "stage", "assets", "anime")
    if os.path.isdir(anime_dir):
        for root, _, files in os.walk(anime_dir):
            for fn in sorted(files):
                if fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm")):
                    full = os.path.join(root, fn)
                    arc = os.path.relpath(full, src_dir)
                    pairs.append((full, arc))

    # 可选：GPT-SoVITS 角色微调权重（仅权重与参考音频，不含任何配置密钥）
    for sub in ("GPT-SoVITS/GPT_weights_v2Pro", "GPT-SoVITS/SoVITS_weights_v2Pro", "train_kurisu_pro/models"):
        p = os.path.join(src_dir, sub)
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for fn in sorted(files):
                    if fn.lower().endswith((".ckpt", ".pth", ".wav", ".txt")):
                        full = os.path.join(root, fn)
                        arc = os.path.relpath(full, src_dir)
                        pairs.append((full, arc))
    return pairs


def main():
    ap = argparse.ArgumentParser(description="独立打包角色素材与声音权重（与 GitHub 主代码仓库完全隔离）")
    ap.add_argument("--src", default=DEFAULT_SRC, help="本机运行时目录")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出压缩包路径")
    ap.add_argument("--dry-run", action="store_true", help="仅列出待打包文件清单与总大小，不写 zip")
    args = ap.parse_args()

    pairs = collect_files(args.src)
    total_mb = sum(os.path.getsize(f) for f, _ in pairs) / 1048576.0
    print(f"Found {len(pairs)} asset files ({total_mb:.1f} MB) from {args.src}")
    for full, arc in pairs[:40]:
        print(f"  + {arc}  ({os.path.getsize(full)/1048576:.2f} MB)")
    if len(pairs) > 40:
        print(f"  ... ({len(pairs)-40} more files)")

    if args.dry_run:
        print("[DRY-RUN] 未生成压缩包。")
        return

    with zipfile.ZipFile(args.out, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for full, arc in pairs:
            zf.write(full, arc)
    print(f"[DONE] 独立角色包已导出: {args.out} ({os.path.getsize(args.out)/1048576:.1f} MB)")


if __name__ == "__main__":
    main()
