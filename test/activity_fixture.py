"""活动测试：每例独立单连接数据库，归档仍写真实文件。"""
import sqlite3
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from core import config, context
from core.db._base import init_schema
from core.db.activity import ActivityManager


def activity_manager(case: unittest.TestCase) -> ActivityManager:
    conn = sqlite3.connect(":memory:")
    case.addCleanup(conn.close)
    init_schema(conn, conn.cursor())
    return ActivityManager(conn)


class ArchiveCase(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = self.stack.enter_context(TemporaryDirectory())
        self.stack.enter_context(patch.object(context, "python_data_path", root))
        self.stack.enter_context(patch.object(config, "ACTIVITY_ROOT", Path(root)))


class ActivityPluginCase(ArchiveCase):
    def setUp(self):
        super().setUp()
        self.db = SimpleNamespace(activity=activity_manager(self))
        self.timeline_events = []
        self.stack.enter_context(patch("plugins.activity.emit_event", lambda **kw: self.timeline_events.append(kw)))

    def _group_announce_texts(self, plugin) -> str:
        return "".join(
            seg["data"]["text"]
            for a, c in plugin.api.api_calls if a == "send_group_msg"
            for seg in c["message"] if seg["type"] == "text"
        )
