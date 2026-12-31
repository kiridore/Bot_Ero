"""AC-04：合成含图导出和 QQ 缓存，走实际恢复路径，不读已有批次。"""
import hashlib
import io
import json
import os
import unittest
from collections import Counter

from PIL import Image

from scripts.prepare_yearbook import prepare
from scripts.yearbook.facts import build_facts, ordered_media
from scripts.yearbook.media import inspect_image
from test import test_yearbook as fixture


def digest(data):
    return hashlib.md5(data).hexdigest()


def animation():
    out = io.BytesIO()
    first, second = (Image.new("RGB", (5, 4), c) for c in ("red", "blue"))
    first.save(out, "GIF", save_all=True, append_images=[second], duration=[100, 150])
    return out.getvalue()


class MediaTest(unittest.TestCase):
    def setUp(self):
        self.src = fixture.YearbookTest()
        self.src.setUp()
        self.addCleanup(self.src.doCleanups)
        self.src.add("private", fixture.text("不进索引"))
        self.run_dir = self.src.output
        self.export = self.src.chunks.parent / "resources" / "images"
        self.export.mkdir(parents=True)
        self.thumb = self.src.ori.parent / "Thumb"
        self.thumb.mkdir()

    def declared(self, original, data):
        name = digest(original) + ".png"
        (self.export / name).write_bytes(data)
        part = fixture.photo(original)
        part["data"]["localPath"] = "images/" + name
        return part

    def prepare(self):
        self.src.export()
        return prepare(self.src.plan, self.run_dir)

    def results(self, selected=()):
        names = [self.run_dir / name for name in ("messages.jsonl", "media.jsonl", "audit.json")]
        before = [path.read_bytes() for path in names]
        stats = build_facts(self.run_dir, selected=selected)
        self.assertEqual(before, [path.read_bytes() for path in names])
        rows = fixture.read_lines(self.run_dir / "priority.jsonl")
        self.assertEqual(len(rows), len({r["key"] for r in rows}))
        return stats, {r["key"]: r for r in rows}

    def test_priority_union_and_explicit_promotion(self):
        images = Counter(dict(low=4, sticker=1, featured=1, frequent=5, chosen=1, ordinary=1))
        market = Counter(dict(shop=1))
        first = dict(low=False, sticker=True, shop=False, featured=True, frequent=False,
                     chosen=True, ordinary=False)
        self.assertEqual(ordered_media(images, market, first),
                         ["frequent", "sticker", "shop", "featured", "chosen", "low", "ordinary"])
        self.assertEqual(ordered_media(images, market, ["ordinary", "ordinary", "unknown"])[:3],
                         ["frequent", "ordinary", "shop"])

    def test_priority_from_source_parts_anchors_and_new_selection(self):
        raw = list(map(fixture.image_bytes, ("gold", "blue", "gray", "green", "red")))
        ordinary, high, sticker, chosen, anchor = [fixture.photo(b) for b in raw]
        sticker["data"]["subType"] = "sticker"
        self.src.add("alice", fixture.text("开头"))
        self.src.add("alice", fixture.text("上文"))  # 最长可证安静的首对锚点不含普通图
        self.src.add("alice", ordinary, *([high] * 5), sticker, chosen)
        self.src.add("alice", fixture.text("一条足够长的合成纪录样本"), anchor)
        self.src.add("alice", fixture.text("尾声"))
        self.prepare()
        keys = list(map(digest, raw))
        _, rows = self.results(selected=[keys[3]])
        self.assertEqual(list(rows), [keys[1], keys[2], keys[3], keys[4], keys[0]])
        self.assertEqual([r["priority"] for r in rows.values()], [True] * 4 + [False])
        self.assertEqual(rows[keys[1]]["uses"], 5)

    def test_five_qualities_sources_identity_counts_and_variants(self):
        one, two, three, four, five = map(fixture.image_bytes, ("red", "blue", "cyan", "pink", "purple"))
        variant = fixture.image_bytes("red", (2, 2))
        first = self.declared(one, one)
        second = self.declared(two, fixture.image_bytes("black", (1, 1)))
        third = self.declared(three, fixture.image_bytes("green"))
        for raw in (one, two):
            (self.src.ori / (digest(raw) + ".png")).write_bytes(raw)
        (self.src.ori / (digest(three) + ".png")).write_bytes(fixture.image_bytes("orange"))
        (self.thumb / (digest(four) + "_1.png")).write_bytes(variant)
        shop = self.src.root / "cache/Emoji/marketface/pack"
        shop.mkdir(parents=True)
        shop_id = "cd" * 16
        (shop / (shop_id + ".suf")).write_bytes(fixture.image_bytes("yellow"))
        self.src.add("alice", first, second, third, fixture.photo(four), fixture.photo(five),
                     fixture.element("market_face", emojiId=shop_id))
        self.src.add("alice", first)
        self.prepare()
        stats, rows = self.results()
        original, upgraded, copy, thumb, missing = [rows[digest(raw)] for raw in (one, two, three, four, five)]
        self.assertEqual([r["quality"] for r in (original, upgraded, copy, thumb, missing, rows[shop_id])],
                         ["original", "original", "cache_copy", "thumbnail", "missing", "market_preview"])
        self.assertEqual([r["source"] for r in (original, upgraded, copy, thumb)],
                         ["export", "qq_cache", "export", "qq_cache"])
        self.assertTrue(rows[shop_id]["priority"])
        self.assertEqual(original["sha256"], hashlib.sha256(one).hexdigest())
        self.assertEqual(copy["sha256"], hashlib.sha256(fixture.image_bytes("green")).hexdigest())
        self.assertEqual(thumb["similar"], [digest(one)])
        self.assertEqual(original["similar"], [digest(four)])
        self.assertNotEqual(thumb["sha256"], original["sha256"])
        self.assertEqual(stats["media"]["image"]["keys"]["original"], 2)
        self.assertEqual(stats["media"]["image"]["uses"]["original"], 3)
        self.assertEqual(stats["media"]["market_face"]["keys"], {"market_preview": 1})

    def test_gif_preserves_repeated_frames(self):
        from scripts.yearbook.release import public_image
        gif = animation()
        first = gif.index(b"!\xf9\x04")
        second = gif.index(b"!\xf9\x04", first + 1)
        raw = gif[:second] + gif[first:]
        clean, _, moving = public_image(raw)
        self.assertTrue(moving)
        with Image.open(io.BytesIO(clean)) as im:
            self.assertEqual(im.n_frames, 3)
            for i, delay in enumerate([100, 100, 150]):
                im.seek(i)
                self.assertEqual(im.info["duration"], delay)
                self.assertEqual(im.convert("RGB").getpixel((0, 0)), (255, 0, 0) if i < 2 else (0, 0, 255))

    def test_gif_trailer_on_a_block_boundary_and_trailing_bytes(self):
        from scripts.yearbook.release import public_image
        gif = animation()
        attached = gif + b"do-not-export-extra-bytes"
        self.assertEqual(inspect_image(attached)["frames"], 2)
        display, thumb, moving = public_image(attached)
        self.assertTrue(moving)
        self.assertNotIn(b"do-not-export-extra-bytes", display + thumb)
        for broken in (gif[:-1], gif[:-4] + b";", gif[:-2] + b"\x05;"):
            with self.assertRaises(ValueError):
                inspect_image(broken)

    def test_bad_second_frame_never_recovers_as_historical_missing(self):
        good = animation()
        broken = good[:-9] + b";"
        with Image.open(io.BytesIO(broken)) as im:
            im.load()  # 首帧正常，旧校验无法判坏
        with self.assertRaises(ValueError):
            inspect_image(broken)
        self.src.add("alice", self.declared(good, good), self.declared(broken, broken))
        audit = self.prepare()
        self.assertEqual(audit["media"]["candidate_issues"]["invalid_or_unreadable"], 1)
        _, rows = self.results()
        self.assertEqual(rows[digest(good)]["frames"], 2)
        self.assertTrue(rows[digest(broken)]["unsafe"])
        self.assertNotIn("path", rows[digest(broken)])

    def test_file_or_index_tampering_fails_closed(self):
        raw = fixture.image_bytes("blue")
        self.src.add("alice", self.declared(raw, raw))
        self.prepare()
        path = self.run_dir / "media.jsonl"
        item, = fixture.read_lines(path)
        for field, value in (("path", "../outside.png"), ("path", "https://invalid.test/image"),
                             ("source", "remote"), ("quality", "cache_copy"), ("width", 1),
                             ("uses", 4), ("first_id", "missing")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                path.write_text(json.dumps({**item, field: value}) + "\n", encoding="utf-8")
                build_facts(self.run_dir)
        path.write_text(json.dumps(item) + "\n", encoding="utf-8")
        (self.run_dir / item["path"]).write_bytes(fixture.image_bytes("purple"))
        with self.assertRaisesRegex(ValueError, "字节"):
            build_facts(self.run_dir)
        self.assertFalse((self.run_dir / "priority.jsonl").exists())

    def test_out_of_scope_cache_link_rejected(self):
        raw = fixture.image_bytes("gold")
        self.src.add("alice", fixture.photo(raw))
        outside = self.src.root / "outside.png"
        outside.write_bytes(raw)
        os.link(outside, self.src.ori / (digest(raw) + ".png"))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse(self.run_dir.exists())
