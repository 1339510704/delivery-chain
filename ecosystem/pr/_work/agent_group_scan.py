# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""Pure AgentGroup directory scan (no workspace / utils imports)."""

from __future__ import annotations

import json
import logging
from pathlib import Path, PureWindowsPath
from typing import Any, Callable

logger = logging.getLogger(__name__)

# (package_name, package_dir, reason)
SkipHook = Callable[[str, Path, str], None]


def _reject_name(name: Any) -> str:
    raw = str(name or "").strip()
    if not raw or raw in {".", ".."}:
        raise ValueError(f"invalid agent_group name: {name!r}")
    if "/" in raw or "\\" in raw:
        raise ValueError(f"invalid agent_group name (path separator): {raw}")
    if Path(raw).is_absolute() or PureWindowsPath(raw).is_absolute():
        raise ValueError(f"invalid agent_group name (absolute): {raw}")
    return raw


def _read_manifest(pkg_dir: Path) -> dict[str, Any] | None:
    path = pkg_dir / "manifest.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def scan_agent_group_dirs(
    roots: list[tuple[str, Path | None]],
    *,
    on_skip: SkipHook | None = None,
) -> list[tuple[str, Path]]:
    """Return unique ``(name, path)`` packages across roots.

    Multi-source name conflicts are skipped. Invalid / non-agent_group
    manifests are skipped.

    Every skip is reported through ``on_skip`` (when given) and through this
    module's logger, so a package that is silently rejected can be diagnosed
    without reading the source. Skips caused by user error -- a manifest that
    declares ``agent_group`` but does not match its directory name, or a name
    claimed by more than one source -- are logged at WARNING; the routine skips
    (plain directories, foreign manifests) stay at DEBUG.
    """

    def _skip(path: Path, reason: str, level: int = logging.DEBUG) -> None:
        if on_skip is not None:
            try:
                on_skip(path.name, path, reason)
            except Exception:  # a broken hook must not break the scan
                logger.debug("on_skip hook raised for %s", path, exc_info=True)
        logger.log(level, "agent_group skipped: %s (%s)", path, reason)

    by_name: dict[str, list[tuple[str, Path]]] = {}
    for source, root in roots:
        if root is None or not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            logger.debug("agent_group root unreadable: %s (%s)", root, exc)
            continue
        root_resolved = root.resolve()
        for child in children:
            if not child.is_dir() or child.name.startswith("."):
                continue
            try:
                safe_name = _reject_name(child.name)
            except ValueError as exc:
                _skip(child, str(exc))
                continue
            try:
                candidate = (root / safe_name).resolve()
            except OSError as exc:
                _skip(child, f"unresolvable path: {exc}")
                continue
            if not candidate.is_relative_to(root_resolved) or not candidate.is_dir():
                _skip(child, "escapes the scan root or is no longer a directory")
                continue
            manifest = _read_manifest(candidate)
            if manifest is None:
                # Most directories under a root are not agent_group packages
                # (skills, agents, plain folders), so this stays quiet.
                _skip(child, "no readable manifest.json")
                continue
            if manifest.get("package_type") != "agent_group":
                _skip(
                    candidate,
                    f"package_type is {manifest.get('package_type')!r}, expected 'agent_group'",
                )
                continue
            declared_name = manifest.get("name")
            if declared_name != safe_name:
                _skip(
                    candidate,
                    f"manifest name {declared_name!r} does not match directory "
                    f"name {safe_name!r}; the loader keys packages by directory "
                    f"name, so rename the directory or fix manifest.name",
                    logging.WARNING,
                )
                continue
            by_name.setdefault(safe_name, []).append((source, candidate))

    results: list[tuple[str, Path]] = []
    for name, matches in sorted(by_name.items()):
        if len(matches) != 1:
            sources = ", ".join(sorted({src for src, _ in matches}))
            _skip(
                matches[0][1],
                f"name {name!r} is claimed by {len(matches)} packages "
                f"(sources: {sources}); only one source may provide a given name",
                logging.WARNING,
            )
            continue
        results.append((name, matches[0][1]))
    return results


__all__ = ["scan_agent_group_dirs"]
