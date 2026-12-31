"""社区登录后逐请求核验启用版，不缓存控制记录。"""

from contextlib import contextmanager
from typing import Iterator

from fastapi import HTTPException

from core import config
from webapp.yearbook.release import Release, read_gate


def _unavailable():
    return HTTPException(503, "暂时无法核验")


@contextmanager
def open_release(user_id: str) -> Iterator[Release]:
    root = config.YEARBOOK_ROOT
    if root is None:
        raise _unavailable()
    try:
        gate = read_gate(root)
        yield Release(root, gate, user_id)
        # 读文件期间可能停供后又恢复同版，仍须拒绝跨修订的结果。
        current = read_gate(root)
        if current.active != gate.active:
            raise HTTPException(404, "内容不可用")
        if current != gate:
            raise _unavailable()
    except (OSError, ValueError, TypeError, RecursionError):
        raise _unavailable() from None
