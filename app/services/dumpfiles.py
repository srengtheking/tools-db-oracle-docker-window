"""Find and handle dump, log and SQL files in Windows folders. Large files are always streamed."""

import hashlib
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List

from app.security.validate import file_name
from app.utils import format_timestamp

EXTENSIONS = (".dmp", ".dmp.gz", ".gz", ".zip", ".log", ".sql")
CHUNK = 4 * 1024 * 1024


def scan(folders: Dict[str, str]) -> List[Dict[str, Any]]:
    """folders: {Windows folder: connection profile name}"""
    out, seen = [], set()
    for folder, profile in folders.items():
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            low = e.name.lower()
            key = os.path.normcase(os.path.abspath(e.path))
            if not low.endswith(EXTENSIONS) or key in seen or not e.is_file():
                continue
            seen.add(key)
            st = e.stat()
            part = re.search(r"_(\d{2})\.dmp$", low)
            out.append({"name": e.name, "path": e.path, "folder": folder, "size": st.st_size, "mtime": st.st_mtime,
                        "modified": format_timestamp(st.st_mtime), "created": format_timestamp(getattr(st, "st_birthtime", st.st_ctime)),
                        "kind": "LOG" if low.endswith(".log") else "SQL" if low.endswith(".sql") else "Dump part" if part else "Dump",
                        "profile": profile})
    return sorted(out, key=lambda r: r["mtime"], reverse=True)


def checksum(path: str, progress: Callable[[float], None] = lambda p: None, stop=None) -> str:
    h, total, done = hashlib.sha256(), os.path.getsize(path), 0
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            if stop is not None and stop.is_set():
                raise InterruptedError("Stopped.")
            h.update(chunk)
            done += len(chunk)
            progress(100.0 * done / total)
    return h.hexdigest()


def copy(src: str, folder: str, progress: Callable[[float], None] = lambda p: None, stop=None, move: bool = False) -> Path:
    """Copy to a folder; an existing file is never overwritten. The source of a move goes only after a full copy."""
    source, target = Path(src), Path(folder) / Path(src).name
    if target.exists():
        raise FileExistsError(f"{target} already exists.")
    size = source.stat().st_size
    if shutil.disk_usage(folder).free < size:
        raise OSError(f"Not enough free space in {folder}.")
    part, done = target.with_name(target.name + ".partial"), 0
    try:
        with open(source, "rb") as a, open(part, "xb") as b:
            while chunk := a.read(CHUNK):
                if stop is not None and stop.is_set():
                    raise InterruptedError("Stopped.")
                b.write(chunk)
                done += len(chunk)
                progress(100.0 * done / size)
        if part.stat().st_size != size:
            raise OSError("The copy is incomplete.")
        shutil.copystat(source, part)
        part.rename(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    if move:
        source.unlink()
    return target


def rename(path: str, new_name: str) -> Path:
    p = Path(path)
    target = p.with_name(file_name(new_name))
    if target.exists() and target != p:
        raise FileExistsError(f"{target.name} already exists.")
    return p.rename(target)


def tail(path: str, limit: int = 400_000) -> str:
    """The end of a text file, without reading all of a large one."""
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - limit))
        text = f.read().decode("utf-8", "replace")
    return ("… (only the end of the file is shown)\n" if size > limit else "") + text
