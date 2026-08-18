import json
import re
import time
import urllib.error
import urllib.request


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, base_url, api_key, model, temperature=1.0, max_tokens=8000, timeout=300):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}

    def available(self):
        return bool(self.base_url and self.api_key and self.model)

    def chat(self, system, user, *, json_mode=False, max_tokens=None, temperature=None):
        if not self.available():
            raise LLMError("尚未配置 API：请在前端右上角「设置」中填写 Base URL、API Key 与模型。")
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        last_err = None
        for attempt in range(4):
            try:
                return self._post(body, json_mode)
            except LLMError as exc:
                last_err = exc
                if json_mode and "400" in str(exc):
                    json_mode = False
                    body.pop("response_format", None)
                    continue
                wait = 2 ** (attempt + 1)
                time.sleep(wait)
        raise LLMError(f"LLM 调用失败（重试4次后放弃）：{last_err}")

    def chat_json(self, system, user, schema_text, *, max_tokens=None):
        prompt = (
            f"{user}\n\n【输出契约】只输出一个 JSON 对象，不要输出任何其他文字、"
            f"不要使用 markdown 代码块。必须输出完整的 JSON：如内容过多，"
            f"宁可减少条目数量、压缩单条文字，也绝不可中途截断。结构如下：\n{schema_text}"
        )
        text = self.chat(system, prompt, json_mode=True, max_tokens=max_tokens)
        return extract_json(text)

    def _post(self, body, json_mode):
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8")[:500]
            except Exception:
                pass
            raise LLMError(f"HTTP {exc.code}: {detail or exc.reason}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise LLMError(f"网络错误: {exc}")
        usage = data.get("usage") or {}
        self.usage["input_tokens"] += usage.get("prompt_tokens", 0)
        self.usage["output_tokens"] += usage.get("completion_tokens", 0)
        self.usage["calls"] += 1
        choices = data.get("choices") or []
        if not choices:
            raise LLMError(f"响应中没有 choices: {str(data)[:300]}")
        content = choices[0].get("message", {}).get("content")
        if not content:
            raise LLMError("响应 content 为空")
        return content


def _close_fragment(s):
    out = []
    stack = []
    in_str = False
    escape = False
    for ch in s:
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
        elif ch in "{[":
            stack.append(ch)
            out.append(ch)
        elif ch in "}]":
            if stack:
                stack.pop()
            out.append(ch)
        else:
            out.append(ch)
    if in_str:
        out.append('"')
    joined = "".join(out).rstrip()
    while joined.endswith(","):
        joined = joined[:-1].rstrip()
    if joined.endswith(":"):
        joined += " null"
    joined = re.sub(
        r"([:,\[]\s*)(t|tr|tru|f|fa|fal|fals|n|nu|nul)$", r"\1null", joined
    )
    closers = {"{": "}", "[": "]"}
    joined += "".join(closers[c] for c in reversed(stack))
    return joined


def _repair_truncated(text):
    start = text.find("{")
    if start == -1:
        raise LLMError(f"输出中不含 JSON 对象：{text[:200]}")
    s = text[start:]
    candidates = [s]
    candidates += [s[: i + 1] for i in range(len(s) - 1, -1, -1) if s[i] in "{[:,"]
    for cand in candidates:
        try:
            return json.loads(_close_fragment(cand))
        except json.JSONDecodeError:
            continue
    raise LLMError(f"无法修复被截断的 JSON：{text[:200]}")


def extract_json(text):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        chunk = text[start : end + 1]
        chunk = re.sub(r",\s*([}\]])", r"\1", chunk)
        chunk = re.sub(r"//[^\n]*", "", chunk)
        try:
            return json.loads(chunk)
        except json.JSONDecodeError:
            depth = 0
            for i, ch in enumerate(text[start:], start):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start : i + 1])
                        except json.JSONDecodeError:
                            break
    return _repair_truncated(text)
