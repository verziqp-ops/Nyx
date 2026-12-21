"""Session-scoped dictation. Persist only explicitly submitted entries, never audio."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid


def home():
    if os.getenv("NYX_DOCUMENTS"):
        return Path(os.environ["NYX_DOCUMENTS"]).resolve(strict=True)
    from win32com.shell import shell, shellcon
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0)) / "Nyx"


def clean(value, limit=10000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
        raise ValueError("Missing or invalid text")
    return value.strip()


def digest(items):
    return hashlib.sha256(json.dumps(items, ensure_ascii=False).encode()).hexdigest()[:24]


def atomic(path, text):
    if path.is_symlink():
        raise PermissionError("Link refused")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        tmp = Path(f.name)
        f.write(text)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class Book:
    def __init__(self, folder=None):
        self.folder = folder or home()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.active = None
        self.last = None
        self.db = self.folder / ".nyx.sqlite3"
        if self.db.is_symlink():
            raise PermissionError("Unsafe database")
        self._transaction("init", {})

    def run(self, op, a):
        if op == "stop":
            self.active = None
            return {"recording": False}
        if op == "read":
            path = self.folder / clean(a.get("file"), 140)
            if path.resolve().parent != self.folder.resolve() or path.is_symlink() or path.suffix.lower() not in (".txt", ".md"):
                raise PermissionError("Choose a TXT/MD from the Nyx folder")
            if path.stat().st_size > 64000:
                raise ValueError("Document too large")
            return {"text": path.read_text(encoding="utf-8-sig")}
        return self._transaction(op, a)

    def _transaction(self, op, a):
        db = sqlite3.connect(self.db, timeout=2)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS books (name TEXT PRIMARY KEY, entries TEXT NOT NULL)")
                if op == "init":
                    return
                if op == "projects":
                    return {"projects": [r[0] for r in db.execute("SELECT name FROM books ORDER BY name")]}
                name = clean(a.get("project") or self.active or self.last or "Ideas", 80)
                if not re.fullmatch(r"[\w .()'-]+", name):
                    raise ValueError("Invalid project name")
                row = db.execute("SELECT entries FROM books WHERE name=?", (name,)).fetchone()
                items = json.loads(row[0]) if row else []
                filename = f"Nyx-{name[:40]}-{digest(name)[:8]}"
                path = self.folder / (filename + ".txt")
                if op in ("add", "replace", "remove"):
                    if self.active != name:
                        raise PermissionError("Start dictation for this project first")
                    if op != "add":
                        if a.get("revision") != digest(items):
                            raise ValueError("Stale notes; list again")
                        index = int(a["index"]) - 1
                        if not 0 <= index < len(items):
                            raise ValueError("Unknown entry")
                        items.pop(index)
                    if op != "remove":
                        text = clean(a.get("text"))
                        key = lambda s: " ".join(s.casefold().split())
                        if all(key(s) != key(text) for s in items):
                            items.insert(len(items) if op == "add" else index, text)
                elif op == "export":
                    if a.get("revision") != digest(items):
                        raise ValueError("Review the latest notes before exporting")
                    suffix = ".txt" if a.get("format") == "txt" else ".md"
                    path = self.folder / (filename + "-" + uuid.uuid4().hex[:10] + suffix)
                    text = clean(a.get("text"), 60000)
                    atomic(path, text)
                    return {"file": path.name}
                elif op not in ("start", "list"):
                    raise ValueError("Unknown notes operation")
                if op != "list":
                    db.execute("INSERT OR REPLACE INTO books VALUES(?, ?)", (name, json.dumps(items)))
                    atomic(path, "".join(f"{i}. {t}\n" for i, t in enumerate(items, 1)))
            if op == "start":
                self.active = name
            self.last = name
            return {"recording": self.active == name, "project": name, "revision": digest(items),
                    "count": len(items), **({"entries": items} if op == "list" else {})}
        finally:
            db.close()
