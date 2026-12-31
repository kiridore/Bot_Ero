from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.auth import verify_login_key
from core.onebot_client import resolve_avatar_url, resolve_display_name
from core.web.auth_deps import AUTH_COOKIE_NAME, get_current_user_id
from webapp import STATIC_DIR

from webapp.gallery.app import router as gallery_router
from webapp.guestbook.app import router as guestbook_router
from webapp.profile.app import router as profile_router
from webapp.trpg.app import router as trpg_router
from webapp.alarms.app import router as alarms_router
from webapp.activities.app import router as activities_router
from webapp.live.app import router as live_router
from webapp.forum.app import router as forum_router
from webapp.timeline.app import router as timeline_router
from webapp.tools.app import router as tools_router
from webapp.weekly.app import router as weekly_router
from webapp.donate.app import router as donate_router
from webapp.appversion.app import router as appversion_router
from webapp.yearbook.app import router as yearbook_router
from webapp.yearbook.preview import preview_error
from webapp.yearbook.writes import YearbookWrites

SHARED_STATIC_DIR = Path(__file__).resolve().parent.parent / "core" / "web" / "static"

app = FastAPI(title="BotEro Web", version="1.0.0")
app.state.yearbook_preview = False
app.add_middleware(YearbookWrites)

# —— 全局登录门控 ——
# 白名单：登录页/登录 API/静态资源；/api/timeline/events* 为 bot 事件上报
# （携带独立事件令牌，由路由自身 _require_event_token 校验，不走用户登录）
_PUBLIC_PATHS = {"/login", "/api/auth/login", "/favicon.ico", "/favicon.png"}
_PUBLIC_PREFIXES = ("/static/", "/shared/", "/api/timeline/events")
# 未登录时返回 401（而非 302）的路径：API 与媒体子资源（<img> 跟随 302 会把登录页 HTML 当图片渲染）
_UNAUTHORIZED_PREFIXES = ("/api/", "/thumb/", "/media/", "/forum/media/", "/archive/", "/donate/media/", "/trpg/media/")


@app.middleware("http")
async def login_guard(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or path in _PUBLIC_PATHS or path.startswith(_PUBLIC_PREFIXES):
        return await call_next(request)
    authorization = request.headers.get("Authorization")
    token = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if not token:
        token = request.cookies.get(AUTH_COOKIE_NAME, "")
    if verify_login_key(token) is None:
        if path.startswith(_UNAUTHORIZED_PREFIXES):
            return JSONResponse({"detail": "未登录"}, status_code=401)
        next_url = path + (("?" + request.url.query) if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(next_url, safe='')}", status_code=302)
    return await call_next(request)


# —— 静态资产防陈旧：无 Cache-Control 时浏览器启发式缓存会让 nav.js、导航 API
# 这类内容变更型资产长期陈旧（如导航改名不生效）；no-cache = 每次带 ETag 重验证，304 极便宜。
# /archive/ 媒体同理：活动作品可同名重传覆盖，同 URL 不重验证会让页面一直显示旧图
@app.middleware("http")
async def static_revalidate(request: Request, call_next):
    if app.state.yearbook_preview:
        error = await run_in_threadpool(preview_error, request)
        if error:
            return JSONResponse({"detail": "请求不可用"}, status_code=error,
                                headers={"Cache-Control": "private, no-store"})
    resp = await call_next(request)
    path = request.scope["path"]
    if path.startswith(("/yearbook/", "/api/yearbook/")):
        if resp.status_code == 422:
            resp = JSONResponse({"detail": "请求参数无效"}, status_code=422)
        resp.headers["Cache-Control"] = "private, no-store"
    if path.startswith(("/static/", "/shared/", "/archive/")) or path == "/api/nav":
        resp.headers["Cache-Control"] = "no-cache"
    return resp


class LoginIn(BaseModel):
    key: str


class SessionOut(BaseModel):
    user_id: str
    display_name: str
    avatar_url: str
    token: str


@app.post("/api/auth/login", response_model=SessionOut)
def api_login(body: LoginIn):
    uid = verify_login_key(body.key.strip())
    if uid is None:
        raise HTTPException(status_code=401, detail="密钥无效")
    token = body.key.strip()
    return SessionOut(
        user_id=uid,
        display_name=resolve_display_name(uid),
        avatar_url=resolve_avatar_url(uid),
        token=token,
    )


@app.get("/api/auth/me", response_model=SessionOut)
def api_me(user_id: Annotated[str, Depends(get_current_user_id)]):
    return SessionOut(
        user_id=user_id,
        display_name=resolve_display_name(user_id),
        avatar_url=resolve_avatar_url(user_id),
        token="",
    )


# 社区主页（时间线，登录可见；根域 / 由 Caddy 反代到本进程）
@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "timeline.html")


# 登录页（门控白名单内，未登录可访问）
@app.get("/login")
def login_page():
    return FileResponse(STATIC_DIR / "login.html")


# 站点图标（浏览器默认请求 /favicon.ico；两路径均指向同一 png，登录前也可加载）
@app.get("/favicon.ico")
@app.get("/favicon.png")
def favicon():
    return FileResponse(STATIC_DIR / "favicon.png", media_type="image/png")


app.include_router(gallery_router)
app.include_router(guestbook_router)
app.include_router(profile_router)
app.include_router(trpg_router)
app.include_router(alarms_router)
app.include_router(activities_router)
app.include_router(live_router)
app.include_router(timeline_router)
app.include_router(forum_router)
app.include_router(tools_router)
app.include_router(weekly_router)
app.include_router(donate_router)
app.include_router(appversion_router)
app.include_router(yearbook_router)
app.mount("/shared", StaticFiles(directory=SHARED_STATIC_DIR), name="shared")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# —— OpenAPI 契约：全局 Bearer 声明（执行仍在 login_guard，此处仅供客户端代码生成）——
_SECURITY_EXEMPT = ("/api/auth/login", "/api/timeline/events")


def _openapi_with_security():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    components = schema.setdefault("components", {})
    components["securitySchemes"] = {"bearerAuth": {"type": "http", "scheme": "bearer"}}
    schema["security"] = [{"bearerAuth": []}]
    for path, item in schema["paths"].items():
        if path == _SECURITY_EXEMPT[0] or path.startswith(_SECURITY_EXEMPT[1]):
            for method in item.values():
                if isinstance(method, dict):
                    method["security"] = []
    app.openapi_schema = schema
    return schema


app.openapi = _openapi_with_security
