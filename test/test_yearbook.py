"""仅使用临时 QQChatExporter 合成导出与缓存，不读取真实聊天或运行配置。"""
import hashlib
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image

from scripts.prepare_yearbook import prepare


def element(kind, **data):
    return {"type": kind, "data": data}


def text(s):
    return element("text", text=s)


def image_bytes(color, size=(5, 4)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def photo(data):
    return element("image", md5=hashlib.md5(data).hexdigest().upper(), size=len(data),
                   width=5, height=4, subType="photo", url="private-link")


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class YearbookTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "result"
        self.plan = self.root / "input.json"
        self.params = dict(source="source", group="123", bot_uid="bot", exclude_uid="private",
                           aliases=["甲乙"], year=2026, qq_cache="cache")
        self.plan.write_text(json.dumps(self.params), encoding="utf-8")
        self.ori = self.root / "cache/Pic/2026-01/Ori"
        self.ori.mkdir(parents=True)
        self.chunks = self.root / "source/chunks"
        self.chunks.mkdir(parents=True)
        self.rows = []
        self.add("bot", text("ok"))
        self.add("alice", text("hello"))

    def add(self, sender, *elements, seconds=None, seq=None, recalled=False):
        i = len(self.rows) + 1
        uin = {"bot": "10001", "alice": "10002", "private": "10003"}[sender]
        ms = 1767196800000 + (i * 300 if seconds is None else seconds) * 1000
        self.rows.append(dict(id=str(i), seq=str(i if seq is None else seq), timestamp=ms,
                              sender=dict(uid=sender, uin=uin, nickname="昵称" if sender == "private" else sender),
                              type="system" if recalled else "text", recalled=recalled, system=recalled,
                              content=dict(elements=elements, text="hidden-preview", html="never-export",
                                           resources=[])))
        return element("reply", referencedMessageId=str(i), messageId=str(i), timestamp=ms // 1000,
                       senderUin=uin, content="hidden-preview")

    def export(self):
        chunks = []
        for i, rows in enumerate((self.rows[:2], self.rows[2:]), 1):
            name = f"c{i:06d}.jsonl"
            data = "".join(json.dumps(row) + "\n" for row in rows).encode()
            (self.chunks / name).write_bytes(data)
            chunks.append(dict(fileName=name, count=len(rows), bytes=len(data),
                               startTsMs=rows[0]["timestamp"], endTsMs=rows[-1]["timestamp"]))
        senders = Counter(r["sender"]["uid"] for r in self.rows if not r["system"])
        stats = dict(totalMessages=len(self.rows), messageTypes=Counter(r["type"] for r in self.rows),
                     senders=[dict(uid=k, messageCount=n) for k, n in senders.items()], resources=dict(byType={}))
        obj = dict(chatInfo=dict(peerUid="123"), statistics=stats, chunked=dict(chunks=chunks))
        (self.chunks.parent / "manifest.json").write_text(json.dumps(obj), encoding="utf-8")

    def test_redaction_precedes_replay_and_covers_whole_export(self):
        pic = photo(image_bytes("blue"))
        self.rows[1]["content"]["elements"] = [pic]
        self.add("alice", text("near"), seconds=840)
        removed = self.add("private", text("not for the yearbook"), pic, seconds=900)
        self.add("alice", text("near"), seconds=960)
        child = self.add("alice", removed, text("reply"))
        self.add("bot", child)
        self.add("alice", element("at", uid="private", uin="0"))
        self.add("alice", text("甲"), text("\u200b 乙"))
        self.add("alice", text("１０００３"))
        self.add("alice", text("昵称"))
        self.add("alice", text("not for the yearbook"))
        self.add("alice", element("forward", messages=[{"name": "secret"}]))
        recalled = self.add("alice", text("withdrawn"), recalled=True)
        self.add("alice", recalled)
        self.add("alice", element("reply", referencedMessageId=None))
        ok = self.add("alice", text("clean!"))
        self.add("bot", ok, element("at", uid="alice", uin="0"))
        self.export()
        audit = prepare(self.plan, self.output)
        clean = read_lines(self.output / "messages.jsonl")
        self.assertEqual([r["id"] for r in clean], ["1", "17", "18"])
        self.assertEqual([r["break_before"] for r in clean], [True, True, False])
        self.assertEqual(clean[-1]["parts"], [{"type": "reply", "id": "17"}, {"type": "at", "uin": "10002"}])
        self.assertEqual(audit["kept"] + sum(audit["removed"].values()), len(self.rows))
        self.assertEqual(audit["removed"]["nearby_review"], 2)
        self.assertFalse((self.output / "media").exists())
        self.assertNotIn("hidden-preview", json.dumps(clean))

    def test_cache_priority_missing_files_and_unseen_sequences(self):
        self.add("private", text("hidden"))
        raw = [image_bytes(c) for c in ("red", "blue", "black", "cyan")]
        keys = [hashlib.md5(b).hexdigest() for b in raw]
        thumb = self.ori.parent / "Thumb"
        thumb.mkdir()
        (self.ori / (keys[0] + ".jpg")).write_bytes(raw[0])
        (self.ori / (keys[1] + ".jpg")).write_bytes(image_bytes("orange"))
        (self.ori / (keys[2] + ".png")).write_bytes(b"bad data")
        for key in keys[:3]:
            (thumb / (key + "_1.jpg")).write_bytes(image_bytes("green", (2, 2)))
        self.add("alice", *map(photo, raw), seq=7)
        self.add("alice", photo(raw[0]), seq=7)
        self.export()
        report = prepare(self.plan, self.output)
        self.assertEqual(report["unseen_seq"], 3)
        self.assertEqual(report["repeated_ordinary_seq"], 1)
        self.assertEqual(report["media"]["image"]["uses"]["original"], 2)
        media = read_lines(self.output / "media.jsonl")
        self.assertEqual([m["quality"] for m in media], ["original", "cache_copy", "thumbnail", "missing"])
        self.assertEqual((self.output / media[0]["path"]).read_bytes(), raw[0])
        self.assertEqual(len(read_lines(self.output / "needs_original.jsonl")), 3)
        with self.assertRaisesRegex(ValueError, "已存在"):
            prepare(self.plan, self.output)

    def test_cache_variants_are_excluded_before_replies_and_recovery(self):
        secret, duplicate, other, good = map(image_bytes, ("red", "blue", "yellow", "white"))
        self.add("private", photo(secret))
        alias = photo(duplicate)
        child = self.add("alice", alias)
        self.add("bot", child)
        other_photo = photo(other)
        other_photo["data"]["filename"] = alias["data"]["md5"] + ".jpg"
        self.add("alice", other_photo)
        alias_key = hashlib.md5(duplicate).hexdigest()
        (self.ori / (alias_key + ".jpg")).write_bytes(secret)
        thumb = self.ori.parent / "Thumb"
        thumb.mkdir()
        (thumb / (alias_key + "_1.png")).write_bytes(image_bytes("pink", (2, 1)))
        safe = photo(good)
        safe["data"]["filename"] = "d" * 32 + ".png"
        (self.ori / safe["data"]["filename"]).write_bytes(good)
        self.add("alice", safe)
        self.export()
        prepare(self.plan, self.output)
        self.assertEqual([r["id"] for r in read_lines(self.output / "messages.jsonl")], ["1", "2", "7"])
        media = read_lines(self.output / "media.jsonl")
        self.assertEqual(len(media), 1)
        self.assertEqual(media[0]["quality"], "original")
        self.assertEqual((self.output / media[0]["path"]).read_bytes(), good)

    def test_exported_resources_are_scoped_and_ranked_before_cache(self):
        self.add("private", text("hidden"))
        folder = self.chunks.parent / "resources/images"
        folder.mkdir(parents=True)
        raw = [image_bytes(c) for c in ("red", "blue", "black", "cyan")]
        photos = [photo(b) for b in raw]
        for i, item in enumerate(photos):
            name = item["data"]["md5"].lower() + "_data.png"
            item["data"]["localPath"] = "images/" + name
            if i < 3:
                (folder / name).write_bytes(raw[i] if i == 0 else image_bytes("pink"))
            if i in (0, 1):
                (self.ori / name).write_bytes(raw[i])
        (folder / "unreferenced.png").write_bytes(raw[3])
        self.add("alice", *photos)
        self.export()
        audit = prepare(self.plan, self.output)
        items = read_lines(self.output / "media.jsonl")
        self.assertEqual([item["quality"] for item in items], ["original", "original", "cache_copy", "missing"])
        self.assertEqual([item["source"] for item in items[:3]], ["export", "qq_cache", "export"])
        self.assertEqual(audit["export_images"], {"declared_paths": 4, "matched_paths": 3})

    def test_exported_variants_and_invalid_paths(self):
        secret = image_bytes("red")
        self.add("private", photo(secret))
        other = photo(image_bytes("blue"))
        key = other["data"]["md5"].lower()
        folder = self.chunks.parent / "resources/files"
        folder.mkdir(parents=True)
        (folder / (key + ".png")).write_bytes(secret)
        other["data"]["localPath"] = "files/" + key + ".png"
        self.add("alice", other)
        self.export()
        prepare(self.plan, self.output)
        self.assertFalse(read_lines(self.output / "media.jsonl"))
        other["data"]["localPath"] = "../" + key + ".png"
        self.export()
        with self.assertRaisesRegex(ValueError, "图片路径"):
            prepare(self.plan, self.root / "other")

    def test_fail_closed(self):
        self.add("private", text("hidden"))
        self.export()
        path = self.chunks / "c000001.jsonl"
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "字节数"):
            prepare(self.plan, self.output)
        self.assertFalse(self.output.exists())
        self.rows[-1]["id"] = "1"
        self.export()
        with self.assertRaisesRegex(ValueError, "ID"):
            prepare(self.plan, self.output)
        self.rows[-1]["id"] = "3"
        self.export()
        self.params["exclude_uid"] = "unknown"
        self.plan.write_text(json.dumps(self.params), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "没有命中"):
            prepare(self.plan, self.output)
        self.assertFalse(self.output.exists())
