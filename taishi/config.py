import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
WORLDS_DIR = ROOT / "worlds"
STATIC_DIR = ROOT / "web_static"

PROVIDERS = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "deepseek/deepseek-chat-v3-0324",
    },
    "gemini": {
        "label": "Gemini (OpenAI兼容)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.0-flash",
    },
    "custom": {
        "label": "自定义端点",
        "base_url": "",
        "default_model": "",
    },
}

TASK_LABELS = {
    "default": "默认模型",
    "derive": "推演模型（正推/倒推）",
    "integrate": "整合模型（设定融入）",
    "render": "修史模型（史书撰写）",
}

DEFAULT_CONFIG = {
    "provider": "deepseek",
    "base_url": PROVIDERS["deepseek"]["base_url"],
    "api_key": "",
    "models": {"default": "deepseek-chat", "derive": "", "integrate": "", "render": ""},
    "temperature": 1.0,
    "max_tokens": 8000,
    "web_search": {"enabled": True, "max_results": 5, "fetch_pages": 3},
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    else:
        data = {}
    cfg = _merge(DEFAULT_CONFIG, data)
    if cfg.get("provider") in PROVIDERS and not data.get("base_url"):
        cfg["base_url"] = PROVIDERS[cfg["provider"]]["base_url"]
    return cfg


def save_config(cfg: dict) -> dict:
    merged = _merge(DEFAULT_CONFIG, cfg)
    CONFIG_PATH.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return merged


def resolve_model(cfg: dict, task: str) -> str:
    models = cfg.get("models", {})
    return (
        models.get(task)
        or models.get("default")
        or PROVIDERS.get(cfg.get("provider"), {}).get("default_model", "")
    )
