"""年报写操作的同源和体积边界，必须在 FastAPI 解析请求体之前。"""
import json

from starlette.datastructures import Headers, URL
from starlette.responses import JSONResponse

from webapp.yearbook.release import _unique_fields

_LIMIT = 8 * 1024 * 1024


class YearbookWrites:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or not scope["path"].startswith("/api/yearbook/")
                or scope["method"] not in {"POST", "PUT", "DELETE", "PATCH"}):
            return await self.app(scope, receive, send)

        async def reject(status):
            response = JSONResponse({"detail": "请求未通过核验"}, status_code=status)
            await response(scope, receive, send)

        h = Headers(scope=scope)
        origin = h.getlist("origin")
        here = str(URL(scope=scope).replace(path="", query=""))
        if (h.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")
                or (origin and origin != [here])
                or (not origin and not h.get("authorization", "").startswith("Bearer "))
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
