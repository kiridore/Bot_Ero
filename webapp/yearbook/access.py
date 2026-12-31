"""所有浏览器入口共用社区登录、版本校验和写事务。"""
from contextlib import contextmanager
from typing import Annotated, Iterator

from contextvars import ContextVar

from fastapi import Depends, HTTPException, Request

from core import config
from core.web.auth_deps import get_current_user_id
from webapp.yearbook.preview import validate_root
from webapp.yearbook.release import Release, read_gate


def _unavailable():
    return HTTPException(503, "暂时无法核验")


_preview = ContextVar("book_preview", default=False)


async def _reader(request: Request, user_id: Annotated[str, Depends(get_current_user_id)]):
    if (not request.app.state.yearbook_preview and not config.YEARBOOK_ONLINE
            and user_id != config.YEARBOOK_TEST_USER):
        raise HTTPException(404, "页面不存在")
    _preview.set(request.app.state.yearbook_preview)
    return user_id


Reader = Annotated[str, Depends(_reader)]


@contextmanager
def open_release(user_id: str, *, preview=True) -> Iterator[Release]:
    root = config.YEARBOOK_ROOT
    if root is None or not config.YEARBOOK_GROUP_ID:
        raise _unavailable()
    try:
        validate_root(root)
        gate = read_gate(root)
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
