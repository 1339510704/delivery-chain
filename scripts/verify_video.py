# -*- coding: utf-8 -*-
"""演示视频验收：官方硬指标 + 内容自查。

不靠肉眼，全部程序化判定：
1. 时长 ≤ 180 秒（官方 3 分钟硬上限）
2. 分辨率 1920x1080
3. 有音轨（配音），且音轨不是全程静音
4. 文件 ≤ 500MB
5. 抽帧检查：每个场景字幕区确实有文字像素（不是黑屏或只有背景）
6. 抽帧检查：画面确实在变（相邻帧不同）

用法:
    python scripts/verify_video.py --video demo/demo_video.mp4 ^
        --ffmpeg <ffmpeg.exe> --ffprobe <ffprobe.exe>
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

# 每个场景取一帧，检查这个区域（截图场景是字幕区，文字场景是中部）
SCENE_SAMPLES: list[tuple[int, str, tuple[int, int, int, int]]] = [
    (4, "封面", (360, 380, 1200, 300)),
    (18, "痛点", (96, 344, 1700, 300)),
    (32, "总览字幕", (96, 830, 1700, 200)),
    (52, "SAP字幕", (96, 830, 1700, 200)),
    (82, "排程数字", (96, 84, 1700, 200)),
    (110, "RSI字幕", (96, 830, 1700, 200)),
    (134, "闭环四步", (96, 660, 1700, 200)),
    (156, "Agent调度交期", (96, 84, 1700, 200)),
    (166, "Agent调度OA", (96, 84, 1700, 200)),
    (174, "收尾", (360, 380, 1200, 300)),
]


def probe(ffprobe: str, video: Path) -> dict:
    r = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams",
         "-of", "json", str(video)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return json.loads(r.stdout or "{}")


def grab(ffmpeg: str, video: Path, t: int, out: Path) -> bool:
    r = subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-ss", str(t), "-i", str(video),
         "-frames:v", "1", str(out)],
        capture_output=True,
    )
    return r.returncode == 0 and out.is_file() and out.stat().st_size > 0


def region_ink(png: Path, box: tuple[int, int, int, int]) -> float:
    """统计区域里「亮像素」占比（深底白字 → 亮像素就是文字）。"""
    from PIL import Image
    x, y, w, h = box
    with Image.open(png) as im:
        g = im.convert("L")
        W, H = g.size
        x2 = min(W, x + w)
        y2 = min(H, y + h)
        crop = g.crop((x, y, x2, y2))
        px = crop.load()
        cw, ch = crop.size
        bright = 0
        total = 0
        step = 2
        for yy in range(0, ch, step):
            for xx in range(0, cw, step):
                total += 1
                if px[xx, yy] > 170:
                    bright += 1
        return bright / total if total else 0.0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--ffprobe", required=True)
    args = ap.parse_args(argv)

    v = Path(args.video)
    if not v.is_file():
        print(f"视频不存在: {v}")
        return 2

    info = probe(args.ffprobe, v)
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    vs = [s for s in streams if s.get("codec_type") == "video"]
    as_ = [s for s in streams if s.get("codec_type") == "audio"]

    dur = float(fmt.get("duration") or 0)
    size_mb = v.stat().st_size / 1024 / 1024
    v0 = vs[0] if vs else {}
    w, h = int(v0.get("width") or 0), int(v0.get("height") or 0)

    problems: list[str] = []
    print(f"文件: {v.name}  {size_mb:.1f}MB")
    print(f"时长: {dur:.1f}s   画面: {w}x{h}   {'有音轨' if as_ else '无音轨'}")
    print("-" * 64)

    if dur <= 0:
        problems.append("读不到时长")
    if dur > 180:
        problems.append(f"时长 {dur:.1f}s 超过官方 3 分钟上限")
    if (w, h) != (1920, 1080):
        problems.append(f"分辨率 {w}x{h}，不是 1920x1080")
    if not as_:
        problems.append("没有音轨（配音没混进去）")
    if size_mb > 500:
        problems.append(f"文件 {size_mb:.0f}MB 超过 500MB")

    # 音轨是否真有声音
    if as_:
        tmp_audio = Path(tempfile.gettempdir()) / "_va.wav"
        subprocess.run(
            [args.ffmpeg, "-y", "-v", "error", "-i", str(v),
             "-vn", "-ac", "1", "-ar", "16000", str(tmp_audio)],
            capture_output=True,
        )
        if tmp_audio.is_file():
            r = subprocess.run(
                [args.ffmpeg, "-v", "info", "-i", str(tmp_audio),
                 "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            mean = ""
            for line in (r.stderr or "").splitlines():
                if "mean_volume" in line:
                    mean = line.split("mean_volume:")[-1].strip()
            print(f"音轨电平: mean_volume = {mean or '未知'}")
            try:
                db = float(mean.split()[0])
                if db < -60:
                    problems.append(f"音轨几乎无声（mean {db}dB）")
            except Exception:
                pass
            tmp_audio.unlink(missing_ok=True)

    print("\n场景抽帧检查（字幕区亮像素占比）:")
    tmpdir = Path(tempfile.gettempdir()) / "_vframes"
    tmpdir.mkdir(exist_ok=True)
    hashes: dict[str, float] = {}
    for t, label, box in SCENE_SAMPLES:
        png = tmpdir / f"f{t:03d}.png"
        if not grab(args.ffmpeg, v, t, png):
            problems.append(f"{label}（t={t}s）抽帧失败")
            print(f"  {t:>4}s {label:<10} 抽帧失败")
            continue
        ink = region_ink(png, box)
        hashes[label] = ink
        ok = ink > 0.012
        if not ok:
            problems.append(f"{label}（t={t}s）字幕区几乎没内容，占比 {ink*100:.2f}%")
        print(f"  {t:>4}s {label:<10} 文字像素 {ink*100:5.2f}%  {'OK' if ok else '⚠ 偏空'}")

    # 画面确实在变：两个不同场景的字幕占比不应完全相同
    vals = list(hashes.values())
    if len(vals) >= 2 and max(vals) - min(vals) < 0.001:
        problems.append("各场景画面几乎一致，可能没渲染出差异")

    print("\n" + "=" * 64)
    if problems:
        print(f"发现 {len(problems)} 个问题:")
        for p in problems:
            print(f"  [!!] {p}")
        print("\nRESULT: FAIL")
        return 1
    print(f"全部通过：{dur:.1f}s / {w}x{h} / {size_mb:.1f}MB / 有音轨 / {len(SCENE_SAMPLES)} 个场景都有内容")
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
