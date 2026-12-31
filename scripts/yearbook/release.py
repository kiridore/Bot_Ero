"""仅将获准的展示字段写入不可变版本；控制记录与读者内容分开。"""
import hashlib
import io
import json
import os
import re
import secrets
import tempfile
from pathlib import Path

from PIL import GifImagePlugin, Image, ImageOps, ImageSequence

from scripts.prepare_yearbook import checked, local, require
from scripts.yearbook.review import selection_state

MEDIA = "/api/yearbook/2026/media/"


def opaque():
    return secrets.token_hex(16)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_file(root, name):
    path = root / name
    require(not Path(name).is_absolute() and ".." not in Path(name).parts
            and path.resolve(strict=True) == path.absolute() and path.is_file(), "文件越界或不可用")
    return checked(path)


def load(path):
    return json.loads(path.read_bytes())


def atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def public_image(raw):
    """从像素重建展示文件，不复制注释、EXIF、原图名或外部链接。"""
    frames, delays = [], []
    with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "GIF", "BMP", "WEBP")) as im:
        size = None
        for frame in ImageSequence.Iterator(im):
            require((len(frames) + 1) * im.width * im.height <= 120_000_000, "图片过大，须单独处理")
            delays.append(int(frame.info.get("duration", 100)))
            pixel = ImageOps.exif_transpose(frame).convert("RGBA")
            pixel.info.clear()
            size = size or pixel.size
            require(pixel.size == size, "动图帧尺寸变化")
            frames.append(pixel)
        out = io.BytesIO()
        animated = len(frames) > 1
        if animated:
            # save_all 即使关闭优化也会合并相邻同画面，逐帧写出才能保留原始停留时长和帧位。
            for i, (frame, delay) in enumerate(zip(frames, delays)):
                indexed = frame.convert("P", palette=Image.Palette.ADAPTIVE)
                assert indexed.palette is not None
                transparent = next((n for color, n in indexed.palette.colors.items()
                                    if len(color) == 4 and color[3] == 0), None)
                if i == 0:
                    header, _ = GifImagePlugin.getheader(indexed, info={"loop": im.info.get("loop", 0)})
                    out.writelines(header)
                out.writelines(GifImagePlugin.getdata(indexed, duration=delay, disposal=2,
                                                       transparency=transparent, include_color_table=i > 0))
            out.write(b";")
        else:
            frames[0].save(out, "PNG")
    with Image.open(io.BytesIO(out.getvalue())) as check:
        require(check.size == size and getattr(check, "n_frames", 1) == len(frames), "转换后帧数或尺寸不符")
        for i, frame in enumerate(ImageSequence.Iterator(check)):
            frame.load()
            if animated:
                require(abs(frame.info.get("duration", 0) - delays[i]) < 10, "转换后帧时长不符")
    thumb = io.BytesIO()
    frames[0].thumbnail((480, 480))
    frames[0].save(thumb, "PNG")
    return out.getvalue(), thumb.getvalue(), animated


def part(kind, **data):
    return dict({"kind": kind, "text": None, "target": None,
                 "thumb": None, "media": None, "animated": False}, **data)


def display(text, accounts):
    # 技术字段以外也不能直接送出账号、导出 UID 或原始资源链接。
    require(isinstance(text, str) and not re.search(r"u_[\w-]{12,}|https?://|\bfile:|(?:\d[ .-]?){9,}", text, re.I)
            and not any(uid in text for uid in accounts), "识别到不可直接展示的账号或地址，请复核")
    return text


