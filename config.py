from pathlib import Path
from urllib.request import getproxies, proxy_bypass
from urllib.parse import urlsplit

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parent
MODELS = ("gemini-4-hydrogen", "gemini-3.5-flash-lite")


def api_key() -> str:
    key = dotenv_values(ROOT / ".env", encoding="utf-8-sig").get("GEMINI_API_KEY")
    if not key:
        raise ValueError("请在项目 .env 中填写 GEMINI_API_KEY")
    return key


def save_api_key(value: str) -> None:
    value = value.strip()
    if not value or any(ch.isspace() for ch in value) or value.startswith("GEMINI_API_KEY="):
        raise ValueError("请只粘贴密钥本身。")
    # 只更新密钥这一项，保留 .env 里的其他配置。
    set_key(ROOT / ".env", "GEMINI_API_KEY", value, encoding="utf-8-sig")
    if api_key() != value:
        raise ValueError("保存后未能读回刚输入的密钥。")


def gemini_proxy() -> str | None:
    # Gemini 的目标是 HTTPS，本地代理自身通常通过 HTTP 接收连接。
    if proxy_bypass("generativelanguage.googleapis.com"):
        return None
    proxies = getproxies()
    proxy = proxies.get("https") or proxies.get("all") or proxies.get("http")
    if proxy:
        url = urlsplit(proxy)
        if url.scheme == "https" and url.hostname in {"localhost", "127.0.0.1", "::1"}:
            return url._replace(scheme="http").geturl()
    return proxy
