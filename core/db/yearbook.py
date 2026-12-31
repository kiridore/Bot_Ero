"""年度回顾：读者写入与站外维护共用同一 SQLite 写锁。"""
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager

from core.database_manager import DbManager


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """先拿写锁再核验状态；调用方不另行提交或嵌套连接上下文。"""
    db = DbManager()  # 保持引用，避免 DbManager.__del__ 提前关闭连接。
    with closing(db.conn) as conn, conn:
        conn.row_factory = None  # ActivityManager 初始化时已把连接改为 sqlite3.Row。
        conn.execute("BEGIN IMMEDIATE")
        yield conn
