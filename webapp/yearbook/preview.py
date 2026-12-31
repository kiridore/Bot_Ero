"""专用回环实例的启动检查和请求边界，不在常规服务探测年报目录。"""

from pathlib import Path

from fastapi import HTTPException, Request

from core import config
from webapp import STATIC_DIR
from webapp.yearbook.release import Release, checked_path, read_gate

_SHARED = config.PROJECT_ROOT / "core" / "web" / "static"
_PAGES = {"/login": "login.html", "/favicon.ico": "favicon.png", "/favicon.png": "favicon.png"}
_API = {"/api/auth/login", "/api/auth/me", "/api/nav", "/openapi.json"}


def validate_root(root: Path) -> None:
    data = Path(config.PYTHON_DATA_PATH)
    exposed = (STATIC_DIR, _SHARED, config.IMAGE_ROOT, config.THUMB_CACHE_DIR, config.FORUM_IMAGES_ROOT,
               config.ACTIVITY_ROOT, config.DONATE_DIR, config.TRPG_CHARS_ROOT, config.USER_SETTINGS_ROOT,
               data / "trpg_records", data / "avatar_cache")
    checked_path(root)
    if root.resolve(strict=True) != root.absolute():
        raise ValueError
    for directory in exposed:
        public = directory.resolve()
        if root.is_relative_to(public) or public.is_relative_to(root):
            raise ValueError


def validate_preview(host: str, port: int) -> None:
    if host != "127.0.0.1" or not 1 <= port <= 65535:
        raise ValueError("年度验收只允许 --host 127.0.0.1 和有效端口")
    root = config.YEARBOOK_ROOT
    if not root or not config.YEARBOOK_GROUP_ID:
        raise ValueError("年度验收需配置 yearbook.group_id 和 paths.yearbook")
    try:
        validate_root(root)
        Release(root, read_gate(root))
    except (HTTPException, OSError, ValueError, RuntimeError) as exc:
        raise ValueError("年度目录不独立、授权无效或尚未启用有效版本") from exc


def preview_error(request: Request) -> int | None:
    port = request.app.state.yearbook_port
    host = "127.0.0.1" if port == 80 else f"127.0.0.1:{port}"
    origin = "http://" + host
    headers = request.headers
    if (not request.client or request.client.host != "127.0.0.1" or request.scope["scheme"] != "http"
            or headers.getlist("host") != [host]
            or any(key in ("forwarded", "x-real-ip", "via") or key.startswith("x-forwarded-") for key in headers)
            or any(value != origin for value in headers.getlist("origin"))
            or any(not value.startswith(origin + "/") for value in headers.getlist("referer"))
            or any(value not in ("same-origin", "none") for value in headers.getlist("sec-fetch-site"))):
        return 403
    path = request.scope["path"]
    if path in _API:
        return None
    if path == "/yearbook/2026" or path.startswith("/api/yearbook/2026/"):
        if path.endswith("/") or request.scope.get("raw_path", path.encode()) != path.encode():
            return 404
        return None
    if path in _PAGES:
        file = STATIC_DIR / _PAGES[path]
    elif path.startswith(("/static/", "/shared/")):
        _, mount, name = path.split("/", 2)
        if ":" in name or "\\" in name or any(part in ("", ".", "..") for part in name.split("/")):
            return 404
        file = (STATIC_DIR if mount == "static" else _SHARED) / name
    else:
        return 404
    try:
        checked_path(file)
    except (ValueError, OSError):
        return 404
    return None
