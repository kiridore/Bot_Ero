"""合成演练材料与正式制作使用相同的审核、生成、启用代码。"""
import hashlib
import io
import json

from PIL import Image, ImageDraw

from scripts.prepare_yearbook import emit, local
from scripts.yearbook.facts import build_facts
from scripts.yearbook.release import atomic, digest
from scripts.yearbook.workspace import Workspace


def artwork(color, animated=False):
    images = []
    for x in ([45, 108, 170] if animated else [96]):
        im = Image.new("RGB", (220, 144), color)
        draw = ImageDraw.Draw(im)
        draw.ellipse((x-26, 17, x+26, 69), fill="#ffe5a1")
        draw.polygon([(0, 118), (60, 48), (119, 107), (160, 78), (219, 120), (219, 143), (0, 143)], "#254e48")
        images.append(im)
    out = io.BytesIO()
    if animated:
        images[0].save(out, "GIF", save_all=True, append_images=images[1:], duration=240, loop=0)
    else:
        images[0].save(out, "PNG")
    return out.getvalue()


def create_demo(root):
    root = root.resolve()
    plan = root / "input.json"
    atomic(plan, dict(group="100", source="source", year=2026, qq_cache="cache"))
    run = root / "work/runs/demo"
    run.mkdir(parents=True)
    identities = {}
    for uid, name, color in [("55501", "青松", "#8fae9c"), ("55502", "小舟", "#98b8cc"), ("55503", "小埃", "#a68d75")]:
        raw = artwork(color)
        path = f"avatars/{digest(raw)}.png"
        (run / "avatars").mkdir(exist_ok=True)
        (run / path).write_bytes(raw)
        identities[uid] = dict(nickname=name, avatar=path)
    atomic(run / "identity.json", identities)
    t = 1767240000000
    media, parts = [], []
    for i, raw in enumerate([artwork("#82a59a"), artwork("#82a59b"), artwork("#244362", True), None]):
        key = hashlib.md5(raw or b"lost").hexdigest()
        meta = dict(key=key, type="image", quality="missing", first_id=f"m{i+2}", first_ms=t+(i+2)*10000, uses=1)
        if raw:
            path = f"media/{key[:2]}/{key}." + ("gif" if i == 2 else "png")
            (run / path).parent.mkdir(exist_ok=True, parents=True)
            (run / path).write_bytes(raw)
            meta.update(path=path, source="export", width=220, height=144, quality="original", md5=key, bytes=len(raw))
        media.append(meta)
        parts.append(dict(type="image", key=key, subtype="sticker" if i == 2 else "photo"))
    with (run / "media.jsonl").open("w", encoding="utf8") as f:
        for item in media:
            emit(f, item)
    texts = ["先翻开第一页。", "看，天亮了！", "像一张明信片。", "换个颜色呢？", "太阳动起来了。", "这张当时没有保存下来。", "一起散步吧。", "我在。"]
    with (run / "messages.jsonl").open("w", encoding="utf8") as f:
        for i, text in enumerate(texts):
            body = [dict(type="text", text=text)]
            if 2 <= i <= 5:
                body.append(parts[i-2])
            if i in (1, 3):
                body.insert(0, dict(type="reply", id=f"m{i-1}"))
            if i == 6:
                body.extend([dict(type="at", uin="55501"), dict(type="face", id="14", label="[微笑]")])
            emit(f, dict(id=f"m{i}", sender="55503" if i == 7 else ("55501" if i % 2 == 0 else "55502"),
                         ms=t+i*10000, bot=i == 7, break_before=i in (0, 7), parts=body))
    evidence = json.dumps(dict(id="near", timestamp=t+1000, content={"elements": [
        dict(type="text", data={"text": "这条合成样本仅供本机核实。"})]})).encode() + b"\n"
    source = root / "source/chunks"
    source.mkdir(parents=True)
    (source / "c000001.jsonl").write_bytes(evidence)
    (run / "review_ids.txt").write_text("near\n", encoding="ascii")
    with (run / "evidence.jsonl").open("w", encoding="utf8") as f:
        emit(f, dict(id="near", reason="nearby_review", chunk="c000001.jsonl", line=1, sha256=digest(evidence)))
    atomic(run / "audit.json", dict(first=local(t).isoformat(), last=local(t+70000).isoformat(),
                                   kept=8, bot=1, files={}, demo=True))
    atomic(run / "gaps.json", [])
    build_facts(run)
    w = Workspace(plan, run, demo=True)
    try:
        data: list[dict] = [dict(category=c, id=str(i), title=title, text=text, anchors=[anchor])
                for i, (c, title, text, anchor) in enumerate([
                    ("word", "天亮了", "核对词条所用的原始写法。", "m1"),
                    ("word", "天亮了！", "确认是否归入同一词族。", "m1"),
                    ("fun", "早晨的颜色", "核实是否适合点名。", "m2"),
                    ("award", "日出收藏家", "核实提名依据和是否颁发。", "m4"),
                    ("game", "这一天有几位群友发言？", "答案：2 人，不含机器人。", "m1"),
                    ("bot", "一句回应", "核实实际回复及使用语境。", "m7")])]
        data[4].update(day=local(t).date().isoformat(), metric="speakers", answer=2)
        atomic(root / "items.json", {"batch": w.catalog.signature, "items": data})
        w.import_candidates(root / "items.json")
    finally:
        w.close()
    return plan, run
