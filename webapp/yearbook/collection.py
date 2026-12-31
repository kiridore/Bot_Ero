"""群体收藏册独立发行。仅供站外维护命令和已登录的纪念品出口调用。"""
import json
import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from typing import Annotated, Literal

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from core.database_manager import DbManager
from core.yearbook_format import ASSET
from webapp.yearbook.edition_models import Revision
from webapp.yearbook.release import Release, checked_path, read_file, read_gate, _unique_fields

_FILES = {
    'book.pdf': ('群体收藏版 · 精装 PDF', 'application/pdf', b'%PDF-'),
    'book.html': ('群体收藏版 · 互动 HTML', 'text/html', b'<!doctype html>'),
}
_CONTROL = 'collections/active-2026.json'
_CHUNK = 1024 * 1024
_Digest = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]


class _Manifest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    format: Literal[1]
    year: Literal[2026]
    build: Revision
    revision: Revision
    cutoff_ms: int
    seal: Revision
    snapshot_sha256: _Digest
    files: dict[str, _Digest]


class _Active(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    collection: Revision
    manifest_sha256: _Digest
    revision: Revision
    serial: int
    seal: Revision
    keys: dict[str, Revision]
    revised: bool


def _control(base: Path) -> _Active | None:
    path = base / _CONTROL
    if not os.path.lexists(path):
        return None
    active = _Active.model_validate(json.loads(read_file(path), object_pairs_hook=_unique_fields))
    if active.keys.keys() != _FILES.keys() or len(set(active.keys.values())) != len(_FILES):
        raise ValueError('收藏发行记录无效')
    return active


def _manifest(book: Release, key: str, active: _Active | None = None) -> tuple[_Manifest, str]:
    folder = book.base / 'collections' / key
    raw = read_file(folder / 'manifest.json', active.manifest_sha256 if active else None)
    manifest = _Manifest.model_validate(json.loads(raw, object_pairs_hook=_unique_fields))
    checksum = sha256(raw).hexdigest()
    if (book.info.format != 3 or book.info.preview_only or book.info.review != book.gate.min_review
            or checksum[:32] != key or manifest.revision != book.info.revision
            or manifest.cutoff_ms != book.info.cutoff_ms or manifest.files.keys() != _FILES.keys()
            or (active and manifest.seal != active.seal)
            or {p.name for p in folder.iterdir()} != {'manifest.json', *_FILES}):
        raise ValueError('收藏清单与已启用来源不符')
    return manifest, checksum


def _chunks(path: Path):
    info = checked_path(path)
    with path.open('rb') as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError('收藏文件已切换')
        while data := stream.read(_CHUNK):
            yield data


def _inspect(path: Path, digest: str) -> tuple[int, list[bytes]]:
    # 先核对完整摘要，再逐块核对实际发送的字节；不把整本收藏册驻留在内存。
    hashes, total, size = [], sha256(), 0
    for data in _chunks(path):
        if not size and not data.startswith(_FILES[path.name][2]):
            raise ValueError('收藏文件类型错误')
        size += len(data)
        total.update(data)
        hashes.append(sha256(data).digest())
    if not size or total.hexdigest() != digest:
        raise ValueError('收藏文件校验失败')
    return size, hashes


def publish(base: Path, conn: sqlite3.Connection, revision: str, collection_id: str) -> None:
    """调用方已取得部署写锁；生成、传输或封存本身均不修改发行记录。"""
    from scripts.yearbook.catalog import fingerprint
    from scripts.yearbook.release import atomic
    from webapp.yearbook.wall import snapshot

    if not conn.in_transaction or not ASSET.fullmatch(collection_id):
        raise ValueError('需要部署写锁和有效收藏编号')
    gate = read_gate(base)
    if gate.active != revision:
        raise ValueError('来源版次已失效')
    book = Release(base, gate)
    manifest, digest = _manifest(book, collection_id)
    wall = snapshot(conn, 2026, base)
    if wall['revision'] != manifest.seal or fingerprint(wall) != manifest.snapshot_sha256:
        raise ValueError('封存修订或授权内容已改变')
    for name, expected in manifest.files.items():
        _inspect(base / 'collections' / collection_id / name, expected)
    active = _Active(collection=collection_id, manifest_sha256=digest, revision=revision,
                     serial=gate.serial, seal=manifest.seal, keys={name: token_hex(16) for name in _FILES},
                     revised=_control(base) is not None)
    book.verify()
    atomic(base / _CONTROL, active.model_dump())


def _current(book: Release, active: _Active) -> bool:
    if book.info.revision != active.revision or book.gate.serial != active.serial:
        return False
    try:
        db = DbManager()
        with closing(db.conn) as conn:
            row = conn.execute('SELECT revision FROM yearbook_seal WHERE year=?', (2026,)).fetchone()
    except sqlite3.Error:
        raise HTTPException(503, '暂时无法核验') from None
    # 等待数据库锁期间可能停供或切版，必须在等待后复核。
    book.verify()
    return bool(row and row[0] == active.seal and _control(book.base) == active)


def publication(book: Release) -> tuple[str, _Active | None]:
    active = _control(book.base)
    if not active:
        return '', None
    if not _current(book, active):
        return '群体收藏版已暂停下载，请留意新版通知。已保存的文件无法远程收回。', None
    status = '群体收藏修订版已发布，请重新下载' if active.revised else '群体收藏版已发布'
    return f'{status}。已保存的文件无法远程收回。', active


def available(book: Release) -> tuple[str, list[dict]]:
    notice, active = publication(book)
    if not active:
        return notice, []
    _manifest(book, active.collection, active)
    return notice, [dict(key=active.keys[name], label=label, mime=mime) for name, (label, mime, _) in _FILES.items()]


def download(book: Release, asset: str) -> Response | None:
    active = _control(book.base)
    if not active or asset not in active.keys.values() or not _current(book, active):
        return None
    manifest, _ = _manifest(book, active.collection, active)
    name = next(n for n, key in active.keys.items() if key == asset)
    path = book.base / 'collections' / active.collection / name
    digest = manifest.files[name]
    size, hashes = _inspect(path, digest)
    if not _current(book, active):
        return None

    def stream():
        try:
            for data, expected in zip(_chunks(path), hashes, strict=True):
                if sha256(data).digest() != expected or not _current(book, active):
                    return
                yield data
        except (HTTPException, OSError, ValueError):
            # 响应头已发；中止传输，由客户端按长度与摘要拒收残件。
            return

    return StreamingResponse(stream(), media_type=_FILES[name][1], headers={
        'Content-Length': str(size), 'Content-Disposition': f'attachment; filename="yearbook-2026{path.suffix}"',
        'X-Content-Type-Options': 'nosniff', 'X-Yearbook-Revision': book.info.revision,
        'X-Content-SHA256': digest, 'Cache-Control': 'private, no-store',
        'Content-Security-Policy': "sandbox; default-src 'none'",
    })
