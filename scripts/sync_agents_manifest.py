#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从专家团包生成 agents/manifest.json，保证对外只有一套角色定义。

agents/delivery-chain/ 是唯一权威来源（官方 agent_group 规范包）；
agents/manifest.json 只是给 Web 界面 / API 读的扁平快照，由本脚本生成，不要手改。

用法:
    python scripts/sync_agents_manifest.py            # 生成
    python scripts/sync_agents_manifest.py --check    # 只比对，不一致则退出码 1
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUP_DIR = ROOT / "agents" / "delivery-chain"
OUT = ROOT / "agents" / "manifest.json"


def build() -> list[dict[str, str]]:
    root_manifest = json.loads((GROUP_DIR / "manifest.json").read_text(encoding="utf-8"))
    roles = root_manifest["agents"]
    rows: list[dict[str, str]] = []
    for rid in roles:
        m = json.loads((GROUP_DIR / "agents" / rid / "manifest.json").read_text(encoding="utf-8"))
        dn = m.get("display_name") or {}
        rows.append(
            {
                "id": rid,
                "name": dn.get("zh") or m.get("name") or rid,
                "role": m.get("description", "").strip(),
                "is_leader": "yes" if rid == "leader" else "no",
            }
        )
    # leader 排在最前
    rows.sort(key=lambda r: (r["is_leader"] != "yes",))
    return rows


def main(argv: list[str]) -> int:
    if not GROUP_DIR.is_dir():
        print(f"专家团包不存在: {GROUP_DIR}")
        return 2
    rows = build()
    text = json.dumps(rows, ensure_ascii=False, indent=1) + "\n"

    if "--check" in argv:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if json.loads(current or "[]") == rows:
            print(f"RESULT: PASS  角色定义一致，共 {len(rows)} 个")
            return 0
        print("RESULT: FAIL  agents/manifest.json 与专家团包不一致，请运行同步脚本")
        return 1

    OUT.write_text(text, encoding="utf-8")
    print(f"已生成 {OUT.relative_to(ROOT)}，共 {len(rows)} 个角色：")
    for r in rows:
        print(f"  - {r['name']} ({r['id']}){'  [Leader]' if r['is_leader'] == 'yes' else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
