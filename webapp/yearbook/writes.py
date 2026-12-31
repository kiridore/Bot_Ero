"""年报写操作的同源和体积边界，必须在 FastAPI 解析请求体之前。"""
import json
import logging
import re
from ipaddress import IPv4Address, IPv6Address

from starlette.datastructures import Headers, URL
from starlette.responses import JSONResponse

from core import config
from webapp.yearbook.release import _unique_fields

logger = logging.getLogger(__name__)
_LIMIT = 8 * 1024 * 1024


def _public_origin(value: object) -> str | None:
    """空串沿用请求来源；None 表示显式错配，不得回退。"""
    if value == "":
        return ""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"https://([a-z0-9.-]{1,253}|\[[0-9a-f:.]+\])(?::([0-9]{1,5}))?/?",
                         value, re.ASCII | re.IGNORECASE)
    if not match:
        return None
    host = match[1].lower()
    port = int(match[2] or "443")
    if not 1 <= port <= 65535:
        return None
    try:
        if host.startswith("["):
            host = f"[{IPv6Address(host[1:-1])}]"
        elif host.rsplit(".", 1)[-1].isdigit():
            host = str(IPv4Address(host))
        elif not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")):
            return None
    except ValueError:
        return None
    return f"https://{host}" + (f":{port}" if port != 443 else "")


class YearbookWrites:
    def __init__(self, app):
        self.app = app
        self.public_origin = _public_origin(config.YEARBOOK_PUBLIC_ORIGIN)
        if self.public_origin is None:
            logger.error("yearbook.public_origin 无效，请填写 https://站点域名[:端口]；已拒绝正式年报写入")

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or not scope["path"].startswith("/api/yearbook/")
                or scope["method"] not in {"POST", "PUT", "DELETE", "PATCH"}):
            return await self.app(scope, receive, send)

        async def reject(status):
            response = JSONResponse({"detail": "请求未通过核验"}, status_code=status)
            await response(scope, receive, send)

        h = Headers(scope=scope)
        origin = h.getlist("origin")
        authorization = h.get("authorization", "")
        bearer = authorization.startswith("Bearer ") and authorization[7:].strip()
        # 反代后的协议和主机可能都是内网地址；配置后只认公开来源。
        here = "" if scope["app"].state.yearbook_preview else self.public_origin
        if here is None:
            return await reject(403)
        if not here:
            here = str(URL(scope=scope).replace(path="", query=""))
        if (any(value not in ("same-origin", "none") for value in h.getlist("sec-fetch-site"))
                or (origin and origin != [here])
                or (not origin and not bearer)
                or any(not value.startswith(here + "/") for value in h.getlist("referer"))):
            return await reject(403)
        if (len(h.getlist("content-type")) != 1 or h["content-type"].split(";")[0].strip().lower() != "application/json"
                or h.get("content-encoding", "identity") != "identity"):
            return await reject(422)
        raw = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(raw) + len(chunk) > _LIMIT:
                return await reject(413)
            raw.extend(chunk)
            if not event.get("more_body"):
                break
        try:
            if not isinstance(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields), dict):
                return await reject(422)
        except (ValueError, RecursionError):
            return await reject(422)

        async def body():
            nonlocal raw
            if not raw:
                return await receive()
            data = bytes(raw)
            raw.clear()
            return {"type": "http.request", "body": data, "more_body": False}

        return await self.app(scope, body, send)
