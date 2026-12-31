"""所有浏览器入口共用社区登录、版本校验和写事务。"""
from contextlib import contextmanager
from typing import Annotated, Iterator

from contextvars import ContextVar

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from core import config
from core.web.auth_deps import get_current_user_id
from webapp.yearbook.preview import validate_root
from webapp.yearbook.release import Release, read_gate


def _unavailable():
    return HTTPException(503, "暂时无法核验")


_preview = ContextVar("book_preview", default=False)


def direct_access() -> bool:
    root = config.YEARBOOK_ROOT
    try:
        if not config.YEARBOOK_DIRECT_ALLOWED or not (root / "gate.json").is_file():
            return False
        validate_root(root)
        gate = read_gate(root)
        return gate.direct and gate.active is not None
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise _unavailable() from None


def _needs_direct(user_id: str):
    return not _preview.get() and not config.YEARBOOK_ONLINE and user_id != config.YEARBOOK_TEST_USER


async def _reader(request: Request, user_id: Annotated[str, Depends(get_current_user_id)]):
    _preview.set(request.app.state.yearbook_preview)
    if _needs_direct(user_id) and not await run_in_threadpool(direct_access):
        raise HTTPException(404, "页面不存在")
    return user_id


Reader = Annotated[str, Depends(_reader)]


@contextmanager
def open_release(user_id: str, *, preview=True) -> Iterator[Release]:
    root = config.YEARBOOK_ROOT
    try:
        validate_root(root)
        gate = read_gate(root)
        # 准入后、实际读取前可能已换回未授权直链的版本。
        if _needs_direct(user_id) and not (gate.direct and config.YEARBOOK_DIRECT_ALLOWED):
            raise HTTPException(404, "页面不存在")
        book = Release(root, gate, user_id)
        if (not preview and book.info.format != 3) or (book.info.preview_only and not _preview.get()):
            raise HTTPException(404, "内容不可用")
        yield book
        book.verify()
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise _unavailable() from None


@contextmanager
def open_edition(user_id: str, revision: str | None = None) -> Iterator[Release]:
    with open_release(user_id, preview=False) as book:
        if revision is not None and book.info.revision != revision:
            raise HTTPException(409, "年报已更新，请重新打开")
        yield book


@contextmanager
def edition_transaction(user_id: str, revision: str):
    from core.db.yearbook import transaction

    # 部署指令同样先取数据库写锁。核验失败必须在 commit 前抛出。
    with transaction() as conn, open_edition(user_id, revision) as book:
        yield book, conn
