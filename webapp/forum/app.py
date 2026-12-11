"""议事厅子应用：长文/公告/投票/评论（统一登录鉴权）。"""

import json
import re
from datetime import datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core.timeline_client import emit_event, retract_event
from core.tiptap import tiptap_to_plain
from core.web.auth_deps import get_current_user_id
from core.onebot_client import resolve_avatar_url, resolve_display_name
from core.database_manager import DbManager
from core.config import FORUM_IMAGE_MAX_BYTES, FORUM_IMAGES_ROOT
from webapp import STATIC_DIR

router = APIRouter()

EXCERPT_LONG = 150   # 长文/公告节选长度
EXCERPT_COMMENT = 80  # 评论节选长度


def _author_fields(user_id) -> dict:
    """作者展示字段：昵称 + 头像（OneBot 解析，失败降级回 id）。"""
    uid = str(user_id)
    return {
        "author_name": resolve_display_name(uid),
        "author_avatar": resolve_avatar_url(uid),
    }


def _excerpt(body_json_str: str, max_len: int) -> str:
    """从 Tiptap JSON 字符串提取纯文本节选（max_len 字 + …）。JSON 解析失败返回空串。"""
    if not body_json_str:
        return ""
    try:
        doc = json.loads(body_json_str)
    except (TypeError, ValueError):
        return ""
    text = tiptap_to_plain(doc).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len].rstrip() + "…"


_ALLOWED_IMAGE_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _save_forum_image(data: bytes, content_type: str | None) -> str:
    """校验并保存议事厅正文图片，返回文件名（uuid，不可枚举）。"""
    mime = (content_type or "").split(";")[0].strip().lower()
    ext = _ALLOWED_IMAGE_MIME.get(mime)
    if ext is None:
        raise ValueError("仅支持 JPG / PNG / WebP / GIF 图片")
    if len(data) > FORUM_IMAGE_MAX_BYTES:
        raise ValueError(f"图片不能超过 {FORUM_IMAGE_MAX_BYTES // (1024 * 1024)} MB")

    FORUM_IMAGES_ROOT.mkdir(parents=True, exist_ok=True)
    name = f"f{uuid4().hex}{ext}"
    (FORUM_IMAGES_ROOT / name).write_bytes(data)
    return name


def _upload_or_400(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _emit_post_event(post: dict) -> None:
    """帖子创建/编辑后向时间线发事件。best-effort。"""
    title_verb = {
        "post": "在议事厅发布了长文",
        "announce": "发布了公告",
        "poll": "发起了投票",
    }.get(post["type"], "在议事厅发布了内容")
    title = f"{{id:{post['author_user_id']}}} {title_verb}「{post['title']}」"
    desc = _excerpt(post.get("body_json") or "", EXCERPT_LONG) if post["type"] != "poll" else ""
    emit_event(
        source="forum",
        actor_id=str(post["author_user_id"]),
        actor_qq=str(post["author_user_id"]),
        title=title,
        description=desc,
        target_url=f"/forum/{post['id']}",
        dedup_key=f"forum_post:{post['id']}",
    )


def _emit_comment_event(comment: dict, post: dict) -> None:
    title = f"{{id:{comment['author_user_id']}}} 在「{post['title']}」回复了"
    desc = comment.get("body_text", "")[:EXCERPT_COMMENT]
    if len(comment.get("body_text", "")) > EXCERPT_COMMENT:
        desc += "…"
    emit_event(
        source="forum",
        actor_id=str(comment["author_user_id"]),
        actor_qq=str(comment["author_user_id"]),
        title=title,
        description=desc,
        target_url=f"/forum/{comment['post_id']}",
        dedup_key=f"forum_comment:{comment['id']}",
    )


# —— 输入模型 ——

class PollOptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class PollIn(BaseModel):
    title: str = Field(default="", max_length=200)
    allow_multi: bool = False
    options: list[PollOptionIn] = Field(min_length=2)


class PostCreateIn(BaseModel):
    type: str = Field(pattern="^(post|announce|poll)$")
    title: str = Field(min_length=1, max_length=200)
    body_json: str = Field(default="")
    tags: list[str] = Field(default_factory=list)
    polls: list[PollIn] = Field(default_factory=list)
    poll_anonymous: bool = False
    poll_deadline: str | None = None  # "YYYY-MM-DD HH:MM:SS"


class PostUpdateIn(BaseModel):
    title: str | None = None
    body_json: str | None = None
    tags: list[str] | None = None  # None=不动，[]=清空


class CommentCreateIn(BaseModel):
    body_text: str = Field(min_length=1, max_length=2000)
    parent_id: int | None = None  # 回复目标评论 id；None=顶层评论


class CommentUpdateIn(BaseModel):
    body_text: str = Field(min_length=1, max_length=2000)


class VoteIn(BaseModel):
    poll_id: int
    option_ids: list[int] = Field(min_length=1)


class TagCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)


