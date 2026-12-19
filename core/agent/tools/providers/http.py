from __future__ import annotations

from urllib.request import Request, urlopen


def fetch_registered_url(url: str, allowed_hosts: tuple[str, ...], *, timeout=25, max_bytes=3_000_000) -> bytes:
    request = Request(url, headers={"User-Agent": "SAME-Research-Prototype/1.0"})
    with urlopen(request, timeout=timeout) as response:
        host = response.geturl().split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
        if host not in allowed_hosts:
            raise ValueError("数据来源重定向到未登记的域名，已停止获取。")
        raw = response.read(max_bytes + 1)
    if not raw or len(raw) > max_bytes:
        raise ValueError(f"原文件为空或超出 {max_bytes // 1_000_000} MB 的样例获取限制。")
    return raw


def probe_registered_url(url: str, allowed_hosts: tuple[str, ...], *, timeout=12) -> dict:
    request = Request(url, headers={"User-Agent": "SAME-Research-Prototype/1.0"}, method="HEAD")
    with urlopen(request, timeout=timeout) as response:
        host = response.geturl().split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
        if host not in allowed_hosts:
            raise ValueError("数据来源重定向到未登记的域名，已停止检索。")
        return {"content_type": response.headers.get_content_type(),
                "content_length": int(response.headers.get("Content-Length") or 0),
                "url": response.geturl()}
