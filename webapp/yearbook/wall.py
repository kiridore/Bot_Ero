"""年度署名墙：公开与本人投影分离；封存、撤下和在线写入共用部署写锁。"""
import base64
import hashlib
import hmac
import logging
import os
import re
import sqlite3
import struct
import time
from contextlib import asynccontextmanager, closing
from io import BytesIO
from pathlib import Path
from secrets import token_hex
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, field_validator

from core import config
from core.database_manager import DbManager
from core.db.yearbook import transaction
from core.yearbook_format import ASSET, MEDIA
from webapp.yearbook.access import Reader, direct_access, edition_transaction, open_edition
from webapp.yearbook.chapters import _check_query, _personal
from webapp.yearbook.edition_models import Revision
from webapp.yearbook.release import Release, checked_path, read_file

_YEAR = 2026
_MAX_IMAGE = 5 * 1024 * 1024
_FILE = re.compile(r"wall-([0-9a-f]{32})\.(?:png|part)")


@asynccontextmanager
async def _lifespan(app):
    try:
        if config.YEARBOOK_ONLINE or direct_access():
            with open_edition("") as book:
                if (book.base / "wall" / str(_YEAR)).exists():
                    # DbManager 会自动建库建表，不能把新建的空表当作旧附件已无引用的依据。
                    checked_path(config.DB_PATH)
                    with closing(sqlite3.connect(config.DB_PATH.as_uri() + "?mode=ro", uri=True)) as check:
                        check.execute("SELECT year, image FROM yearbook_wall LIMIT 0")
                    with transaction() as conn:
                        book.verify()
                        cleanup_orphans(conn, _YEAR, book.base)
    except (HTTPException, OSError, ValueError, sqlite3.Error, RuntimeError):
        logging.getLogger(__name__).warning("无法核实年度留言附件，跳过清理")
    yield


router = APIRouter(prefix="/api/yearbook/2026", lifespan=_lifespan)


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class WallItem(_Strict):
    signature: str
    text: str
    image: str
    is_me: bool


class WallMine(WallItem):
    version: Revision
    offline_consent: bool


class WallPage(_Strict):
    revision: Revision
    page: int
    page_size: int
    total: int
    items: list[WallItem]
    signature: str
    mine: WallMine | None
    sealed: bool


class WallResult(_Strict):
    revision: Revision
    mine: WallMine | None