# —— 输出模型 ——
class OkOut(BaseModel):
    ok: bool


class CreatedOut(BaseModel):
    ok: bool
    id: int


class ImageUploadOut(BaseModel):
    url: str


class PostListItemOut(BaseModel):
    id: int
    author_user_id: str
    type: str
    title: str
    status: str
    pinned: int
    created_at: str
    updated_at: str
    poll_deadline: str | None = None
    view_count: int
    author_name: str
    author_avatar: str


class PostsPageOut(BaseModel):
    items: list[PostListItemOut]
    next_cursor: int | None = None


class PollOptionOut(BaseModel):
    id: int
    text: str
    ord: int
    count: int


class PollOut(BaseModel):
    id: int
    title: str
    allow_multi: bool
    options: list[PollOptionOut]
    my_vote: list[int]


class PostDetailOut(BaseModel):
    """polls 仅投票帖存在，由 extra="allow" 透传（无键 ≠ null）。"""

    model_config = ConfigDict(extra="allow")
    id: int
    author_user_id: str
    type: str
    title: str
    body_json: str
    status: str
    pinned: int
    created_at: str
    updated_at: str
    notified_at: str | None = None
    poll_anonymous: int
    poll_deadline: str | None = None
    view_count: int
    tags: list[str]
    author_name: str
    author_avatar: str


class CommentBaseOut(BaseModel):
    id: int
    post_id: int
    author_user_id: str
    body_text: str
    status: str
    created_at: str
    edited_at: str | None = None
    parent_id: int | None = None
    root_id: int | None = None


class CommentOut(CommentBaseOut):
    """reply_to_* 为条件键，由 extra="allow" 透传（无键 ≠ null）。"""

    model_config = ConfigDict(extra="allow")

    author_name: str
    author_avatar: str


class CommentThreadOut(CommentOut):
    replies: list[CommentOut] = []


class CommentsPageOut(BaseModel):
    items: list[CommentThreadOut]
    next_cursor: int | None = None
    total: int


class CommentUpdatedOut(BaseModel):
    ok: bool
    comment: CommentBaseOut


class ClosePollOut(BaseModel):
    ok: bool
    closed: bool


class TagItemOut(BaseModel):
    id: int
    name: str
    created_at: str | None = None
    post_count: int


class TagsOut(BaseModel):
    tags: list[TagItemOut]


# —— 路由 ——

@router.get("/api/forum/posts", response_model=PostsPageOut)
def list_posts(
    user_id: Annotated[str, Depends(get_current_user_id)],
    tag: str | None = Query(default=None),
    type: str | None = Query(default=None, pattern="^(post|announce|poll)$"),
    cursor: int | None = Query(default=None),
    page_size: int = Query(default=20, ge=1, le=50),
):
    db = DbManager()
    rows = db.forum.list_posts(tag=tag, type_=type, cursor=cursor, limit=page_size)
    has_more = len(rows) > page_size
    rows = rows[:page_size]
    next_cursor = rows[-1][0] if has_more and rows else None
    items = []
    for r in rows:
        cols = ("id", "author_user_id", "type", "title", "status", "pinned", "created_at", "updated_at", "poll_deadline", "view_count")
        item = dict(zip(cols, r))
        item.update(_author_fields(item["author_user_id"]))
        items.append(item)
    return {"items": items, "next_cursor": next_cursor}


