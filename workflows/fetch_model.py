#!/usr/bin/env python
"""多线程分段下载大模型文件（hf-mirror 单线程太慢）。

实测 hf-mirror 单线程约 460KB/s，2GB 要一个多小时；分段并发能压到十几分钟。
带断点续传：中断后重跑会复用已下完的分段。

用法：
    python workflows/fetch_model.py --url <url> --dst models/checkpoints/xxx.safetensors
    python workflows/fetch_model.py --url <url> --dst ... --threads 8
"""

import argparse
import shutil
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNK = 1 << 20


def probe_size(url):
    """用 Range 探测总大小，顺带确认服务端支持分段。"""
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        content_range = resp.headers.get("Content-Range")
        if not content_range:
            raise SystemExit("服务端不支持分段下载")
        return int(content_range.split("/")[-1])


def fetch_range(url, start, end, path, retries=6):
    """下一段 [start, end]；本地已有且大小正确就直接复用。"""
    want = end - start + 1
    if path.exists() and path.stat().st_size == want:
        return
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(path, "wb") as f:
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
            if path.stat().st_size == want:
                return
        except Exception as exc:
            if attempt == retries - 1:
                raise RuntimeError(f"分段 {start}-{end} 失败：{exc}")
        time.sleep(3)
    raise RuntimeError(f"分段 {start}-{end} 重试 {retries} 次仍不完整")


def main():
    ap = argparse.ArgumentParser(description="多线程分段下载")
    ap.add_argument("--url", required=True)
    ap.add_argument("--dst", required=True, help="目标路径，相对仓库根目录")
    ap.add_argument("--threads", type=int, default=6)
    args = ap.parse_args()

    dst = ROOT / args.dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    total = probe_size(args.url)
    if dst.exists() and dst.stat().st_size == total:
        print(f"已存在且完整：{dst}")
        return

    print(f"目标 {dst}")
    print(f"大小 {total / 1024 / 1024 / 1024:.2f} GB，{args.threads} 线程分段下载\n")

    step = total // args.threads
    ranges = []
    for i in range(args.threads):
        start = i * step
        end = total - 1 if i == args.threads - 1 else (i + 1) * step - 1
        ranges.append((start, end))
    parts = [dst.with_suffix(dst.suffix + f".part{i}") for i in range(len(ranges))]

    errors = []

    def worker(idx):
        try:
            fetch_range(args.url, ranges[idx][0], ranges[idx][1], parts[idx])
        except Exception as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=worker, args=(i,), daemon=True)
               for i in range(len(ranges))]
    t0 = time.time()
    for t in threads:
        t.start()

    while any(t.is_alive() for t in threads):
        got = sum(p.stat().st_size for p in parts if p.exists())
        speed = got / max(time.time() - t0, 1) / 1024 / 1024
        print(f"  {got / total * 100:5.1f}%  {got / 1024 / 1024:.0f}/"
              f"{total / 1024 / 1024:.0f} MB  {speed:.2f} MB/s",
              end="\r", flush=True)
        time.sleep(1)

    for t in threads:
        t.join()

    if errors:
        raise SystemExit("下载失败：\n  " + "\n  ".join(errors))

    print("\n合并分段…")
    with open(dst, "wb") as out:
        for p in parts:
            with open(p, "rb") as f:
                shutil.copyfileobj(f, out)
    for p in parts:
        p.unlink()

    cost = time.time() - t0
    print(f"完成 {dst}  {dst.stat().st_size / 1024 / 1024 / 1024:.2f} GB  "
          f"{cost / 60:.1f} 分钟")


if __name__ == "__main__":
    main()
