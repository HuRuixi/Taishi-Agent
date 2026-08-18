import json
import re
import shutil
import threading
from pathlib import Path

from .config import WORLDS_DIR
from .models import new_world

INVALID_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')


def safe_name(name):
    name = INVALID_CHARS.sub("", str(name or "")).strip().strip(".")
    if not name or name in (".", ".."):
        raise ValueError("名称非法或为空")
    return name


def safe_file(name):
    return INVALID_CHARS.sub("_", str(name or "")).strip().strip(".") or "未命名"


class WorldStore:
    def __init__(self, base=WORLDS_DIR):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self._locks = {}
        self._locks_guard = threading.Lock()

    def lock(self, name):
        with self._locks_guard:
            return self._locks.setdefault(name, threading.RLock())

    def world_dir(self, name):
        safe = safe_name(name)
        path = (self.base / safe).resolve()
        if self.base.resolve() not in path.parents and path != self.base.resolve():
            raise ValueError("路径越界")
        return path

    def exists(self, name):
        try:
            return (self.world_dir(name) / "worldview.json").exists()
        except ValueError:
            return False

    def list_worlds(self):
        out = []
        for child in sorted(self.base.iterdir()):
            if not child.is_dir():
                continue
            manifest = child / "worldview.json"
            if not manifest.exists():
                continue
            try:
                world = json.loads(manifest.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            out.append(
                {
                    "name": world.get("name", child.name),
                    "premise": (world.get("premise") or "")[:120],
                    "direction_default": world.get("direction_default", "forward"),
                    "created_at": world.get("created_at", ""),
                    "counts": {
                        "events": len(world.get("events", [])),
                        "nations": len(world.get("nations", [])),
                        "persons": len(world.get("persons", [])),
                        "families": len(world.get("families", [])),
                        "settings": len(world.get("settings", [])),
                    },
                    "usage": world.get("usage", {}),
                }
            )
        return out

    def create(self, name, premise, direction="forward"):
        name = safe_name(name)
        path = self.world_dir(name)
        if (path / "worldview.json").exists():
            raise ValueError(f"世界观「{name}」已存在")
        (path / "蜃楼策").mkdir(parents=True, exist_ok=True)
        (path / "黄粱传").mkdir(parents=True, exist_ok=True)
        world = new_world(name, premise, direction)
        self.save(name, world)
        return world

    def load(self, name):
        manifest = self.world_dir(name) / "worldview.json"
        if not manifest.exists():
            raise FileNotFoundError(f"世界观「{name}」不存在")
        return json.loads(manifest.read_text(encoding="utf-8"))

    def save(self, name, world):
        manifest = self.world_dir(name) / "worldview.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        tmp = manifest.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(world, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(manifest)

    def delete(self, name):
        path = self.world_dir(name)
        if not (path / "worldview.json").exists():
            raise FileNotFoundError(f"世界观「{name}」不存在")
        shutil.rmtree(path)

    def rename(self, old_name, new_name):
        new_name = safe_name(new_name)
        old_dir = self.world_dir(old_name)
        new_dir = self.world_dir(new_name)
        if not (old_dir / "worldview.json").exists():
            raise FileNotFoundError(f"世界观「{old_name}」不存在")
        if new_name != old_name and new_dir.exists():
            raise ValueError(f"世界观「{new_name}」已存在")
        if new_name != old_name:
            old_dir.rename(new_dir)
            with self._locks_guard:
                self._locks.pop(old_name, None)
        world = self.load(new_name)
        world["name"] = new_name
        self.save(new_name, world)
        return world

    def remove_book_file(self, name, rel_path):
        path = (self.world_dir(name) / rel_path).resolve()
        wdir = self.world_dir(name)
        if wdir not in path.parents:
            raise ValueError("路径越界")
        if path.is_file() and path.suffix == ".md":
            path.unlink()

    def delete_book(self, name, rel_path):
        path = (self.world_dir(name) / rel_path).resolve()
        wdir = self.world_dir(name)
        if wdir not in path.parents:
            raise ValueError("路径越界")
        if path.suffix != ".md" or not path.is_file():
            raise FileNotFoundError("史书文件不存在")
        path.unlink()
        world = self.load(name)
        book_index = world.get("book_index", {})
        for kind in ("ce", "zhuan"):
            for key in [k for k, v in book_index.get(kind, {}).items() if v == rel_path]:
                del book_index[kind][key]
        self.save(name, world)

    def book_rel(self, kind, target_name=None):
        if kind == "tongjian":
            return "幻梦通鉴.md"
        if kind == "ce":
            return f"蜃楼策/{safe_file(target_name)}策.md"
        if kind == "zhuan":
            return f"黄粱传/{safe_file(target_name)}传.md"
        if kind == "jiazhuan":
            return f"黄粱传/{safe_file(target_name)}家传.md"
        raise ValueError(f"未知史书类型: {kind}")

    def write_book(self, name, rel_path, content):
        path = (self.world_dir(name) / rel_path).resolve()
        if self.world_dir(name) not in path.parents:
            raise ValueError("路径越界")
        if path.suffix != ".md":
            raise ValueError("史书必须是 .md 文件")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return rel_path

    def read_book(self, name, rel_path):
        path = (self.world_dir(name) / rel_path).resolve()
        wdir = self.world_dir(name)
        if wdir not in path.parents and path != wdir:
            raise ValueError("路径越界")
        if not path.exists() or path.suffix != ".md":
            raise FileNotFoundError("史书文件不存在")
        return path.read_text(encoding="utf-8")

    def list_books(self, name, world=None):
        wdir = self.world_dir(name)
        books = {"tongjian": None, "ce": [], "zhuan": []}
        tongjian = wdir / "幻梦通鉴.md"
        if tongjian.exists():
            books["tongjian"] = {
                "title": "幻梦通鉴",
                "path": "幻梦通鉴.md",
                "size": tongjian.stat().st_size,
            }
        ce_dir = wdir / "蜃楼策"
        if ce_dir.exists():
            for f in sorted(ce_dir.glob("*.md")):
                books["ce"].append(
                    {"title": f.stem, "path": f"蜃楼策/{f.name}", "size": f.stat().st_size}
                )
        zhuan_dir = wdir / "黄粱传"
        if zhuan_dir.exists():
            for f in sorted(zhuan_dir.glob("*.md")):
                books["zhuan"].append(
                    {"title": f.stem, "path": f"黄粱传/{f.name}", "size": f.stat().st_size}
                )
        return books
