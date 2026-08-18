import json
import threading
import traceback
import urllib.parse
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import (
    PROVIDERS,
    STATIC_DIR,
    TASK_LABELS,
    load_config,
    resolve_model,
    save_config,
)
from .engine import TaishiEngine
from .llm import LLMClient

engine = TaishiEngine()
store = engine.store


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._guard = threading.Lock()

    def start(self, title, fn):
        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "title": title,
            "status": "running",
            "log": [],
            "result": None,
            "error": None,
            "started_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._guard:
            self._jobs[job_id] = job

        def runner():
            def log(msg):
                with self._guard:
                    job["log"].append(
                        {"t": datetime.now().strftime("%H:%M:%S"), "msg": str(msg)}
                    )

            try:
                job["result"] = fn(log)
                job["status"] = "done"
            except Exception as exc:
                job["error"] = str(exc)
                job["status"] = "error"
                traceback.print_exc()

        threading.Thread(target=runner, daemon=True).start()
        return job_id

    def get(self, job_id):
        with self._guard:
            job = self._jobs.get(job_id)
            if not job:
                return None
            return dict(job, log=list(job["log"]))


jobs = JobManager()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


def _mask_key(key):
    if not key:
        return ""
    if len(key) <= 8:
        return "***"
    return f"***{key[-4:]}"


