"""只读发布包：仅以当前清单定位文件，校验和发送使用同一份字节。"""

import hashlib
import json
import os
import stat
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from core import config
from core.yearbook_format import STORED, book_files, pictures
from webapp.yearbook.models import YearbookDay, YearbookReplay, YearbookStats

_Id = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
_Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_Account = Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
_Number = Annotated[int, Field(ge=0)]
_MEDIA = "/api/yearbook/2026/media/"
_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif",
            "WEBP": "image/webp", "BMP": "image/bmp"}


class Gate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    year: int
    group_id: _Account
    authors: dict[_Account, _Id]
    people: dict[_Account, _Id] = Field(default_factory=dict)
    active: _Id | None
    manifest_sha256: _Digest | None
    serial: _Number
    min_review: _Number
    pending: str | None
    direct: bool = False

    def matches_source(self) -> bool:
        # 快捷部署从独立回执核验过的传输记录确定来源；显式群号始终优先。
        return self.group_id == config.YEARBOOK_GROUP_ID if config.YEARBOOK_GROUP_ID else self.direct


class Manifest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    format: int
    preview_only: bool = False
    year: int
    group_id: _Account
    revision: _Id
    review: _Number
    cutoff_ms: _Number
    files: dict[str, _Digest]
    clips: dict[_Id, list[_Id]]
    media: dict[_Id, str]


class _Stats(BaseModel):
    revision: _Id
    cutoff_ms: _Number
    items: list[YearbookDay]


class _Message(BaseModel):
    id: _Id
    author: _Id
    ms: _Number
    nickname: str
    avatar: str | None
    break_before: bool
    parts: list[dict]


class _Clip(BaseModel):
    revision: _Id
    id: _Id
    highlights: list[str]
    messages: list[_Message]


def checked_path(path: Path) -> os.stat_result:
    """拒绝链接（包括 Windows 目录联接）和普通文件的硬链接别名。"""
    path = path.absolute()
    def inspect(entry):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("不允许路径别名")
        return info

    for parent in reversed(path.parents):
        inspect(parent)
    info = inspect(path)
    if not stat.S_ISDIR(info.st_mode) and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise ValueError("非法文件类型")
    return info


def read_file(path: Path, digest: str | None = None) -> bytes:
    info = checked_path(path)
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("文件已切换")
        data = stream.read()
    if digest is not None and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("文件校验失败")
    return data


