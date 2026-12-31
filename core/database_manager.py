from datetime import datetime, timedelta
import sqlite3

from core.db._base import init_schema
from core.db.checkin import CheckinManager
from core.db.points import PointsManager
from core.db.shop import ShopManager
from core.db.lottery import LotteryManager
from core.db.titles import TitlesManager
from core.db.alarm import AlarmManager
from core.db.immortal import ImmortalManager
from core.db.quest import QuestManager
from core.db.activity import ActivityManager
from core.db.guestbook import GuestbookManager
from core.db.redeem import RedeemManager
from core.db.timeline import TimelineManager
from core.db.forum import ForumManager
from core.db.tools import ToolsManager
from core.db.weekly import WeeklyReportManager
from core.db.who_is_spy import WhoIsSpyManager
from core.db.news import NewsManager


class DbManager:
    def __init__(self):
        from core.config import DB_PATH

        self.conn = sqlite3.connect(str(DB_PATH))
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.cur = self.conn.cursor()
        try:
            init_schema(self.conn, self.cur)
        except BaseException:
            # 关闭连接回滚未完成的迁移，避免 __del__ 提交部分表。
            self.conn.close()
            raise

        self.checkin = CheckinManager(self.conn)
        self.points = PointsManager(self.conn)
        self.shop = ShopManager(self.conn)
        self.lottery = LotteryManager(self.conn)
        self.titles = TitlesManager(self.conn)
        self.alarm = AlarmManager(self.conn)
        self.immortal = ImmortalManager(self.conn)
        self.quest = QuestManager(self.conn)
        self.activity = ActivityManager(self.conn)
        self.guestbook = GuestbookManager(self.conn)
        self.redeem = RedeemManager(self.conn)
        self.timeline = TimelineManager(self.conn)
        self.forum = ForumManager(self.conn)
        self.tools = ToolsManager(self.conn)
        self.weekly = WeeklyReportManager(self.conn)
        self.who_is_spy = WhoIsSpyManager(self.conn)
        self.news = NewsManager(self.conn)

    def __del__(self):
        try:
            self.conn.commit()
            self.conn.close()
        except sqlite3.Error:
            pass
