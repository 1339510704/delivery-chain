# -*- coding: utf-8 -*-
"""用 Windows 自带语音合成生成中文配音，按场景切片。

输出 demo/delivery-demo/assets/voice/ 下的 wav + mp3，并打印每段实际时长，
方便按时间轴摆放（时长超了就改词）。

用法:
    python scripts/make_voice.py --out demo/delivery-demo/assets/voice
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

# (场景号, 起始秒, 台词, 该场景的结束秒) —— 台词必须在该窗口内说完
NARRATION: list[tuple[int, float, str, float]] = [
    (1, 0.4,
     "客户问，这张单哪天能交。交付链把这件事，变成十分钟。", 10.0),
    (2, 10.2,
     "今天，业务员要查五个系统，打八通电话，再凭经验估个日子写进合同。"
     "半天过去，还是没准话。", 26.0),
    (3, 26.6,
     "交付链是一个工作台。从询单承诺，到客户到货，一条线看全。", 42.0),
    (4, 42.6,
     "这些不是编的。单号、物料、数量、日期，全部来自 SAP 三百测试机的真表。"
     "生产订单十条，计划订单十条，净需求六条。", 70.0),
    (5, 70.6,
     "点真排程，跑的是工序级有限产能加模拟退火。分钟精度、机台互斥、换型时间都算进去。"
     "日期是算出来的，不是模型编的。", 100.0),
    (6, 100.6,
     "偏差沉淀成规则候选，但规则不能自己改，必须人工审批。"
     "生效后同一张单的把握度从七成五降到六成七。", 124.0),
    (7, 124.8,
     "算出来的日期怎么落地？生成变更单，带 BAPI 参数和前置校验。"
     "审批后本地真改排期、真写审计，还能回滚。SAP 侧只读，写回单交有权限账号执行。", 150.0),
    # 场景 8 拆成两段：先 Agent 调度交期（查生产订单 → 跑排程），再 OA 流程（转 ID → 查流程 → 草稿）
    (8, 150.4,
     "十二个工具，SAP 五个，OA 四个。问哪天能交，它自己调两步。", 161.0),
    (9, 161.4,
     "再问 OA 流程，它调三步，拿到真实节点和发起人。", 170.0),
    (10, 170.4,
     "让每一个交期承诺，都有据可查、有责可追。", 178.0),
]

PS_TEMPLATE = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('{voice}')
$s.Rate = {rate}
$s.Volume = 100
$s.SetOutputToWaveFile('{wav}')
$s.Speak([Console]::In.ReadToEnd())
$s.SetOutputToDefaultAudioDevice()
$s.Dispose()
"""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo/delivery-demo/assets/voice")
    ap.add_argument("--voice", default="Microsoft Huihui")
    ap.add_argument("--rate", type=int, default=-1)
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--ffprobe", required=True)
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    script = out / "_tts.ps1"
    script.write_text(
        PS_TEMPLATE.format(voice=args.voice, rate=args.rate, wav="{WAV}"),
        encoding="utf-8-sig",
    )

    manifest = []
    overruns = []
    print(f"音色: {args.voice}  语速: {args.rate}\n")
    print(f"{'场景':<6}{'起点':>8}{'时长':>9}{'终点':>9}{'窗口止':>9}{'字数':>7}  备注")
    print("-" * 62)

    for idx, start, text, window_end in NARRATION:
        wav = out / f"v{idx:02d}.wav"
        mp3 = out / f"v{idx:02d}.mp3"
        ps1 = out / f"_tts_{idx:02d}.ps1"
        ps1.write_text(
            PS_TEMPLATE.format(voice=args.voice, rate=args.rate, wav=str(wav).replace("'", "''")),
            encoding="utf-8-sig",
        )
        r = subprocess.run(
            ["pwsh", "-NoProfile", "-Command", str(ps1)],
            input=text.encode("utf-8"),
            capture_output=True,
        )
        if r.returncode != 0 or not wav.is_file():
            print(f"  !! 场景 {idx} 生成失败: {r.stderr.decode('utf-8', 'replace')[:160]}")
            return 1

        probe = subprocess.run(
            [args.ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(wav)],
            capture_output=True, text=True,
        )
        dur = float(probe.stdout.strip() or 0)

        subprocess.run(
            [args.ffmpeg, "-y", "-v", "error", "-i", str(wav),
             "-codec:a", "libmp3lame", "-b:a", "128k", str(mp3)],
            capture_output=True,
        )
        wav.unlink(missing_ok=True)
        ps1.unlink(missing_ok=True)

        end = start + dur
        note = ""
        if end > window_end:
            overruns.append((idx, round(end - window_end, 2)))
            note = f"超窗 {end - window_end:.1f}s"
        manifest.append({"scene": idx, "start": start, "duration": round(dur, 2),
                         "end": round(end, 2), "window_end": window_end,
                         "chars": len(text), "src": f"voice/v{idx:02d}.mp3"})
        print(f"{idx:<6}{start:>8.1f}{dur:>9.2f}{end:>9.2f}{window_end:>9.1f}{len(text):>7}  {note}")

    script.unlink(missing_ok=True)
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    speech = sum(m["duration"] for m in manifest)
    print("-" * 62)
    print(f"配音总长 {speech:.1f}s / 视频 180s，占 {speech/180*100:.0f}%")
    print(f"输出: {out}")
    if overruns:
        print(f"\n有 {len(overruns)} 段超出场景窗口（会盖到下一场景）：")
        for idx, over in overruns:
            print(f"  场景 {idx}: 超 {over}s —— 缩短台词或提高语速")
        print("\nRESULT: FAIL")
        return 1
    print("\nRESULT: PASS  每段都在自己场景窗口内")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