@router.post("/api/forum/posts", response_model=CreatedOut)
def create_post(
    body: PostCreateIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    # 公告每日 1 次限制
    if body.type == "announce":
        if db.forum.count_today_announces(user_id) >= 1:
            raise HTTPException(status_code=429, detail="今天已经发过公告了，每人每天至多 1 条")
    # 投票帖至少 1 个子投票；每个子投票至少 2 个选项（由 PollIn.options 的 min_length=2 保证）
    if body.type == "poll" and len(body.polls) < 1:
        raise HTTPException(status_code=400, detail="投票至少需要 1 个子投票")
    # 截止时间格式校验
    deadline = body.poll_deadline
    if deadline:
        try:
            datetime.strptime(deadline, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise HTTPException(status_code=400, detail="poll_deadline 格式错误，应为 YYYY-MM-DD HH:MM:SS")
        # 截止必须未来
        if deadline <= datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
            raise HTTPException(status_code=400, detail="截止时间必须在未来")
    # tags：按名查/建
    tag_ids = []
    for name in body.tags:
        name = name.strip()
        if not name:
            continue
        self_cur = db.conn.cursor()
        self_cur.execute("SELECT id FROM forum_tags WHERE name = ?", (name,))
        row = self_cur.fetchone()
        if row:
            tag_ids.append(row[0])
        else:
            tid = db.forum.create_tag(name, user_id)
            if tid:
                tag_ids.append(tid)
    # 子投票结构（每个子投票：问题 + 单选/多选 + 选项文本）
    polls = [
        {
            "title": p.title,
            "allow_multi": p.allow_multi,
            "options": [o.text for o in p.options],
        }
        for p in body.polls
    ] if body.polls else None
    # 写入
    pid = db.forum.create_post(
        author_user_id=user_id,
        type_=body.type,
        title=body.title,
        body_json=body.body_json,
        polls=polls,
        tag_ids=tag_ids or None,
        poll_anonymous=body.poll_anonymous,
        poll_deadline=deadline,
    )
    post = db.forum.get_post(pid)
    _emit_post_event(post)
    return {"ok": True, "id": pid}


@router.post("/api/forum/images", response_model=ImageUploadOut)
async def api_forum_image_upload(
    user_id: Annotated[str, Depends(get_current_user_id)],
    file: UploadFile = File(...),
):
    data = await file.read()
    name = _upload_or_400(_save_forum_image, data, file.content_type)
    return {"url": f"/forum/media/{name}"}


@router.get("/api/forum/posts/{post_id}", response_model=PostDetailOut)
def get_post(
    post_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    # 浏览计数：每次详情 GET 自增 1（含编辑页预填加载），返回值含本次浏览
    if db.forum.register_view(post_id) is None:
        raise HTTPException(status_code=404, detail="帖子不存在")
    post = db.forum.get_post(post_id)
    post.update(_author_fields(post["author_user_id"]))
    # 投票帖：附带每个子投票的选项票数 + 当前用户已投选项
    if post["type"] == "poll":
        post["polls"] = db.forum.get_polls(post_id, user_id)
    # tag 名数组已包含
    return post


@router.patch("/api/forum/posts/{post_id}", response_model=OkOut)
def update_post(
    post_id: int,
    body: PostUpdateIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    # 校验作者
    existing = db.forum.get_post(post_id)
    if not existing:
        raise HTTPException(status_code=404, detail="帖子不存在")
    if str(existing["author_user_id"]) != str(user_id):
        raise HTTPException(status_code=403, detail="只能编辑自己的帖子")
    # tags 解析
    tag_ids = None
    if body.tags is not None:
        tag_ids = []
        for name in body.tags:
            name = name.strip()
            if not name:
                continue
            c = db.conn.cursor()
            c.execute("SELECT id FROM forum_tags WHERE name = ?", (name,))
            row = c.fetchone()
            if row:
                tag_ids.append(row[0])
            else:
                tid = db.forum.create_tag(name, user_id)
                if tid:
                    tag_ids.append(tid)
    ok = db.forum.update_post(
        post_id, user_id,
        title=body.title,
        body_json=body.body_json,
        tag_ids=tag_ids,
    )
    if not ok:
        raise HTTPException(status_code=403, detail="只能编辑自己的帖子")
    # 编辑后撤回旧事件并以同 key 重发最新内容：重发行带新 rowid/新 received_at，
    # 按新事件重新入列计算未读（同 key 用于下次编辑/删除时按已知 key 撤回当前卡片）
    retract_event(source="forum", dedup_key=f"forum_post:{post_id}")
    _emit_post_event(db.forum.get_post(post_id))
    return {"ok": True}


@router.delete("/api/forum/posts/{post_id}", response_model=OkOut)
def delete_post(
    post_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    # 删帖是物理删除（FK 级联清评论），评论事件 key 只能删前取
    comment_ids = db.forum.list_comment_ids(post_id)
    ok = db.forum.delete_post(post_id, user_id)
    if not ok:
        raise HTTPException(status_code=403, detail="只能删除自己的帖子")
    # 先子后父：评论与投票结束事件都属于这帖，留下就是指向 404 的孤儿卡片
    for cid in comment_ids:
        retract_event(source="forum", dedup_key=f"forum_comment:{cid}")
    retract_event(source="forum", dedup_key=f"forum_poll_close:{post_id}")
    retract_event(source="forum", dedup_key=f"forum_post:{post_id}")
    return {"ok": True}


@router.get("/api/forum/posts/{post_id}/comments", response_model=CommentsPageOut)
def list_comments(
    post_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
    cursor: int | None = Query(default=None),
    page_size: int = Query(default=30, ge=1, le=100),
):
    db = DbManager()
    threads, has_more, total = db.forum.list_comment_threads(post_id, cursor=cursor, limit=page_size)
    # 批量解析昵称/头像（同请求内去重，避免重复 OneBot 调用）
    author_cache: dict[str, dict] = {}

    def _fields(uid: str) -> dict:
        if uid not in author_cache:
            author_cache[uid] = _author_fields(uid)
        return author_cache[uid]

    parent_author = {c["id"]: c["author_user_id"] for t in threads for c in [t, *t["replies"]]}

    def _shape(c: dict) -> dict:
        item = {k: c[k] for k in
                ("id", "post_id", "author_user_id", "body_text", "status",
                 "created_at", "edited_at", "parent_id", "root_id")}
        item.update(_fields(c["author_user_id"]))
        if c["parent_id"] is not None and c["parent_id"] != c["root_id"]:
            uid = parent_author.get(c["parent_id"])
            if uid:
                item["reply_to_user_id"] = uid
                item["reply_to_name"] = _fields(uid).get("author_name") or uid
        return item

    items = []
    for t in threads:
        item = _shape(t)
        item["replies"] = [_shape(r) for r in t["replies"]]
        items.append(item)
    next_cursor = items[-1]["id"] if has_more and items else None
    return {"items": items, "next_cursor": next_cursor, "total": total}


@router.post("/api/forum/posts/{post_id}/comments", response_model=CreatedOut)
def create_comment(
    post_id: int,
    body: CommentCreateIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    post = db.forum.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
    comment = db.forum.create_comment(post_id, user_id, body.body_text.strip(), body.parent_id)
    if comment is None:
        raise HTTPException(status_code=400, detail="回复目标评论不存在或不可回复")
    _emit_comment_event(comment, post)
    return {"ok": True, "id": comment["id"]}


@router.patch("/api/forum/comments/{comment_id}", response_model=CommentUpdatedOut)
def update_comment(
    comment_id: int,
    body: CommentUpdateIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    comment = db.forum.get_comment(comment_id)
    if not comment or comment["status"] == "deleted":
        raise HTTPException(status_code=404, detail="评论不存在")
    if str(comment["author_user_id"]) != str(user_id):
        raise HTTPException(status_code=403, detail="只能编辑自己的评论")
    updated = db.forum.update_comment(comment_id, user_id, body.body_text.strip())
    if not updated:
        raise HTTPException(status_code=403, detail="只能编辑自己的评论")
    # 编辑语义与帖子一致：撤回旧事件并按同 key 重发最新内容（重新入列计未读）
    post = db.forum.get_post(updated["post_id"])
    if post:
        retract_event(source="forum", dedup_key=f"forum_comment:{comment_id}")
        _emit_comment_event(updated, post)
    return {"ok": True, "comment": updated}


@router.delete("/api/forum/comments/{comment_id}", response_model=OkOut)
def delete_comment(
    comment_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    mode = db.forum.delete_comment(comment_id, user_id)
    if not mode:
        raise HTTPException(status_code=403, detail="只能删除自己的评论")
    # 软删占位时子回复事件保留（各自内容未变）
    retract_event(source="forum", dedup_key=f"forum_comment:{comment_id}")
    return {"ok": True}


@router.post("/api/forum/posts/{post_id}/vote", response_model=OkOut)
def vote(
    post_id: int,
    body: VoteIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    ok, err = db.forum.vote(post_id, body.poll_id, body.option_ids, user_id)
    if ok:
        return {"ok": True}
    code_map = {
        "not_found": (404, "帖子或子投票不存在"),
        "not_poll": (400, "该帖不是投票"),
        "closed": (422, "投票已结束"),
        "expired": (422, "投票已截止"),
        "invalid_option": (400, "投票选项无效"),
        "no_option": (400, "请至少选择一个选项"),
        "too_many": (400, "单选投票只能投 1 个选项"),
        "duplicate": (409, "你已经投过这个投票"),
    }
    sc, msg = code_map.get(err, (500, "投票失败"))
    raise HTTPException(status_code=sc, detail=msg)


@router.post("/api/forum/posts/{post_id}/close", response_model=ClosePollOut)
def close_poll(
    post_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    post = db.forum.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
    if str(post["author_user_id"]) != str(user_id):
        raise HTTPException(status_code=403, detail="只能关闭自己的投票")
    if post["type"] != "poll":
        raise HTTPException(status_code=400, detail="该帖不是投票")
    closed = db.forum.close_poll(post_id)
    if closed:
        emit_event(
            source="forum",
            actor_id=str(user_id),
            actor_qq=str(user_id),
            title=f"投票「{post['title']}」已结束",
            target_url=f"/forum/{post_id}",
            dedup_key=f"forum_poll_close:{post_id}",
        )
    return {"ok": True, "closed": closed}


@router.get("/api/forum/tags", response_model=TagsOut)
def list_tags(
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    rows = db.forum.list_tags_with_counts()
    return {"tags": [{"id": r[0], "name": r[1], "created_at": r[2], "post_count": r[3]} for r in rows]}


@router.post("/api/forum/tags", response_model=CreatedOut)
def create_tag(
    body: TagCreateIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
):
    db = DbManager()
    tid = db.forum.create_tag(body.name, user_id)
    if tid is None:
        raise HTTPException(status_code=409, detail="tag 名已存在")
    return {"ok": True, "id": tid}


# —— 页面 ——

def _serve(name: str):
    path = STATIC_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=500, detail=f"缺少静态页面 {name}")
    return FileResponse(path)


@router.get("/forum")
def forum_page():
    return _serve("forum.html")


@router.get("/forum/new")
def forum_new_page():
    return _serve("forum_new.html")


@router.get("/forum/tags")
def forum_tags_page():
    return _serve("forum_tags.html")


@router.get("/forum/media/{filename}")
def forum_media(filename: str):
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="非法路径")
    path = FORUM_IMAGES_ROOT / filename
    try:
        path.resolve().relative_to(FORUM_IMAGES_ROOT.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="禁止访问") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="图片不存在")
    return FileResponse(path)


@router.get("/forum/{post_id}")
def forum_detail_page(post_id: int):
    return _serve("forum_detail.html")
