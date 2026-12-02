"""Safe extraction of downloaded archives (zip / wheel / tar.xz).

Every member path is resolved and checked to stay inside the destination
("zip slip"), links are skipped, and only regular files are written.
"""

from __future__ import annotations

import shutil
import stat
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

MemberFilter = Callable[[str], str | None]
"""Map an archive member name to a relative output path, or None to skip it."""


class UnsafeArchiveError(Exception):
    pass


def _safe_target(dest: Path, relative: str) -> Path:
    rel = PurePosixPath(relative.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise UnsafeArchiveError(f"Unsafe path in archive: {relative!r}")
    target = (dest / Path(*rel.parts)).resolve()
    if not target.is_relative_to(dest.resolve()):
        raise UnsafeArchiveError(f"Path escapes destination: {relative!r}")
    return target


def extract_zip(archive: Path, dest: Path, member_filter: MemberFilter | None = None) -> list[Path]:
    written: list[Path] = []
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                continue
            relative = member_filter(info.filename) if member_filter else info.filename
            if relative is None:
                continue
            target = _safe_target(dest, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            if mode & 0o111:
                target.chmod(target.stat().st_mode | 0o755)
            written.append(target)
    return written


def extract_tar(archive: Path, dest: Path, member_filter: MemberFilter | None = None) -> list[Path]:
    written: list[Path] = []
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue  # skips dirs, symlinks, hardlinks, devices
            relative = member_filter(member.name) if member_filter else member.name
            if relative is None:
                continue
            target = _safe_target(dest, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            if member.mode & 0o111:
                target.chmod(target.stat().st_mode | 0o755)
            written.append(target)
    return written


def extract(archive: Path, dest: Path, member_filter: MemberFilter | None = None) -> list[Path]:
    name = archive.name.lower()
    if zipfile.is_zipfile(archive):
        return extract_zip(archive, dest, member_filter)
    if name.endswith((".tar.xz", ".tar.gz", ".tgz", ".tar")) or tarfile.is_tarfile(archive):
        return extract_tar(archive, dest, member_filter)
    raise UnsafeArchiveError(f"Unsupported archive: {archive.name}")
