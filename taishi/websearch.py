import html
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self._in_a = False
        self._cur_href = ""
        self._cur_text = []
        self._in_snippet = False
        self._snippet = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        cls = attrs.get("class", "")
        if tag == "a" and "result__a" in cls:
            self._in_a = True
            self._cur_href = attrs.get("href", "")
            self._cur_text = []
        elif "result__snippet" in cls:
            self._in_snippet = True
            self._snippet = []

    def handle_endtag(self, tag):
        if tag == "a" and self._in_a:
            self._in_a = False
            url = self._resolve(self._cur_href)
            title = "".join(self._cur_text).strip()
            if url and title:
                self.results.append({"title": title, "url": url, "snippet": ""})
        elif self._in_snippet and tag in ("a", "div", "td"):
            self._in_snippet = False
            if self.results:
                self.results[-1]["snippet"] = " ".join("".join(self._snippet).split())

    def handle_data(self, data):
        if self._in_a:
            self._cur_text.append(data)
        elif self._in_snippet:
            self._snippet.append(data)

    @staticmethod
    def _resolve(href):
        if href.startswith("//duckduckgo.com/l/") or "duckduckgo.com/l/?" in href:
            qs = urllib.parse.urlparse(href if "://" in href else f"https:{href}").query
            params = urllib.parse.parse_qs(qs)
            return params.get("uddg", [""])[0]
        return href if href.startswith("http") else ""


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "header", "footer", "nav", "form", "aside"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr", "div"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data):
        if self._skip == 0:
            self.parts.append(data)

    def text(self, limit):
        raw = html.unescape("".join(self.parts))
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n\s*\n+", "\n", raw)
        return raw.strip()[:limit]


def search(query, max_results=5, timeout=20):
    data = urllib.parse.urlencode({"q": query}).encode("utf-8")
    req = urllib.request.Request(
        "https://html.duckduckgo.com/html/",
        data=data,
        headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"搜索请求失败: {exc}")
    parser = _LinkParser()
    parser.feed(page)
    results = []
    seen = set()
    for item in parser.results:
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        results.append(item)
        if len(results) >= max_results:
            break
    return results


def fetch_text(url, limit=6000, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read(800_000)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return f"（抓取失败: {exc}）"
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", ctype)
    if m:
        charset = m.group(1)
    page = raw.decode(charset, errors="ignore")
    parser = _TextExtractor()
    try:
        parser.feed(page)
    except Exception:
        pass
    return parser.text(limit)


def gather_material(query, max_results=5, fetch_pages=3):
    results = search(query, max_results=max_results)
    if not results:
        return "（未检索到结果）", []
    blocks = []
    for i, item in enumerate(results):
        block = f"[{i + 1}] {item['title']}\n{item['url']}\n摘要：{item.get('snippet', '')}"
        if i < fetch_pages:
            body = fetch_text(item["url"], limit=4000)
            block += f"\n正文节录：\n{body}"
        blocks.append(block)
    return "\n\n".join(blocks), results
