#!/usr/bin/env python3
"""用本機的 ComfyUI 批次產生角色立繪。

在裝有 ComfyUI 的電腦上執行（需要 GPU），本站的雲端部署不會執行這支程式。
只用 Python 標準函式庫；若有安裝 Pillow，會順便轉成網頁用的 WebP。

  # 1. 每個角色先產生 4 張候選圖，存到 generated/（不會提交進 Git）
  python3 scripts/comfy_generate.py --count 4

  # 2. 挑好之後，把選中的圖裝進網站
  python3 scripts/comfy_generate.py --install generated/ting-1101.png ting

  # 只畫某個角色、或換一台 ComfyUI 伺服器
  python3 scripts/comfy_generate.py --only cha --server http://192.168.1.20:8188
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "scripts", "characters.json")
OUT_DIR = os.path.join(ROOT, "generated")
SITE_DIR = os.path.join(ROOT, "site", "assets", "chars")
WEB_SIZE = (768, 1152)  # 網站上的立繪尺寸（2:3）


def build_workflow(cfg: dict, char: dict, seed: int) -> dict:
    """ComfyUI 的 API 格式工作流程：最基本的 SDXL 文生圖。"""
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": cfg["checkpoint"]}},
        "5": {"class_type": "EmptyLatentImage",
              "inputs": {"width": cfg["width"], "height": cfg["height"], "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode",
              "inputs": {"text": f"{cfg['style']}, {char['prompt']}", "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": cfg["negative"], "clip": ["4", 1]}},
        "3": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": cfg["steps"], "cfg": cfg["cfg"],
            "sampler_name": cfg["sampler_name"], "scheduler": cfg["scheduler"], "denoise": 1.0,
            "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": f"level-{char['id']}", "images": ["8", 0]}},
    }


def call(server: str, path: str, payload: dict | None = None) -> bytes:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(server.rstrip("/") + path, data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def generate(server: str, cfg: dict, char: dict, seed: int, timeout: int) -> bytes:
    resp = json.loads(call(server, "/prompt", {"prompt": build_workflow(cfg, char, seed),
                                               "client_id": str(uuid.uuid4())}))
    pid = resp["prompt_id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        hist = json.loads(call(server, f"/history/{pid}"))
        if pid in hist:
            for node in hist[pid].get("outputs", {}).values():
                for img in node.get("images", []):
                    q = urllib.parse.urlencode({"filename": img["filename"],
                                                "subfolder": img.get("subfolder", ""),
                                                "type": img.get("type", "output")})
                    return call(server, f"/view?{q}")
            raise RuntimeError(f"工作完成但沒有輸出圖片：{hist[pid].get('status')}")
        time.sleep(2)
    raise TimeoutError(f"等了 {timeout} 秒還沒畫完")


def install(src: str, char_id: str) -> None:
    os.makedirs(SITE_DIR, exist_ok=True)
    try:
        from PIL import Image  # 選用
    except ImportError:
        dst = os.path.join(SITE_DIR, f"{char_id}.png")
        shutil.copyfile(src, dst)
        print(f"已複製 {dst}（未安裝 Pillow，沒有轉成 WebP；檔案可能偏大）")
        return
    im = Image.open(src).convert("RGB")
    w, h = im.size
    tw, th = WEB_SIZE
    scale = max(tw / w, th / h)
    im = im.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    left = (im.width - tw) // 2
    im = im.crop((left, 0, left + tw, th))  # 保留頭部，從上方裁切
    webp = os.path.join(SITE_DIR, f"{char_id}.webp")
    png = os.path.join(SITE_DIR, f"{char_id}.png")
    im.save(webp, "WEBP", quality=82, method=6)
    im.save(png, "PNG", optimize=True)
    print(f"已輸出 {webp}（{os.path.getsize(webp) // 1024} KB）與 {png}")


def main() -> int:
    ap = argparse.ArgumentParser(description="用 ComfyUI 產生持平的角色立繪")
    ap.add_argument("--server", default="http://127.0.0.1:8188", help="ComfyUI 位址")
    ap.add_argument("--only", help="只產生這個角色（ting / cha / bi / su）")
    ap.add_argument("--count", type=int, default=1, help="每個角色產生幾張候選圖")
    ap.add_argument("--timeout", type=int, default=600, help="每張圖最多等幾秒")
    ap.add_argument("--install", nargs=2, metavar=("圖片", "角色ID"), help="把挑好的圖裝進網站")
    args = ap.parse_args()

    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    ids = [c["id"] for c in cfg["characters"]]

    if args.install:
        src, cid = args.install
        if cid not in ids:
            ap.error(f"角色 ID 必須是 {'、'.join(ids)}")
        install(src, cid)
        return 0

    if cfg["checkpoint"].startswith("請改成"):
        print("請先在 scripts/characters.json 的 checkpoint 填入模型檔名", file=sys.stderr)
        return 2

    chars = [c for c in cfg["characters"] if not args.only or c["id"] == args.only]
    if not chars:
        ap.error(f"找不到角色 {args.only}；可用的有 {'、'.join(ids)}")
    os.makedirs(OUT_DIR, exist_ok=True)
    for char in chars:
        for n in range(args.count):
            seed = char["seed"] + n
            print(f"[{char['name']}] seed {seed} 繪製中…", flush=True)
            png = generate(args.server, cfg, char, seed, args.timeout)
            path = os.path.join(OUT_DIR, f"{char['id']}-{seed}.png")
            with open(path, "wb") as f:
                f.write(png)
            print(f"  → {path}")
    print("\n挑好之後執行：python3 scripts/comfy_generate.py --install generated/<檔名>.png <角色ID>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
