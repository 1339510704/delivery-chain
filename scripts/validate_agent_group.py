#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""专家团（agent_group）包自检脚本。

依据 openJiuwen 官方 agent-group-creator/references/package-spec.md 逐项校验，
不依赖第三方库，可在未装 jiuwenswarm 完整运行时的机器上跑。

用法:
    python scripts/validate_agent_group.py <专家团根目录>

退出码 0 = 全部通过；1 = 有错误。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROLE_ID_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
REQUIRED_ROOT = ("name", "package_type", "description", "instruction", "agents")
REQUIRED_ROLE = ("package_type", "name", "description", "persona")


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.errors: list[str] = []
        self.warns: list[str] = []
        self.checks = 0

    def fail(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warns.append(msg)

    def ok(self) -> None:
        self.checks += 1

    def load_json(self, path: Path, label: str) -> dict | None:
        if not path.is_file():
            self.fail(f"{label}: 文件不存在 {path}")
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.fail(f"{label}: JSON 解析失败 {exc}")
            return None
        if not isinstance(data, dict):
            self.fail(f"{label}: 顶层必须是对象，实际是 {type(data).__name__}")
            return None
        self.ok()
        return data

    # ---- 根 manifest ----
    def check_root(self) -> list[str]:
        manifest = self.load_json(self.root / "manifest.json", "根 manifest.json")
        if manifest is None:
            return []

        for key in REQUIRED_ROOT:
            if key not in manifest:
                self.fail(f"根 manifest 缺少必填字段: {key}")
        self.ok()

        if manifest.get("package_type") != "agent_group":
            self.fail(f"根 manifest package_type 应为 agent_group，实际 {manifest.get('package_type')!r}")
        self.ok()

        if manifest.get("name") != self.root.name:
            self.fail(
                f"根 manifest name 必须等于目录名：name={manifest.get('name')!r} dir={self.root.name!r}"
                "（不一致会被加载器静默跳过）"
            )
        self.ok()

        agents = manifest.get("agents")
        if not isinstance(agents, list) or not agents:
            self.fail("根 manifest agents 必须是非空数组")
            return []
        if len(set(agents)) != len(agents):
            self.fail("根 manifest agents 有重复项")
        if "leader" not in agents:
            self.fail("根 manifest agents 必须包含 leader")
        self.ok()

        for a in agents:
            if not isinstance(a, str):
                self.fail(f"agents 里出现非字符串项: {a!r}")
            elif not ROLE_ID_RE.match(a):
                self.fail(f"角色 ID 不合规: {a!r}（须小写字母开头，仅含小写字母/数字/下划线/连字符）")
        self.ok()

        # 双语展示字段
        for field in ("display_name", "display_description"):
            val = manifest.get(field)
            if not isinstance(val, dict) or not val.get("zh"):
                self.warn(f"根 manifest 建议补 {field}.zh（官方示例均有）")

        # 共享技能
        skills = manifest.get("skills", [])
        if skills and not isinstance(skills, list):
            self.fail("根 manifest skills 必须是目录名字符串数组")
        else:
            for s in skills:
                if not isinstance(s, str):
                    self.fail(f"根 manifest skills 应为字符串数组，出现 {type(s).__name__}")
                elif not (self.root / "skills" / s / "SKILL.md").is_file():
                    self.fail(f"根 manifest 声明的共享技能不存在: skills/{s}/SKILL.md")
            self.ok()

        return agents

    # ---- 每个角色 ----
    def check_roles(self, agents: list[str]) -> None:
        for rid in agents:
            role_dir = self.root / "agents" / rid
            label = f"agents/{rid}"
            if not role_dir.is_dir():
                self.fail(f"{label}: 目录不存在")
                continue

            manifest = self.load_json(role_dir / "manifest.json", f"{label}/manifest.json")
            if manifest is None:
                continue

            for key in REQUIRED_ROLE:
                if key not in manifest:
                    self.fail(f"{label}/manifest.json 缺少必填字段: {key}")
            self.ok()

            if manifest.get("package_type") != "agent_template":
                self.fail(f"{label}: package_type 应为 agent_template，实际 {manifest.get('package_type')!r}")
            self.ok()

            if manifest.get("name") != rid:
                self.fail(f"{label}: manifest name={manifest.get('name')!r} 必须等于目录名 {rid!r}")
            self.ok()

            desc = manifest.get("description")
            if not isinstance(desc, str) or not desc.strip():
                self.fail(f"{label}: description 不能为空")
            self.ok()

            # persona
            persona = manifest.get("persona")
            if not isinstance(persona, dict) or "dir" not in persona:
                self.fail(f"{label}: persona 必须是含 dir 的对象，如 {{\"dir\": \"./persona\"}}")
            else:
                pdir_raw = persona.get("dir")
                if not isinstance(pdir_raw, str):
                    self.fail(f"{label}: persona.dir 必须是字符串")
                else:
                    pdir = (role_dir / pdir_raw).resolve()
                    try:
                        pdir.relative_to(role_dir.resolve())
                    except ValueError:
                        self.fail(f"{label}: persona.dir 越界（不在角色目录内）: {pdir_raw}")
                    if not pdir.is_dir():
                        self.fail(f"{label}: persona.dir 指向的目录不存在: {pdir_raw}")
                    else:
                        mds = sorted(pdir.glob("*.md"))
                        if not mds:
                            self.fail(f"{label}: persona 目录下没有 .md 文件")
                        else:
                            # 官方推荐 persona/<角色ID>.md
                            preferred = pdir / f"{rid}.md"
                            if not preferred.is_file():
                                self.warn(f"{label}: 建议把主 persona 命名为 {rid}.md（官方推荐）")
                            self.ok()

            # 成员专用技能
            mskills = manifest.get("skills", [])
            if mskills:
                if not isinstance(mskills, list):
                    self.fail(f"{label}: skills 必须是数组")
                else:
                    for item in mskills:
                        if not isinstance(item, dict) or "dir" not in item:
                            self.fail(
                                f"{label}: 成员 skills 必须是对象数组 {{\"dir\": \"skills/x\", \"mode\": \"all\"}}，"
                                f"实际 {item!r}（与根 manifest 的字符串数组不同）"
                            )
                            continue
                        sdir = (role_dir / str(item["dir"])).resolve()
                        try:
                            sdir.relative_to(role_dir.resolve())
                        except ValueError:
                            self.fail(f"{label}: 技能 dir 越界: {item['dir']}")
                        if not (sdir / "SKILL.md").is_file():
                            self.fail(f"{label}: 技能目录缺 SKILL.md: {item['dir']}")
                self.ok()

            # 普通成员不应有 AGENT.md
            agent_md = role_dir / "AGENT.md"
            if rid == "leader":
                if not agent_md.is_file():
                    self.fail(f"{label}: Leader 必须有 AGENT.md")
                else:
                    text = agent_md.read_text(encoding="utf-8", errors="replace")
                    if len(text.strip()) < 50:
                        self.fail(f"{label}: Leader 的 AGENT.md 内容过短")
                    self.ok()
            elif agent_md.is_file():
                self.warn(f"{label}: 普通成员不应有 AGENT.md（Leader 专属）")

            # 占位残留
            for f in [role_dir / "manifest.json", role_dir / "AGENT.md", *sorted(role_dir.glob("persona/*.md"))]:
                if f.is_file():
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    for marker in ("[TODO]", "TODO:", "<role-id", "<...>", "示例占位"):
                        if marker in txt:
                            self.fail(f"{f.relative_to(self.root)}: 残留占位内容 {marker!r}")
                            break
            self.ok()

    # ---- 根 skills ----
    def check_root_skills(self) -> None:
        sdir = self.root / "skills"
        if not sdir.is_dir():
            return
        for d in sorted(sdir.iterdir()):
            if not d.is_dir():
                continue
            skill_md = d / "SKILL.md"
            if not skill_md.is_file():
                self.warn(f"skills/{d.name}: 缺 SKILL.md，不会被当作技能加载")
                continue
            txt = skill_md.read_text(encoding="utf-8", errors="replace")
            if not txt.startswith("---"):
                self.fail(f"skills/{d.name}/SKILL.md: 缺 YAML frontmatter")
                continue
            fm = txt.split("---", 2)[1]
            if not re.search(r"^name:\s*\S", fm, re.M):
                self.fail(f"skills/{d.name}/SKILL.md: frontmatter 缺 name")
            else:
                m = re.search(r"^name:\s*(\S+)", fm, re.M)
                if m and m.group(1).strip() != d.name:
                    self.fail(f"skills/{d.name}/SKILL.md: name={m.group(1).strip()!r} 必须等于目录名 {d.name!r}")
            if not re.search(r"^description:\s*\S", fm, re.M):
                self.fail(f"skills/{d.name}/SKILL.md: frontmatter 缺 description")
            if "tools:" in fm:
                self.warn(f"skills/{d.name}/SKILL.md: 官方规范说普通 Skill 不声明 tools 权限字段")
            self.ok()

    def run(self) -> int:
        print(f"校验专家团包: {self.root}")
        print("-" * 60)
        agents = self.check_root()
        if agents:
            self.check_roles(agents)
        self.check_root_skills()

        print(f"通过检查项: {self.checks}")
        if self.warns:
            print(f"\n警告 {len(self.warns)} 条:")
            for w in self.warns:
                print(f"  [WARN] {w}")
        if self.errors:
            print(f"\n错误 {len(self.errors)} 条:")
            for e in self.errors:
                print(f"  [ERR ] {e}")
            print("\nRESULT: FAIL")
            return 1
        print("\nRESULT: PASS")
        return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("用法: python scripts/validate_agent_group.py <专家团根目录>")
        return 2
    root = Path(argv[1]).resolve()
    if not root.is_dir():
        print(f"目录不存在: {root}")
        return 2
    return Checker(root).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