class WallPut(_Strict):
    revision: Revision
    expected: Revision | Literal[""]
    text: str
    image_action: Literal["keep", "remove", "replace"]
    image_base64: str = ""
    offline_consent: bool = False

    @field_validator("text")
    @classmethod
    def normalize_text(cls, text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not 1 <= len(text) <= 1000 or "\x00" in text:
            raise ValueError("留言须为 1–1,000 字")
        return text


class WallDelete(_Strict):
    revision: Revision
    expected: Revision


def _signature(book: Release, reader: str) -> str:
    name = _personal(book).nickname
    if name:
        return name
    # 不能用可枚举的账号摘要，也不能复用社区登录签名。
    code = hmac.digest(config.AUTH_SALT.encode(), f"yearbook:{_YEAR}:{reader}".encode(), "sha256")
    return "年鉴读者·" + code.hex()[:10].upper()


def _asset(book: Release, key: str) -> str:
    # 留言跨版保留，地址不跨版或跨启用序号复用。
    return hashlib.sha256(f"{book.info.revision}:{book.gate.serial}:{key}".encode()).hexdigest()[:32]


def _image_url(book: Release, key: str | None) -> str:
    return MEDIA + _asset(book, key) if key else ""


def _sanitize(data: str) -> bytes:
    try:
        raw = base64.b64decode(data, validate=True)
        if len(raw) > _MAX_IMAGE:
            raise HTTPException(413, "图片不能超过 5 MiB")
        stream = BytesIO(raw)
        with Image.open(stream, formats=("JPEG", "PNG", "WEBP")) as im:
            if im.width * im.height > 16_000_000:
                raise HTTPException(413, "图片不能超过 1,600 万像素")
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError
            # Pillow 会忽略第一张图后的数据；JPEG 从首个扫描段查结束符，避开 EXIF 内嵌缩略图。
            if im.format == "JPEG" and raw.find(b"\xff\xd9", stream.tell()) != len(raw) - 2:
                raise ValueError
            if im.format == "WEBP" and int.from_bytes(raw[4:8], "little") + 8 != len(raw):
                raise ValueError
            im.verify()
            if im.format == "PNG" and stream.tell() not in (len(raw) - 4, len(raw)):
                raise ValueError
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as im:
            im.load()
            pixels = ImageOps.exif_transpose(im).convert("RGBA")
            pixels.info.clear()
            pixels.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            output = BytesIO()
            pixels.save(output, "PNG")
            return output.getvalue()
    except Image.DecompressionBombError:
        raise HTTPException(413, "图片尺寸过大") from None
    except (ValueError, OSError, EOFError, SyntaxError, struct.error, OverflowError, TypeError, IndexError):
        raise HTTPException(422, "请附一张静态 JPEG、PNG 或 WebP 图片") from None


def _image_path(base: Path, year: int, key: str) -> Path:
    if not ASSET.fullmatch(key):
        raise ValueError("留言图片标识无效")
    return base / "wall" / str(year) / ("wall-" + key + ".png")


def _read_image(base: Path, year: int, key: str, digest: str) -> bytes:
    if not digest:
        raise ValueError("留言图片摘要无效")
    return read_file(_image_path(base, year, key), digest)


def _store_image(base: Path, key: str, data: bytes) -> tuple[Path, str]:
    directory = base
    for part in ("wall", str(_YEAR)):
        directory /= part
        directory.mkdir(mode=0o700, exist_ok=True)
        checked_path(directory)
    target = _image_path(base, _YEAR, key)
    if os.path.lexists(target):
        raise ValueError("留言图片标识冲突")
    tmp = target.with_suffix(".part")
    digest = hashlib.sha256(data).hexdigest()
    stream = tmp.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        read_file(tmp, digest)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target, digest


def _retire_image(base: Path, key: str) -> None:
    # 文件键只为该次上传生成，提交成功前绝不动原图；清理失败留给重启复查。
    try:
        path = _image_path(base, _YEAR, key)
        checked_path(path)
        path.unlink()
    except (OSError, ValueError):
        logging.getLogger(__name__).warning("旧留言附件待复查清理")


def wall_media(book: Release, reader: str, asset: str) -> tuple[bytes, str] | None:
    db = DbManager()
    with closing(db.conn) as conn:
        rows = conn.execute("SELECT image, image_sha256 FROM yearbook_wall WHERE year=? AND image IS NOT NULL",
                            (_YEAR,)).fetchall()
        for key, digest in rows:
            if _asset(book, key) == asset:
                try:
                    data = _read_image(book.base, _YEAR, key, digest)
                except FileNotFoundError:
                    return None
                if conn.execute("SELECT 1 FROM yearbook_wall WHERE year=? AND image=? AND image_sha256=?",
                                (_YEAR, key, digest)).fetchone():
                    return data, "image/png"
    return None


def _sealed(conn: sqlite3.Connection, year: int) -> str | None:
    row = conn.execute("SELECT revision FROM yearbook_seal WHERE year=?", (year,)).fetchone()
    return row[0] if row else None


@router.get("/wall", operation_id="yearbookWall", response_model=WallPage)
def wall(reader: Reader, request: Request, revision: Revision | None = None,
         page: int = Query(1, ge=1), page_size: int = Query(12, ge=1, le=50)):
    _check_query(request, "page", "page_size")
    with open_edition(reader, revision) as book:
        db = DbManager()
        with closing(db.conn) as conn:
            conn.execute("BEGIN")
            sealed = _sealed(conn, _YEAR) is not None
            total = conn.execute("SELECT count(*) FROM yearbook_wall WHERE year=?", (_YEAR,)).fetchone()[0]
            rows = conn.execute("""SELECT signature, text, image, user_id FROM yearbook_wall WHERE year=?
                                  ORDER BY created_at, rowid LIMIT ? OFFSET ?""",
                                (_YEAR, page_size, min(total, (page - 1) * page_size))).fetchall()
            own = conn.execute("""SELECT signature, text, image, version, offline_consent
                                 FROM yearbook_wall WHERE year=? AND user_id=?""", (_YEAR, reader)).fetchone()
        mine = WallMine(signature=own[0], text=own[1], image=_image_url(book, own[2]), is_me=True,
                        version=own[3], offline_consent=bool(own[4])) if own else None
        items = [WallItem(signature=name, text=text, image=_image_url(book, key), is_me=uid == reader)
                 for name, text, key, uid in rows]
        return WallPage(revision=book.info.revision, page=page, page_size=page_size, total=total, items=items,
                        signature=mine.signature if mine else _signature(book, reader), mine=mine, sealed=sealed)


def _check_edit(conn: sqlite3.Connection, reader: str, expected: str):
    if _sealed(conn, _YEAR) is not None:
        raise HTTPException(403, "本年留言已封存")
    row = conn.execute("""SELECT version, signature, image, image_sha256 FROM yearbook_wall
                          WHERE year=? AND user_id=?""", (_YEAR, reader)).fetchone()
    if (row[0] if row else "") != expected:
        raise HTTPException(409, "留言已变更，请重新查看")
    return row


@router.put("/wall/me", operation_id="yearbookPutWall", response_model=WallResult)
def put_wall(reader: Reader, body: WallPut, request: Request):
    if request.query_params:
        raise HTTPException(422, "参数无效")
    if bool(body.image_base64) != (body.image_action == "replace"):
        raise HTTPException(422, "图片操作与内容不符")
    data = None
    if body.image_base64:
        # 未启用、跨版请求不解图；耗时的像素解码在写锁外完成。
        with open_edition(reader, body.revision):
            data = _sanitize(body.image_base64)
    pending = None
    try:
        with edition_transaction(reader, body.revision) as (book, conn):
            row = _check_edit(conn, reader, body.expected)
            name = row[1] if row else _signature(book, reader)
            key = digest = None
            if data:
                key = token_hex(16)
                pending, digest = _store_image(book.base, key, data)
            elif row and body.image_action == "keep":
                key, digest = row[2:]
            version, now = token_hex(16), int(time.time())
            conn.execute("""INSERT INTO yearbook_wall
                            (year, user_id, entry, version, signature, text, image, image_sha256,
                             offline_consent, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                            ON CONFLICT(year,user_id) DO UPDATE SET version=excluded.version, text=excluded.text,
                            image=excluded.image, image_sha256=excluded.image_sha256,
                            offline_consent=excluded.offline_consent, updated_at=excluded.updated_at""",
                         (_YEAR, reader, token_hex(16), version, name, body.text, key, digest,
                          body.offline_consent, now, now))
            mine = WallMine(signature=name, text=body.text, image=_image_url(book, key), is_me=True,
                            version=version, offline_consent=body.offline_consent)
        pending = None
        if row and row[2] and row[2] != key:
            _retire_image(book.base, row[2])
        return WallResult(revision=body.revision, mine=mine)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


@router.delete("/wall/me", operation_id="yearbookDeleteWall", response_model=WallResult)
def delete_wall(reader: Reader, body: WallDelete, request: Request):
    if request.query_params:
        raise HTTPException(422, "参数无效")
    with edition_transaction(reader, body.revision) as (book, conn):
        row = _check_edit(conn, reader, body.expected)
        conn.execute("DELETE FROM yearbook_wall WHERE year=? AND user_id=?", (_YEAR, reader))
    if row[2]:
        _retire_image(book.base, row[2])
    return WallResult(revision=body.revision, mine=None)


# 以下操作由部署命令在同一 BEGIN IMMEDIATE 内调用，不自行提交。
def seal(conn: sqlite3.Connection, year: int) -> str:
    conn.execute("INSERT INTO yearbook_seal(year, sealed_at, revision) VALUES (?,?,?) ON CONFLICT(year) DO NOTHING",
                 (year, int(time.time()), token_hex(16)))
    revision = _sealed(conn, year)
    if not revision:
        raise ValueError("无法核实封存修订")
    return revision


def remove_entry(conn: sqlite3.Connection, year: int, entry: str, expected: str) -> None:
    if conn.execute("DELETE FROM yearbook_wall WHERE year=? AND entry=? AND version=?",
                    (year, entry, expected)).rowcount != 1:
        raise ValueError("留言已变更，请重新核对")
    conn.execute("UPDATE yearbook_seal SET revision=? WHERE year=?", (token_hex(16), year))


def snapshot(conn: sqlite3.Connection, year: int, base: Path) -> dict:
    revision = _sealed(conn, year)
    if not revision:
        raise ValueError("留言尚未封存")
    items = []
    rows = conn.execute("""SELECT signature, text, image, image_sha256 FROM yearbook_wall
                           WHERE year=? AND offline_consent=1 ORDER BY created_at, rowid""", (year,))
    for name, text, key, digest in rows:
        data = _read_image(base, year, key, digest) if key else b""
        items.append(dict(signature=name, text=text, image_base64=base64.b64encode(data).decode("ascii")))
    return dict(year=year, revision=revision, items=items)


def cleanup_orphans(conn: sqlite3.Connection, year: int, base: Path) -> None:
    """仅在重启持写锁时，清理中断所留的临时件和不再被引用的旧图。"""
    if not conn.in_transaction:
        raise ValueError("清理前需取得写锁")
    directory = base / "wall" / str(year)
    if not directory.exists():
        return
    checked_path(directory)
    keys = {row[0] for row in conn.execute("SELECT image FROM yearbook_wall WHERE year=? AND image IS NOT NULL",
                                          (year,))}
    for key in keys:
        checked_path(_image_path(base, year, key))
    orphans = []
    for path in directory.iterdir():
        match = _FILE.fullmatch(path.name)
        if match and match[1] not in keys:
            checked_path(path)
            if not path.is_file():
                raise ValueError("留言图片目录异常")
            orphans.append(path)
    for path in orphans:
        path.unlink()