class Handler(BaseHTTPRequestHandler):
    server_version = "TaishiAgent/0.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message, status=400):
        self._send_json({"error": str(message)}, status)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _parts(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        return path, query

    def do_GET(self):
        path, query = self._parts()
        try:
            if path == "/" or path == "/index.html":
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if path == "/api/providers":
                return self._send_json(
                    {"providers": PROVIDERS, "task_labels": TASK_LABELS}
                )
            if path == "/api/config":
                cfg = load_config()
                cfg["api_key_masked"] = _mask_key(cfg.get("api_key", ""))
                cfg["api_key"] = ""
                return self._send_json(cfg)
            if path == "/api/worlds":
                return self._send_json({"worlds": store.list_worlds()})
            if path.startswith("/api/world/"):
                name = path[len("/api/world/"):]
                if name.endswith("/books"):
                    world_name = name[: -len("/books")]
                    world = store.load(world_name)
                    return self._send_json({"books": store.list_books(world_name, world)})
                if name.endswith("/book"):
                    world_name = name[: -len("/book")]
                    rel = (query.get("path") or [""])[0]
                    content = store.read_book(world_name, rel)
                    return self._send_json({"path": rel, "content": content})
                world = store.load(name)
                world.pop("tongjian_sections", None)
                world["books"] = store.list_books(name, world)
                return self._send_json({"world": world})
            if path.startswith("/api/jobs/"):
                job = jobs.get(path[len("/api/jobs/"):])
                if not job:
                    return self._send_error_json("任务不存在", 404)
                return self._send_json({"job": job})
            return self._send_error_json("未知路径", 404)
        except FileNotFoundError as exc:
            return self._send_error_json(exc, 404)
        except Exception as exc:
            return self._send_error_json(exc, 500)

    def do_POST(self):
        path, _ = self._parts()
        body = self._read_body()
        try:
            if path == "/api/config":
                old = load_config()
                incoming = body or {}
                if not incoming.get("api_key"):
                    incoming["api_key"] = old.get("api_key", "")
                cfg = save_config(incoming)
                cfg["api_key_masked"] = _mask_key(cfg.get("api_key", ""))
                cfg["api_key"] = ""
                return self._send_json(cfg)
            if path == "/api/config/test":
                cfg = load_config()
                incoming = body or {}
                base = incoming.get("base_url") or cfg.get("base_url", "")
                key = incoming.get("api_key") or cfg.get("api_key", "")
                model = incoming.get("model") or resolve_model(cfg, "default")
                client = LLMClient(base, key, model, max_tokens=32)
                if not client.available():
                    return self._send_error_json("Base URL / API Key / 模型 未填齐")
                import time

                t0 = time.time()
                reply = client.chat(
                    "你是连通性测试探针。", "回复「太史在线」四字即可。", max_tokens=16
                )
                return self._send_json(
                    {
                        "ok": True,
                        "model": model,
                        "latency": round(time.time() - t0, 2),
                        "reply": reply[:50],
                    }
                )
            if path == "/api/worlds":
                name = (body.get("name") or "").strip()
                premise = (body.get("premise") or "").strip()
                direction = body.get("direction") or "forward"
                if not name or not premise:
                    return self._send_error_json("名称与世界底座均不能为空")
                world = store.create(name, premise, direction)
                return self._send_json({"world": {"name": world["name"]}})
            if path.startswith("/api/world/"):
                rest = path[len("/api/world/"):]
                for suffix, handler in (
                    ("/derive", self._api_derive),
                    ("/settings", self._api_settings),
                    ("/render", self._api_render),
                    ("/prototype", self._api_prototype),
                    ("/correct/event", self._api_correct_event),
                    ("/correct/entity", self._api_correct_entity),
                ):
                    if rest.endswith(suffix):
                        return handler(rest[: -len(suffix)], body)
            return self._send_error_json("未知路径", 404)
        except ValueError as exc:
            return self._send_error_json(exc, 400)
        except FileNotFoundError as exc:
            return self._send_error_json(exc, 404)
        except Exception as exc:
            return self._send_error_json(exc, 500)

    def do_DELETE(self):
        path, query = self._parts()
        try:
            if path.startswith("/api/world/"):
                rest = path[len("/api/world/"):]
                if rest.endswith("/book"):
                    name = rest[: -len("/book")]
                    rel = (query.get("path") or [""])[0]
                    with store.lock(name):
                        store.delete_book(name, rel)
                    return self._send_json({"ok": True})
                with store.lock(rest):
                    store.delete(rest)
                return self._send_json({"ok": True})
            return self._send_error_json("未知路径", 404)
        except (FileNotFoundError, ValueError) as exc:
            return self._send_error_json(exc, 400)
        except Exception as exc:
            return self._send_error_json(exc, 500)

    def do_PATCH(self):
        path, _ = self._parts()
        body = self._read_body()
        try:
            if path.startswith("/api/world/"):
                name = path[len("/api/world/"):]
                with store.lock(name):
                    world = store.load(name)
                    premise = body.get("premise")
                    if premise is not None:
                        world["premise"] = str(premise)
                    if body.get("direction_default") in ("forward", "backward"):
                        world["direction_default"] = body["direction_default"]
                    store.save(name, world)
                    new_name = (body.get("new_name") or "").strip()
                    if new_name and new_name != name:
                        world = store.rename(name, new_name)
                return self._send_json({"world": {"name": world["name"]}})
            return self._send_error_json("未知路径", 404)
        except (FileNotFoundError, ValueError) as exc:
            return self._send_error_json(exc, 400)
        except Exception as exc:
            return self._send_error_json(exc, 500)

    def do_PUT(self):
        path, _ = self._parts()
        body = self._read_body()
        try:
            if path.startswith("/api/world/") and path.endswith("/book"):
                name = path[len("/api/world/") : -len("/book")]
                rel = (body.get("path") or "").strip()
                content = body.get("content")
                if content is None or not rel.endswith(".md"):
                    return self._send_error_json("path 必须是世界内的 .md 史书")
                with store.lock(name):
                    store.write_book(name, rel, str(content))
                return self._send_json({"ok": True, "path": rel})
            return self._send_error_json("未知路径", 404)
        except (FileNotFoundError, ValueError) as exc:
            return self._send_error_json(exc, 400)
        except Exception as exc:
            return self._send_error_json(exc, 500)

    def _api_derive(self, name, body):
        direction = body.get("direction") or None
        focus = (body.get("focus") or "").strip()
        job_id = jobs.start(
            f"推演·{name}",
            lambda log: engine.derive(name, direction=direction, focus=focus, log=log),
        )
        return self._send_json({"job_id": job_id})

    def _api_settings(self, name, body):
        content = (body.get("content") or "").strip()
        if not content:
            return self._send_error_json("设定内容不能为空")
        direction = body.get("direction") or "forward"
        prototype = (body.get("prototype") or "").strip()
        use_web = bool(body.get("use_web"))
        retcon = bool(body.get("retcon"))
        job_id = jobs.start(
            f"整合设定·{name}",
            lambda log: engine.integrate(
                name, content, direction, prototype, use_web, retcon, log
            ),
        )
        return self._send_json({"job_id": job_id})

    def _api_render(self, name, body):
        book = (body.get("book") or "").strip()
        if not book:
            return self._send_error_json("缺少 book 参数")
        job_id = jobs.start(
            f"修史·{name}·{book}",
            lambda log: engine.render_book(name, book, log),
        )
        return self._send_json({"job_id": job_id})

    def _api_correct_event(self, name, body):
        event_id = (body.get("id") or "").strip()
        if not event_id:
            return self._send_error_json("缺少事件 id")
        changes = body.get("changes") or {}
        delete = bool(body.get("delete"))
        job_id = jobs.start(
            f"勘误·{name}",
            lambda log: engine.correct_event(name, event_id, changes, delete, log),
        )
        return self._send_json({"job_id": job_id})

    def _api_correct_entity(self, name, body):
        kind = (body.get("kind") or "").strip()
        entity_id = (body.get("id") or "").strip()
        if kind not in ("nations", "persons", "families") or not entity_id:
            return self._send_error_json("缺少 kind/id")
        changes = body.get("changes") or {}
        delete = bool(body.get("delete"))
        job_id = jobs.start(
            f"勘误·{name}",
            lambda log: engine.correct_entity(name, kind, entity_id, changes, delete, log),
        )
        return self._send_json({"job_id": job_id})

    def _api_prototype(self, name, body):
        query = (body.get("query") or "").strip()
        if not query:
            return self._send_error_json("缺少 query 参数")
        job_id = jobs.start(
            f"考据·{name}·{query}",
            lambda log: engine.prototype_research(name, query, log),
        )
        return self._send_json({"job_id": job_id})

    def _static(self, rel):
        root = STATIC_DIR.resolve()
        path = (root / rel).resolve()
        if root not in path.parents or not path.is_file():
            return self._send_error_json("静态资源不存在", 404)
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(path.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(port=8642, host="127.0.0.1"):
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"太史Agent 已启动：http://{host}:{port}")
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
