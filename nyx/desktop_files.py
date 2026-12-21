"""Personal Windows Desktop file operations; no mouse, shell commands or global input."""
from pathlib import Path
import os
import re
import stat
import hashlib

MAX_ITEMS = 100
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)


def personal_desktop():
    from win32com.shell import shell, shellcon
    # Windows resolves redirected Desktop locations (including OneDrive).
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0)).resolve(strict=True)


def plain_name(name):
    if (not isinstance(name, str) or not name or len(name) > 240
            or name in (".", "..") or name != name.strip() or name.endswith(".")
            or any(c in name for c in '\\/:*?"<>|') or any(ord(c) < 32 for c in name)
            or RESERVED.match(name) or name.lower() == "desktop.ini" or name.startswith(".")):
        raise ValueError("Use an exact, ordinary file or folder name")
    return name


def safe_item(path):
    info = path.lstat()
    attributes = getattr(info, "st_file_attributes", 0)
    # Reparse points include junctions, symlinks and cloud placeholders.
    if stat.S_ISLNK(info.st_mode) or attributes & 0x400:
        raise PermissionError("Links, junctions and reparse points are not supported")
    if attributes & 0x6 or path.name.lower() == "desktop.ini" or path.name.startswith("."):
        raise PermissionError("Hidden or system item refused")
    return path


def exists(path):
    return os.path.lexists(path)


def listing(base):
    folders, files = [], []
    skipped = 0
    for p in sorted(base.iterdir(), key=lambda p: p.name.casefold()):
        try:
            safe_item(p)
            plain_name(p.name)
        except (OSError, ValueError):
            skipped += 1
            continue
        (folders if p.is_dir() else files).append(p.name)
    return {"scope": "desktop", "folders": folders[:500], "files": files[:500],
            "omitted": skipped + max(0, len(folders)-500) + max(0, len(files)-500)}


def copy_verified(src, target, cancelled):
    # Exclusive create avoids replacing an existing file even if it appeared after the check.
    created = False
    try:
        source_hash = hashlib.sha256()
        with src.open("rb") as inp, target.open("xb") as out:
            created = True
            while True:
                if cancelled():
                    raise InterruptedError("Copy stopped")
                chunk = inp.read(1024 * 1024)
                if not chunk:
                    break
                source_hash.update(chunk)
                out.write(chunk)
        with target.open("rb") as inp:
            if hashlib.file_digest(inp, "sha256").digest() != source_hash.digest():
                raise OSError("Copy verification failed")
        safe_item(target)
    except BaseException:
        if created:
            target.unlink(missing_ok=True)
        raise


def run(base, args, cancelled=lambda: False):
    base = Path(base).resolve(strict=True)
    if not base.is_dir():
        raise ValueError("Desktop directory unavailable")
    if cancelled():
        raise PermissionError("Stopped")
    op = args.get("op")
    if op == "list":
        return {"ok": True, "status": "listed", **listing(base)}
    if op not in ("mkdir", "move", "copy", "rename"):
        raise ValueError("Unsupported Desktop operation")
    names = [args.get("name")] if op == "rename" else args.get("names")
    if not isinstance(names, list) or not 1 <= len(names) <= MAX_ITEMS:
        raise ValueError("Provide 1–100 exact item names")
    names = [plain_name(n) for n in names]
    if len({n.casefold() for n in names}) != len(names):
        raise ValueError("Duplicate names")
    dest = None
    if op in ("move", "copy"):
        dest = safe_item(base / plain_name(args.get("to")))
        if not dest.is_dir():
            raise ValueError("Destination must be an existing Desktop folder")
    if op == "rename":
        new_name = plain_name(args.get("new_name"))
    done, problems = [], []
    for name in names:
        if cancelled():
            problems.append("Stopped; remaining items were not processed")
            break
        src = base / name
        try:
            if op == "mkdir":
                if exists(src):
                    if not safe_item(src).is_dir():
                        raise FileExistsError("A file already has this name")
                    done.append(f"Desktop folder already exists: {name}")
                    continue
                src.mkdir()
                if not safe_item(src).is_dir():
                    raise OSError("Folder creation unverified")
                done.append(f"Verified Desktop folder created: {name}")
                continue
            # Only direct children of the known Desktop; never follow links.
            if op in ("move", "copy"):
                safe_item(dest)
                if src == dest or src.name.casefold() == dest.name.casefold():
                    raise ValueError("Cannot move a folder into itself")
                target = dest / name
            else:
                target = base / new_name
            if not exists(src):
                raise FileNotFoundError("Source not found; list again before retrying")
            safe_item(src)
            if exists(target):
                raise FileExistsError("Destination exists; nothing overwritten")
            if op == "copy":
                if not src.is_file():
                    raise ValueError("Folder copy is not supported; copy named regular files only")
                copy_verified(src, target, cancelled)
                done.append(f"Verified Desktop copy: {name} -> {target.relative_to(base)}")
                continue
            # On Windows rename refuses to overwrite and remains on the same volume.
            # No copy/delete fallback: a cross-volume or locked file is reported as refused.
            src.rename(target)
            if exists(src) or not exists(target):
                raise OSError("Move or rename could not be verified")
            safe_item(target)
            done.append(f"Verified Desktop {op}: {name} -> {target.relative_to(base)}")
        except (OSError, ValueError) as exc:
            problems.append(f"{name}: {exc}")
    return {"ok": bool(done) and not problems, "status": "partly" if problems else "done",
            "verified": bool(done) and not problems, "did": done, "problems": problems,
            "now": listing(base)}
