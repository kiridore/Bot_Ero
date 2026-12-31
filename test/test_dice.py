"""测试 DicePlugin 示例。

运行: pytest test/test_dice.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import call, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from plugins.dice import DicePlugin
from test.helper import MockApiWrapper, make_group_message


def _sent_text(plugin) -> str:
    """取插件发出的唯一一条消息的纯文本。"""
    assert len(plugin.api.sent_messages) == 1, "预期只发一条消息"
    return plugin.api.sent_messages[0][1][0]["data"]["text"]


class TestDicePlugin(unittest.TestCase):
    def _roll(self, msg):
        ctx = make_group_message(msg)
        plugin = DicePlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        self.assertTrue(plugin.match("message"), msg)
        plugin.handle()
        return _sent_text(plugin)

    def test_match_rejects_non_roll(self):
        self.assertFalse(DicePlugin(make_group_message("hello")).match("message"))

    def test_roll_bounds_and_output(self):
        for msg, sides, rolls, expected in (
            (".r2d6", 6, [3, 5], ".r2d6\n结果：3 + 5\n总和：8"),
            (".r1d20", 20, [1], ".r1d20\n结果：1\n总和：1"),
            (".r3d6", 6, [1, 3, 6], ".r3d6\n结果：1 + 3 + 6\n总和：10"),
            (".R5D6", 6, [6] * 5, ".r5d6\n结果：6 + 6 + 6 + 6 + 6\n总和：30"),
        ):
            with self.subTest(msg=msg), patch("plugins.dice.random.randint", side_effect=rolls) as draw:
                self.assertEqual(self._roll(msg), expected)
                self.assertEqual(draw.call_args_list, [call(1, sides)] * len(rolls))

    def test_handle_values_in_range_and_sum_matches(self):
        command, result, total = self._roll(".r3d6").splitlines()
        self.assertEqual(command, ".r3d6")
        self.assertTrue(result.startswith("结果："))
        numbers = [int(x) for x in result.removeprefix("结果：").split(" + ")]
        self.assertEqual(len(numbers), 3)
        self.assertTrue(all(1 <= n <= 6 for n in numbers), numbers)
        self.assertEqual(total, f"总和：{sum(numbers)}")

    def test_invalid_dice(self):
        for msg, expected in (
            (".r200d6", "为了防止刷屏，限制为最多100个骰子、1000面"),
            (".r0d6", "骰子数量和面数都必须大于0"),
        ):
            with self.subTest(msg=msg):
                self.assertEqual(self._roll(msg), expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)