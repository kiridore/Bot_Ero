"""制作器与浏览器服务共用的正式版文件边界；不读取站点配置。"""
import re
from typing import Literal

LEGACY_PROLOGUE = "chapters/01.json"
COMMON = ("00", "02", "A01", "A02", "A03", "A04", "A07", "A08", "A10", "A11")
REPORT = tuple(f"B{i:02d}" for i in range(1, 15))
BOT = ("C01", "C02", "C03", "C04", "C05")
SCORE_SHEET = "questions/score.png"
ChallengeKind = Literal["D00", "D01", "D02", "D03", "D04", "D05"]
SCORE_NAMES: dict[ChallengeKind, str] = {"D01": "猜发言者", "D02": "猜后续", "D03": "猜月份", "D04": "猜表情包", "D05": "个人挑战"}
SCORE_TITLES = ("记忆收藏家", "时光拾贝人", "岁月漫游者")
# 成绩底图下接 8 个 100px 字条和一行 200px 数字字模；站点不依赖中文字库。
SCORE_HEIGHT = 1350 + (len(SCORE_NAMES) + len(SCORE_TITLES)) * 100 + 200
PAGES = COMMON + REPORT + BOT + ("D00", "E01", "E02", "T07")
STORED = COMMON + BOT + ("E01",)
TEMPLATES = ("精装年鉴", "纪念票根", "万家灯火")
EXPORT = "/api/yearbook/2026/exports/"
MEDIA = "/api/yearbook/2026/media/"
ASSET = re.compile(r"[0-9a-f]{32}")
_EXTRA = re.compile(r"(?:entries/[0-9a-f]{32}\.json|(?:exports|questions/media)/[0-9a-f]{32})")


def book_files(files, people):
    required = {SCORE_SHEET, "book.json", "images.json", "museum.json", "questions/public.json", "souvenirs/public.json"}
    required.update(f"chapters/{key}.json" for key in STORED)
    for person in (*people, "guest"):
        required.update(f"{folder}/{person}.json" for folder in ("people", "usage", "questions", "souvenirs"))
    required.update(name for name in files if name == LEGACY_PROLOGUE or _EXTRA.fullmatch(name))
    if "media-index.json" in files:
        required.add("media-index.json")
    return required


def pictures(data):
    """只认最终正文的展示位置，不把物料清单、注释、题库当作图片授权。"""
    if isinstance(data, list):
        for row in data:
            yield from pictures(row)
    elif isinstance(data, dict):
        for key in ("avatar", "image", "thumb"):
            value = data.get(key)
            if isinstance(value, str) and value.startswith(MEDIA):
                yield value
        for key in ("blocks", "items", "pages"):
            if key in data:
                yield from pictures(data[key])
