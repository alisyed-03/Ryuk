"""Look up wheels on PyPI's JSON API (https://docs.pypi.org/api/json/)."""

from __future__ import annotations

import platform
import re
import sys
from dataclasses import dataclass
from typing import Any

from ryuk.core import net
from ryuk.versioning import is_newer, version_key

DEFAULT_INDEX = "https://pypi.org/pypi"
__all__ = [
    "DEFAULT_INDEX",
    "WheelFile",
    "find_wheel",
    "is_newer",
    "pinned_requirement",
    "version_key",
]
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass(frozen=True, slots=True)
class WheelFile:
    package: str
    version: str
    filename: str
    url: str
    sha256: str
    size: int
    requires_dist: tuple[str, ...] = ()


def platform_wheel_tags() -> tuple[str, ...]:
    """Substrings identifying a binary wheel for this OS/CPU, best first."""
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if sys.platform == "win32":
        # Windows 11 on ARM runs x64 programs under emulation, so an x64 binary
        # is an acceptable fallback when a project ships no native ARM64 build
        # (Deno, for one).
        return ("win_arm64", "win_amd64") if arm else ("win_amd64",)
    if sys.platform == "darwin":
        return ("macosx_11_0_arm64", "arm64") if arm else ("x86_64",)
    return ("manylinux_2_27_aarch64", "aarch64") if arm else ("manylinux_2_27_x86_64", "x86_64")


def _pick_wheel(urls: list[dict[str, Any]], tags: tuple[str, ...] | None) -> dict[str, Any] | None:
    wheels = [u for u in urls if u.get("packagetype") == "bdist_wheel" and not u.get("yanked")]
    if tags is None:
        return next((u for u in wheels if u["filename"].endswith("-none-any.whl")), None)
    for tag in tags:
        for u in wheels:
            if tag in u["filename"]:
                return u
    return None


def find_wheel(
    package: str,
    version: str | None = None,
    *,
    binary: bool = False,
    index_url: str = DEFAULT_INDEX,
) -> WheelFile:
    """Return the pure-Python wheel (or, with ``binary=True``, this platform's wheel)."""
    if not _NAME_RE.match(package) or (version and not _NAME_RE.match(version)):
        raise ValueError("invalid package or version")
    path = f"{package}/{version}/json" if version else f"{package}/json"
    data = net.get_json(f"{index_url.rstrip('/')}/{path}")
    info = data.get("info") or {}
    chosen = _pick_wheel(data.get("urls") or [], platform_wheel_tags() if binary else None)
    if chosen is None:
        raise net.NetworkError(f"No compatible download of {package} was found.")
    sha = (chosen.get("digests") or {}).get("sha256")
    if not sha:
        raise net.IntegrityError(detail=f"PyPI returned no SHA-256 for {chosen['filename']}")
    return WheelFile(
        package=package,
        version=str(info.get("version") or version or ""),
        filename=chosen["filename"],
        url=chosen["url"],
        sha256=sha,
        size=int(chosen.get("size") or 0),
        requires_dist=tuple(info.get("requires_dist") or ()),
    )


def pinned_requirement(
    requires_dist: tuple[str, ...], name: str, extra: str = "default"
) -> str | None:
    """Find ``name==X`` pinned for ``extra`` in a requires_dist list."""
    norm = name.replace("_", "-").lower()
    for req in requires_dist:
        match = re.match(r"^\s*([A-Za-z0-9._-]+)\s*==\s*([A-Za-z0-9._-]+)\s*(;.*)?$", req)
        if not match:
            continue
        pkg, ver, marker = match.groups()
        if pkg.replace("_", "-").lower() != norm:
            continue
        if (
            marker
            and "extra" in marker
            and f'"{extra}"' not in marker
            and f"'{extra}'" not in marker
        ):
            continue
        return ver
    return None
