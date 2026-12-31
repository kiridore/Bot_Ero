"""测试 TRPG 骰子系统 (Sealdice 语法)。

运行: pytest test/test_trpg.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from plugins.trpg_dice.dice import parse
from plugins.trpg_dice import TrpgPlugin
from test.helper import MockApiWrapper, make_group_message


def _sent_text(plugin) -> str:
    assert len(plugin.api.sent_messages) >= 1
    return plugin.api.sent_messages[-1][1][0]["data"]["text"]


class TestDiceParse(unittest.TestCase):
    def test_dice_ranges(self):
        for expr, low, high in (
            ("", 1, 100), ("2d6", 2, 12), ("d20", 1, 20), ("d20+5", 6, 25),
            ("d20-2", -1, 18), ("d%", 1, 100), ("2#d10", 2, 20),
        ):
            with self.subTest(expr=expr):
                value, _ = parse(expr)
                self.assertTrue(low <= value <= high, value)

    def test_invalid_or_coc_only_expressions(self):
        for expr in ("b", "p2", "abc"):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                parse(expr)

    def test_advantage_keywords(self):
        for expr in ("d20优势", "d20劣势"):
            with self.subTest(expr=expr):
                value, detail = parse(expr)
                self.assertTrue(1 <= value <= 20, value)
                self.assertIn("|", detail)

    def test_arithmetic_precedence(self):
        for expr, expected in (("10+5", 15), ("5+3*2", 11), ("(5+3)*2", 16)):
            with self.subTest(expr=expr):
                value, _ = parse(expr)
                self.assertEqual(value, expected)


class TestTrpgPluginMatch(unittest.TestCase):
    def test_dice_commands(self):
        for msg in (".r 2d6", ".r", ".r d20 攻击检定", ".ra 70", ".rc 70", ".rh d20", ".rh"):
            with self.subTest(msg=msg):
                self.assertTrue(TrpgPlugin(make_group_message(msg)).match("message"))

    def test_ignore_old_format_and_unrelated_text(self):
        for msg in (".r3d6", "hello"):
            with self.subTest(msg=msg):
                self.assertFalse(TrpgPlugin(make_group_message(msg)).match("message"))


class TestTrpgPluginHandle(unittest.TestCase):
    @patch("plugins.trpg_dice.dice.random.randint", side_effect=[4, 5])
    def test_handle_r_simple(self, _):
        ctx = make_group_message(".r 2d6")
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        out = _sent_text(plugin)
        self.assertIn("掷出了", out)
        self.assertIn("2d6", out)
        self.assertIn("9", out)

    @patch("plugins.trpg_dice.dice.random.randint", side_effect=[4, 5, 6])
    def test_handle_r_with_reason(self, _):
        ctx = make_group_message(".r 3d6 力量检定")
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        out = _sent_text(plugin)
        self.assertIn("由于", out)
        self.assertIn("力量检定", out)

    @patch("plugins.trpg_dice.dice.random.randint", return_value=13)
    def test_handle_rc_dnd_check(self, _):
        ctx = make_group_message(".rc 15")
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        out = _sent_text(plugin)
        self.assertIn("检定", out)
        self.assertIn("d20+15", out)

    def test_handle_ra_rejected_under_dnd_rule(self):
        ctx = make_group_message(".ra 70")
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        with patch("plugins.trpg_dice.party.current_rule", return_value="dnd5e"):
            plugin.handle()
        self.assertIn("当前规则是 DND 5E", _sent_text(plugin))

    def test_handle_invalid_expr(self):
        ctx = make_group_message(".r abc")
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        out = _sent_text(plugin)
        self.assertTrue("出错" in out or "无效" in out or "无法解析" in out)

    @patch("plugins.trpg_dice.dice.random.randint", return_value=42)
    def test_handle_rh_group_hint(self, _):
        ctx = make_group_message(".rh d100", user_id=1234)
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        # First message: group hint
        out = plugin.api.sent_messages[0][1][0]["data"]["text"]
        self.assertIn("悄悄", out)

    @patch("plugins.trpg_dice.dice.random.randint", return_value=42)
    def test_handle_rh_sends_private(self, _):
        ctx = make_group_message(".rh d100", user_id=1234)
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        plugin.handle()
        # The group hint already consumed send_msg, the private is another
        self.assertGreaterEqual(len(plugin.api.sent_messages), 2)
        # Check we called send_private_msg
        api_calls = [(t, p) for t, p in plugin.api.sent_messages]
        self.assertTrue(any(t == "send_msg" for t, _ in api_calls))



class TestCocRules(unittest.TestCase):
    """COC 7th：检定成功等级与奖惩骰，以及规则切换后的指令门控。"""

    def _plugin(self, msg):
        ctx = make_group_message(msg)
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        return plugin

    def test_check_grades(self):
        from plugins.trpg_dice.rolls import coc_check
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=10):
            roll, grade = coc_check(60)
        self.assertEqual((roll, grade), (10, "极限成功"))
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=25):
            self.assertEqual(coc_check(60)[1], "困难成功")
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=55):
            self.assertEqual(coc_check(60)[1], "常规成功")
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=97):
            self.assertEqual(coc_check(60)[1], "失败")
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=100):
            self.assertEqual(coc_check(60)[1], "大失败")
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=96):
            self.assertEqual(coc_check(40)[1], "大失败")
        with patch("plugins.trpg_dice.rolls.random.randint", return_value=1):
            self.assertEqual(coc_check(60)[1], "大成功")

    def test_check_rejects_out_of_range(self):
        from plugins.trpg_dice.rolls import coc_check
        with self.assertRaises(ValueError):
            coc_check(0)
        with self.assertRaises(ValueError):
            coc_check(200)

    def test_ra_under_coc_rule(self):
        plugin = self._plugin(".ra 70")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        self.assertIn("COC检定", _sent_text(plugin))
        self.assertIn("常规成功", _sent_text(plugin))

    def test_r_c_syntax_under_coc_rule(self):
        plugin = self._plugin(".r c70")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        self.assertIn("COC检定", _sent_text(plugin))

    def test_bonus_and_penalty_dice(self):
        for expr in (".r b2", ".r 1d100b2"):
            plugin = self._plugin(expr)
            with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"):
                plugin.handle()
            self.assertIn("奖励骰", _sent_text(plugin), expr)
        plugin = self._plugin(".r p1")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"):
            plugin.handle()
        self.assertIn("惩罚骰", _sent_text(plugin))

    def test_bonus_dice_refused_under_dnd_rule(self):
        plugin = self._plugin(".r b2")
        with patch("plugins.trpg_dice.party.current_rule", return_value="dnd5e"):
            plugin.handle()
        self.assertIn("当前规则是 DND 5E", _sent_text(plugin))

    def test_ra_skill_name_from_coc_card(self):
        card = {"rules": "coc7th", "id": 3, "user_id": "10000",
                "skills": {"侦查": {"base": 25, "occupation": 20}}}
        plugin = self._plugin(".ra 侦查")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card),                 patch("plugins.trpg_dice.store.update_char") as saved,                 patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        self.assertIn("[技能=45]", _sent_text(plugin))
        self.assertIn("已标记技能成长", _sent_text(plugin))
        self.assertTrue(card["skills"]["侦查"]["check"])
        self.assertEqual(saved.call_count, 1)

    def _coc_card(self, **over):
        card = {"rules": "coc7th", "id": 3, "user_id": "10000",
                "str_score": 60, "con_score": 55, "siz_score": 45, "dex_score": 55,
                "app_score": 60, "int_score": 85, "pow_score": 65, "edu_score": 45,
                "luck": 50, "credit_rating": 40, "skills": {"侦察": {"base": 25}}}
        card.update(over)
        return card

    def test_ra_attribute_name(self):
        card = self._coc_card()
        plugin = self._plugin(".ra 力量")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card),                 patch("plugins.trpg_dice.store.update_char") as saved,                 patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        self.assertIn("[力量=60]", _sent_text(plugin))
        self.assertNotIn("已标记技能成长", _sent_text(plugin))
        self.assertEqual(saved.call_count, 0)      # 属性没有成长标记

    def test_ra_attribute_abbreviations(self):
        for name in ("STR", "str", "Str"):
            card = self._coc_card()
            plugin = self._plugin(f".ra {name}")
            with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                     patch("plugins.trpg_dice.store.get_current", return_value=card),                     patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
                plugin.handle()
            self.assertIn("[力量=60]", _sent_text(plugin), name)

    def test_ra_credit_uses_skill_points(self):
        # 信用评级由技能行的职业点 + 兴趣点决定，资产区字段只是镜像
        card = self._coc_card(credit_rating=0,
                              skills={"信用评级": {"occupation": 40}, "侦察": {"base": 25}})
        plugin = self._plugin(".ra 信用评级")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card),                 patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        self.assertIn("[信用评级=40]", _sent_text(plugin))
        self.assertNotIn("已标记技能成长", _sent_text(plugin))

    def test_ra_luck_and_credit(self):
        for name, expect in (("幸运", "[幸运=50]"), ("信用评级", "[信用评级=40]"), ("信用", "[信用评级=40]")):
            card = self._coc_card()
            plugin = self._plugin(f".ra {name}")
            with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                     patch("plugins.trpg_dice.store.get_current", return_value=card),                     patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
                plugin.handle()
            self.assertIn(expect, _sent_text(plugin), name)

    def test_ra_unknown_attribute_or_skill(self):
        card = self._coc_card()
        plugin = self._plugin(".ra 飞天")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card):
            plugin.handle()
        self.assertIn("没有技能或属性", _sent_text(plugin))

    def test_ra_zero_attribute_reported(self):
        card = self._coc_card(credit_rating=0)
        plugin = self._plugin(".ra 信用评级")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card):
            plugin.handle()
        self.assertIn("无法检定", _sent_text(plugin))

    def test_r_attribute_on_coc_card_points_to_ra(self):
        card = self._coc_card()
        plugin = self._plugin(".r 力量")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card):
            plugin.handle()
        out = _sent_text(plugin)
        self.assertIn(".ra", out)
        self.assertNotIn("=25=", out)          # 不能再吐出 DND 加值

    def test_ra_failure_does_not_mark(self):
        card = {"rules": "coc7th", "id": 3, "user_id": "10000",
                "skills": {"侦查": {"base": 25, "occupation": 20}}}
        plugin = self._plugin(".ra 侦查")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card),                 patch("plugins.trpg_dice.store.update_char") as saved,                 patch("plugins.trpg_dice.rolls.random.randint", return_value=90):
            plugin.handle()
        self.assertNotIn("已标记技能成长", _sent_text(plugin))
        self.assertFalse(card["skills"]["侦查"].get("check"))
        self.assertEqual(saved.call_count, 0)

    def test_ra_unknown_skill_reported(self):
        card = {"rules": "coc7th", "skills": {"侦查": {"base": 25}}}
        plugin = self._plugin(".ra 飞天")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"),                 patch("plugins.trpg_dice.store.get_current", return_value=card):
            plugin.handle()
        self.assertIn("没有技能", _sent_text(plugin))

    def test_rc_refused_under_coc_rule(self):
        plugin = self._plugin(".rc 力量")
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"):
            plugin.handle()
        self.assertIn("COC 7th", _sent_text(plugin))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestCocCheckBonus(unittest.TestCase):
    """COC 检定可以在名字/数值后加整数加值：`.ra 力量+3`、`.ra 侦察-10`、`.r c60+10`。"""

    def _plugin(self, msg):
        ctx = make_group_message(msg)
        plugin = TrpgPlugin(ctx)
        plugin.api = MockApiWrapper(ctx)
        return plugin

    def _card(self, **over):
        card = {"rules": "coc7th", "id": 3, "user_id": "10000",
                "str_score": 60, "con_score": 55, "siz_score": 45, "dex_score": 55,
                "app_score": 60, "int_score": 85, "pow_score": 65, "edu_score": 45,
                "luck": 50, "skills": {"侦察": {"base": 25, "occupation": 10}}}
        card.update(over)
        return card

    def _run(self, msg, card):
        plugin = self._plugin(msg)
        with patch("plugins.trpg_dice.party.current_rule", return_value="coc7th"), \
                patch("plugins.trpg_dice.store.get_current", return_value=card), \
                patch("plugins.trpg_dice.store.update_char"), \
                patch("plugins.trpg_dice.rolls.random.randint", return_value=42):
            plugin.handle()
        return _sent_text(plugin)

    def test_skill_bonus_marks_growth(self):
        card = self._card()
        out = self._run(".ra 侦察+10", card)
        self.assertIn("[技能=35+10=45]", out)
        self.assertIn("已标记技能成长", out)
        self.assertTrue(card["skills"]["侦察"]["check"])

    def test_attribute_bonus_has_no_growth_mark(self):
        card = self._card()
        out = self._run(".ra 力量+3", card)
        self.assertIn("[力量=60+3=63]", out)
        self.assertNotIn("已标记技能成长", out)
        self.assertFalse(card["skills"]["侦察"].get("check"))

    def test_bonus_cannot_drop_below_one(self):
        out = self._run(".ra 侦察-40", self._card())
        self.assertIn("无法检定", out)
        self.assertIn("35-40=-5", out)

    def test_check_modifiers(self):
        for msg, expected in (
            (".ra 力量-20", "[力量=60-20=40]"),
            (".ra 侦察 -10", "[技能=35-10=25]"),
            (".ra 60+3", "[技能=60+3=63]"),
            (".r c60+10", "[技能=60+10=70]"),
            (".rh c60+10", "[技能=60+10=70]"),
        ):
            with self.subTest(msg=msg):
                self.assertIn(expected, self._run(msg, self._card()))

    def test_plain_forms_unchanged(self):
        self.assertIn("[力量=60]", self._run(".ra 力量", self._card()))
        self.assertIn("[技能=35]", self._run(".ra 侦察", self._card()))
        self.assertIn("[技能=60]", self._run(".r c60", self._card()))
