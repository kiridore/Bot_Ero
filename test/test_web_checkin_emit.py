"""网页打卡上传时间线回归：网页打卡 emit source=checkin 事件（data.private=True）、
落库 is_private=1、缩略图预生成、dedup_key 与 bot 侧同前缀。
运行: pytest test/test_web_checkin_emit.py
"""
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import test.helper  # noqa: F401  统一桩掉 core.api 全局（导入插件的既有模式）

from core import config as core_config
from core.db._base import init_schema
from core.db.checkin import CheckinManager
from core.db.points import PointsManager
from core.db.shop import ShopManager
from webapp.profile import checkin_service


class _Db:
    """perform_checkin 依赖的三管理器（真实 manager + 临时库）。"""

    def __init__(self, conn):
        self.checkin = CheckinManager(conn)
        self.points = PointsManager(conn)
        self.shop = ShopManager(conn)


class TestWebCheckinEmit(unittest.TestCase):
    def test_web_checkin_emits_private_timeline_event(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        init_schema(conn, conn.cursor())
        db = _Db(conn)
        emitted = []
        thumbs = []
        with TemporaryDirectory() as root, patch.object(core_config, "IMAGE_ROOT", Path(root)), patch.multiple(
            checkin_service,
            DbManager=lambda: db,
            _load_title_helpers=lambda: (None, None),
            emit_event=lambda **kw: emitted.append(kw),
            ensure_thumbnail=thumbs.append,
        ):
            image = Path(root) / "555666" / "webfake0.jpg"
            image.parent.mkdir()
            image.write_bytes(b"fake-jpeg-bytes")
            result = checkin_service.perform_checkin("555666", [image.name])

        self.assertTrue(result["success"])
        # 事件：恰一条、结构对齐 bot 侧
        self.assertEqual(len(emitted), 1)
        ev = emitted[0]
        self.assertEqual(ev["source"], "checkin")
        self.assertEqual(ev["title"], "{id:555666} 完成打卡")
        self.assertEqual(ev["description"], "本周第 1 次")
        self.assertTrue(ev["data"]["private"])
        self.assertEqual(ev["data"]["images"], ["/thumb/555666/webfake0.jpg"])
        self.assertTrue(ev["dedup_key"].startswith("checkin:555666:"))
        self.assertIn(":web-", ev["dedup_key"])
        # 落库：网页打卡标记私聊
        flag = conn.execute(
            "SELECT is_private FROM checkin_records WHERE user_id = ?", ("555666",)
        ).fetchone()
        self.assertIsNotNone(flag)
        self.assertEqual(flag[0], 1)
        # 缩略图：对已存在文件预生成（首屏即可用 /thumb/ URL）
        self.assertEqual(thumbs, [image])


if __name__ == "__main__":
    unittest.main()