class Publisher:
    def __init__(self, work, root, group, store):
        self.work, self.root, self.group, self.store = work, root, str(group), store
        self.control = root / "gate.json"
        self.pending = work / "pending.json"
        self.confirmed = work / "confirmed.json"
        self.releases = root / "releases"
        self.index = work / "versions"
        if not self.control.exists():
            require(not self.root.exists() or not any(root.iterdir()), "控制记录缺失，不能恢复旧授权")
            self.write(dict(year=2026, group_id=self.group, authors={},
                            active=None, manifest_sha256=None, serial=0, min_review=0, pending=None))
        gate = self.gate()
        if "authors" not in gate:
            require({"owner", "members", "revoked"} <= gate.keys(), "无法确认旧版控制记录")
            # 旧包面向不同人群，保留中断凭据但不能自动扩大发布范围。
            self.write(gate, active=None, manifest_sha256=None)
        store.before_change = self.stop_if_affected

    def gate(self):
        g = load(safe_file(self.root, "gate.json"))
        require(g["year"] == 2026 and g["group_id"] == self.group, "控制记录与输入群或年份不符")
        return g

    def write(self, g, **changes):
        require(self.root.resolve() == self.root.absolute(), "预览根目录不能是链接")
        with self.store.lock:
            require(g["serial"] == 0 or g == self.gate(), "授权状态已改变，请重新核对")
            record = dict(g, **changes, serial=g["serial"] + 1)
            if not record["active"]:
                record["authors"] = {}
                for key in ("owner", "members", "revoked"):
                    record.pop(key, None)
            atomic(self.control, record)

    def ready(self):
        g = self.gate()
        require(not g["pending"] and not self.pending.exists() and self.store.revision >= g["min_review"],
                "有未完成的撤下或审核修订过旧")
        if self.confirmed.exists():
            last = load(safe_file(self.work, self.confirmed.name))
            require(self.store.revision >= last["revision"] and self.store.change_id == last["id"],
                    "审核库早于已生效的撤下或修订，不能继续")
        return g

    def record(self, version):
        require(isinstance(version, str) and re.fullmatch("[0-9a-f]{32}", version), "无效版本")
        return load(safe_file(self.index, version + ".json"))

    def stop_if_affected(self, affected, revision):
        if getattr(self, "_recovering", False):
            return self.interrupted()["id"]
        g = self.ready()
        action = self.store.change
        active = self.record(g["active"]) if g["active"] else None
        stop = bool(active and
                    ("rules" in affected or not set(affected).isdisjoint(active["dependencies"])))
        token = opaque()
        # 即使没有活动包，也不能通过恢复旧库撤销这次决定。
        atomic(self.pending, dict(id=token, revision=revision, affected=sorted(affected),
                                  action=action, stop=stop))
        if stop:
            try:
                self.write(g, active=None, manifest_sha256=None, pending=token, min_review=revision)
            except OSError:
                if self.gate() == g:
                    self.pending.unlink()
                raise
        return token

    def interrupted(self):
        require(self.pending.exists(), "没有待处理的中断")
        pending = load(safe_file(self.work, self.pending.name))
        gate = self.gate()
        require(gate["pending"] in (None, pending["id"]) and
                self.store.revision in (pending["revision"] - 1, pending["revision"]),
                "中断证据不匹配，保持停用")
        return pending

    def finish(self):
        with self.store.lock:
            if not self.pending.exists():
                require(not self.gate()["pending"], "中断记录丢失，保持停用")
                return
            pending = self.interrupted()
            require(pending["id"] == self.store.change_id and pending["revision"] == self.store.revision,
                    "未完成的审核变更，保持停用")
            atomic(self.confirmed, dict(id=pending["id"], revision=pending["revision"]))
            g = self.gate()
            if g["pending"]:
                self.write(g, pending=None)
            self.pending.unlink()

    def reconcile(self):
        with self.store.lock:
            pending = self.interrupted()
            g = self.gate()
            if pending["stop"] and g["active"]:
                self.write(g, active=None, manifest_sha256=None, pending=pending["id"], min_review=pending["revision"])
            if self.store.change_id != pending["id"]:
                require(self.store.revision + 1 == pending["revision"], "审核修订号冲突")
                action = pending["action"].copy()
                kind = action.pop("kind")
                self._recovering = True
                try:
                    if kind == "withdraw":
                        self.store.withdraw(**action)
                    elif kind == "decide":
                        self.store.decide(**action)
                    elif kind in ("invalidate", "sync"):
                        self.store.invalidate(pending["affected"], resolutions=action.get("resolutions", []))
                    else:
                        raise ValueError("未识别的中断操作")
                finally:
                    self._recovering = False
            self.finish()

    def suspend(self):
        with self.store.lock:
            gate = self.ready()
            require(gate["active"], "当前没有启用的阅读包")
            self.write(gate, active=None, manifest_sha256=None)

    def build(self, workspace, preview=False, *, edition=None) -> dict | str:
        g = self.ready()
        version, review = (edition.folder.name if edition is not None else opaque()), self.store.revision
        with tempfile.TemporaryDirectory(dir=self.root if edition is None else edition.folder) as name:
            stage = Path(name) / "result"
            stage.mkdir()
            stats = load(workspace.run_dir / "stats.json")
            days = {d["day"]: {k: d[k] for k in ("day", "messages", "speakers", "partial", "has_gap")}
                    for d in stats["items"]}
            for day in days.values():
                day["clips"] = []
            public = dict(revision=version, cutoff_ms=stats["cutoff_ms"], items=list(days.values()))
            manifest: dict = dict(format=2, year=2026, group_id=self.group, revision=version, review=review,
                            cutoff_ms=stats["cutoff_ms"], files={}, clips={}, media={})
            authors = {}
            dependencies, media_cache = set(), {}
            preview_media = {}
            approvals = workspace.approved()
            clips = []

            def save(path, data):
                p = stage / path
                p.parent.mkdir(exist_ok=True, parents=True)
                with p.open("xb") as f:
                    f.write(data)
                manifest["files"][path] = digest(data)

            def asset(data, mime):
                key = opaque()
                if preview:
                    preview_media[MEDIA + key] = data
                else:
                    save("media/" + key, data)
                manifest["media"][key] = mime
                return MEDIA + key

            def material(key, raw, avatar=False):
                if key not in media_cache:
                    output, small, animated = public_image(raw)
                    media_cache[key] = (asset(output, "image/gif" if animated else "image/png"),
                                        None if avatar else asset(small, "image/png"), animated)
                url, thumb, animated = media_cache[key]
                assets.add(url.rsplit("/", 1)[1])
                if thumb:
                    assets.add(thumb.rsplit("/", 1)[1])
                return url, thumb, animated

            def nickname(uid):
                return display(workspace.identities[uid]["nickname"], workspace.identities)

            for key in approvals["replay"]:
                if not key.startswith("clip:"):
                    continue
                item = self.store.get(key)
                records = workspace.replay_rows(item)
                if not records:
                    continue
                ids = {r["id"]: opaque() for r in records}
                clip_id, assets, messages = opaque(), set(), []
                if edition is not None:
                    for mid in ids:
                        edition.clips[mid].append(clip_id)
                for row in records:
                    uid = row["sender"]
                    if uid not in authors:
                        authors[uid] = opaque()
                    avatar = None
                    if workspace.identities[uid].get("avatar"):
                        avatar = material("avatar:" + uid, workspace.avatar_bytes(uid), True)[0]
                    parts = []
                    for e in row["parts"]:
                        kind = e["type"]
                        if kind == "reply":
                            if e["id"] in ids:
                                parts.append(part("reply", target=ids[e["id"]]))
                        elif kind == "text":
                            parts.append(part("text", text=display(e["text"], workspace.identities)))
                        elif kind == "face":
                            label = e.get("label") or "[QQ表情 " + str(e["id"]) + "]"
                            parts.append(part("face", text=display(label, workspace.identities)))
                        elif kind == "at":
                            parts.append(part("at", text="@" + nickname(e["uin"])))
                        elif kind in ("image", "market_face"):
                            image = "image:" + e["key"]
                            require(image in item["deps"], "配图不在选定片段内")
                            dependencies.add(image)
                            raw = workspace.image_bytes(image)
                            if raw is None:
                                parts.append(part("missing"))
                            else:
                                url, thumb, animated = material(image, raw)
                                parts.append(part("image", thumb=thumb, media=url, animated=animated))
                        else:
                            raise ValueError("未知消息元素")
                    # 气泡和引用摘要会拼接文字；裁掉配图或引用后必须按最终连续文本检查。
                    visible = "".join("[图片]" if p["kind"] in ("image", "missing") else p["text"]
                                      for p in parts if p["kind"] != "reply")
                    display(visible, workspace.identities)
                    messages.append(dict(id=ids[row["id"]], ms=row["ms"], nickname=nickname(uid),
                                         author=authors[uid], avatar=avatar, parts=parts,
                                         break_before=bool(messages and row["break_before"])))
                clip = dict(revision=version, id=clip_id, messages=messages,
                            highlights=[ids[mid] for mid in item["payload"]["highlights"] if mid in ids])
                start = local(records[0]["ms"])
                day = days[start.date().isoformat()]
                day["clips"].append(dict(id=clip_id, label=f"{start:%H:%M} · {len(messages)} 条对话"))
                save("clips/" + clip_id + ".json", json.dumps(clip, ensure_ascii=False).encode())
                manifest["clips"][clip_id] = sorted(assets)
                dependencies.add(key)
                if preview:
                    for msg in messages:
                        msg.pop("author")
                        msg["is_me"] = False
                    clips.append(clip)
            require(review == self.store.revision and g == self.ready(), "审核或授权已变化，请重新生成")
            if preview:
                return dict(stats=public, clips=clips, media=preview_media,
                            allowed={k: len(v) for k, v in approvals.items()})
            save("stats.json", json.dumps(public, ensure_ascii=False).encode())
            if edition is not None:
                edition.write(stage, manifest, authors, dependencies, save)
                with self.store.lock:
                    require(review == self.store.revision and g == self.ready(), "选材状态有变，请重新核算")
                    edition.finish(stage, manifest, authors, dependencies)
                return version
            atomic(stage / "manifest.json", manifest)
            index = dict(format=2, review=review, dependencies=sorted(dependencies), authors=authors,
                         omitted=workspace.omitted_quotes(dependencies), allowed=approvals,
                         manifest_sha256=digest((stage / "manifest.json").read_bytes()))
            self.releases.mkdir(exist_ok=True)
            require(self.releases.resolve() == self.releases.absolute(), "发布目录越界")
            stage.rename(self.releases / version)
            atomic(self.index / (version + ".json"), index)
        return version

    def selection_matches(self, record, workspace):
        if record.get("omitted") != workspace.omitted_quotes(record["dependencies"]):
            return False
        statuses = self.store.statuses()
        withdrawn = self.store.withdrawn_ids()
        for key in record["dependencies"]:
            state = selection_state(key, statuses.get(key, {}))
            if key in withdrawn or state in ("rejected", "changed"):
                return False
            if not key.startswith("image:") and state != "approved":
                return False
        return True

    def activate(self, version, workspace):
        g = self.ready()
        record = self.record(version)
        require(record["review"] == self.store.revision >= g["min_review"], "审核已变化，请重新生成")
        require(record.get("format") == 2, "旧范围版本不可用，请重新选择并生成")
        folder = self.releases / version
        raw = safe_file(folder, "manifest.json").read_bytes()
        require(digest(raw) == record["manifest_sha256"], "发布清单已变化")
        manifest = json.loads(raw)
        require(manifest["format"] == 2 and manifest["revision"] == version and manifest["group_id"] == self.group
                and manifest["review"] == record["review"], "版本不匹配")
        for name, value in manifest["files"].items():
            require(digest(safe_file(folder, name).read_bytes()) == value, "版本文件损坏")
        require(self.selection_matches(record, workspace), "片段、原话或配图选择已失效")
        with self.store.lock:
            require(self.ready() == g and record["review"] == self.store.revision, "审核或授权已变化")
            self.write(g, active=version, manifest_sha256=digest(raw), authors=record["authors"])
