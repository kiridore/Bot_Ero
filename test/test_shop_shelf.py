"""测试积分商店货架刷新（redeem_shop.logic.weekly_refresh_shop_shelf）。
运行: pytest test/test_shop_shelf.py
"""
import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.db._base import init_schema
from core.db.shop import ShopManager
from plugins.redeem_shop.logic import (
    FIXED_FUNCTION_ITEMS,
    SHOP_ITEMS,
    refresh_shop_items_from_database,
    weekly_refresh_shop_shelf,
)
from plugins.title import TITLE_DEFS, get_lottery_title_ids


class TestShopShelf(unittest.TestCase):
    def setUp(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        init_schema(conn, conn.cursor())
        self.db = SimpleNamespace(shop=ShopManager(conn))
        shelf = patch.dict(SHOP_ITEMS, clear=True)
        shelf.start()
        self.addCleanup(shelf.stop)

    def test_weekly_shelf_and_memory_rebuild(self):
        lottery_ids = set(get_lottery_title_ids())
        for tid in lottery_ids:
            self.assertEqual(TITLE_DEFS[tid]["unlock_type"], "lottery", tid)
        picked = weekly_refresh_shop_shelf(self.db)
        self.assertTrue(picked)
        self.assertTrue(set(picked) <= lottery_ids)
        stock = dict(self.db.shop.all_stock())
        self.assertEqual(set(stock), set(FIXED_FUNCTION_ITEMS) | {f"title_{tid}" for tid in picked})

        SHOP_ITEMS.clear()
        refresh_shop_items_from_database(self.db)
        self.assertEqual({pid: item["initial_stock"] for pid, item in SHOP_ITEMS.items()}, stock)

    def test_yearbook_title_is_redeem_only(self):
        self.assertEqual([tid for tid, item in TITLE_DEFS.items() if item["name"] == "2026"], [506])
        self.assertEqual(TITLE_DEFS[506], {
            "id": 506, "name": "2026", "rarity": "rare",
            "description": "2026年度总结彩蛋", "unlock_type": "redeem",
        })
        self.assertNotIn(506, get_lottery_title_ids())
        weekly_refresh_shop_shelf(self.db)
        self.assertNotIn("title_506", dict(self.db.shop.all_stock()))


if __name__ == "__main__":
    unittest.main()