def _unique_fields(pairs: list[tuple]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("控制记录字段重复")
    return fields


def read_gate(root: Path) -> Gate:
    gate = Gate.model_validate(json.loads(read_file(root / "gate.json"), object_pairs_hook=_unique_fields))
    if (gate.year != 2026 or not gate.matches_source() or gate.pending is not None
            or len(gate.authors) != len(set(gate.authors.values()))
            or len(gate.people) != len(set(gate.people.values()))
            or (gate.active is None and (gate.authors or gate.people))
            or (gate.active is None) != (gate.manifest_sha256 is None)):
        raise ValueError("控制记录无效")
    return gate


def _missing():
    return HTTPException(404, "内容不可用")


class Release:
    def __init__(self, root: Path, gate: Gate, user_id: str | None = None):
        if gate.active is None:
            raise _missing()
        self.base, self.gate = root, gate
        self.person = gate.people.get(user_id, "guest") if user_id else "guest"
        self.root = root / "releases" / gate.active
        self.author = gate.authors.get(user_id) if user_id is not None else None
        raw = read_file(self.root / "manifest.json", gate.manifest_sha256)
        info = Manifest.model_validate(json.loads(raw, object_pairs_hook=_unique_fields))
        files = {"stats.json", *(f"clips/{key}.json" for key in info.clips),
                 *(f"media/{key}" for key in info.media)}
        if info.format == 3:
            files.update(book_files(info.files, gate.people.values()))
        elif info.format != 2 or gate.people:
            raise ValueError("发布格式与身份映射不符")
        if (info.revision != gate.active or info.year != gate.year
                or info.group_id != gate.group_id or info.review < gate.min_review
                or files != info.files.keys() or any(key not in info.media for keys in info.clips.values() for key in keys)):
            raise ValueError("发布清单无效")
        self.info = info

    def verify(self):
        current = read_gate(self.base)
        if current.active != self.gate.active:
            raise _missing()
        if current != self.gate:
            raise HTTPException(503, "暂时无法核验")

    def _file(self, name: str) -> bytes:
        if name not in self.info.files:
            raise _missing()
        try:
            return read_file(self.root / name, self.info.files[name])
        except (OSError, ValueError):
            raise _missing() from None

    def json(self, name: str):
        return json.loads(self._file(name), object_pairs_hook=_unique_fields)

    def personal(self) -> dict:
        return self.json(f"people/{self.person}.json")

    def _book_picture(self, asset: str) -> bool:
        if self.info.format != 3:
            return False
        # 索引仅用于定位：必须回读获准的正文，且只能看本人的个人分片。
        locations = (self.json("media-index.json").get(asset, ()) if "media-index.json" in self.info.files
                     else self.info.files)
        scope = {"museum.json", f"people/{self.person}.json", f"usage/{self.person}.json",
                 *(f"chapters/{key}.json" for key in STORED if key not in ("00", "02"))}
        return any(_MEDIA + asset in pictures(self.json(name)) for name in locations
                   if name in scope or name.startswith("entries/"))

    def _days(self) -> list[YearbookDay]:
        data = _Stats.model_validate_json(self._file("stats.json"), strict=True)
        if data.revision != self.info.revision or data.cutoff_ms != self.info.cutoff_ms:
            raise ValueError("统计版次不符")
        for day in data.items:
            if not day.day.startswith("2026-") or date.fromisoformat(day.day).isoformat() != day.day:
                raise ValueError("统计日期无效")
            day.clips = [link for link in day.clips if link.id in self.info.clips]
        return sorted(data.items, key=lambda item: item.day)

    def stats(self, page: int, page_size: int) -> YearbookStats:
        days = self._days()
        start = (page - 1) * page_size
        return YearbookStats(revision=self.info.revision, cutoff_ms=self.info.cutoff_ms,
                             items=days[start:start + page_size], total=len(days), page=page, page_size=page_size)

    def _visible_clips(self) -> set[str]:
        return {link.id for day in self._days() for link in day.clips}

    def replay(self, clip: str) -> YearbookReplay:
        if clip not in self.info.clips or clip not in self._visible_clips():
            raise _missing()
        return self._replay(clip)

    def _replay(self, clip: str) -> YearbookReplay:
        data = _Clip.model_validate_json(self._file(f"clips/{clip}.json"), strict=True)
        ids = {message.id for message in data.messages}
        if data.id != clip or data.revision != self.info.revision or not ids or len(ids) != len(data.messages):
            raise _missing()
        allowed = {_MEDIA + key for key in self.info.clips[clip]}
        messages = []
        for message in data.messages:
            if message.avatar is not None and message.avatar not in allowed:
                raise _missing()
            parts = []
            for part in message.parts:
                kind = part.get("kind")
                if kind not in ("text", "at", "face", "reply", "image", "missing"):
                    continue
                target = part.get("target") if kind == "reply" else None
                if kind == "reply" and target not in ids:
                    continue
                image = kind in ("image", "face")
                media = part.get("media") if image else None
                thumb = part.get("thumb") if image else None
                if (kind == "image" and not media) or any(url is not None and url not in allowed for url in (media, thumb)):
                    raise _missing()
                parts.append(dict(kind=kind, target=target, media=media, thumb=thumb,
                                  text=part.get("text") if kind in ("text", "at", "face") else None,
                                  animated=part.get("animated", False) if image else False))
            if not parts:
                raise _missing()
            messages.append(dict(id=message.id, ms=message.ms, nickname=message.nickname, avatar=message.avatar,
                                 is_me=message.author == self.author, break_before=message.break_before, parts=parts))
        return YearbookReplay.model_validate(dict(revision=data.revision, id=clip, messages=messages,
                                                   highlights=[key for key in data.highlights if key in ids]), strict=True)

    def media(self, asset: str) -> tuple[bytes, str]:
        if asset not in self.info.media:
            raise _missing()
        url = _MEDIA + asset
        # 仅写入媒体表或片段关联表不算可达：必须出现在最终可见消息中。
        visible = self._visible_clips() if self.info.clips else set()
        if not self._book_picture(asset) and not any(message.avatar == url or any(url in (part.thumb, part.media) for part in message.parts)
                   for clip, assets in self.info.clips.items() if clip in visible and asset in assets
                   for message in self._replay(clip).messages):
            raise _missing()
        data = self._file(f"media/{asset}")
        mime = self.info.media[asset]
        try:
            with Image.open(BytesIO(data), formats=list(_FORMATS)) as image:
                if not image.format or _FORMATS.get(image.format) != mime:
                    raise _missing()
        except (OSError, Image.DecompressionBombError):
            raise _missing() from None
        return data, mime
