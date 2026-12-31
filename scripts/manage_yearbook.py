"""部署主机的 2026 年报维护命令。只读独立复核过的正式包，不启动 Web 服务。"""
import argparse
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException
from pydantic import TypeAdapter

from core import config
from core.db.yearbook import transaction
from core.yearbook_format import ASSET, MEDIA, pictures
from scripts.yearbook.release import atomic
from webapp.yearbook.edition_models import ChapterContent, Item
from webapp.yearbook.preview import validate_root
from webapp.yearbook.release import Gate, Release, _unique_fields, checked_path, read_file, read_gate

YEAR = 2026


class Refused(Exception):
    """仅包含可打印给操作员的安全提示。"""


def _require(ok, reason):
    if not ok:
        raise Refused(reason)


def _state(root: Path, expected: int | None, stage: Path | None = None, *, initial: Gate | None = None) -> Gate:
    validate_root(root)
    path = root / 'gate.json'
    if not os.path.lexists(path):
        # 丢失控制记录不能被当作首次部署，尤其不能重置审核下限。
        _require(not any(p != stage for p in root.iterdir()), '非空目录缺少控制记录，禁止初始化')
        group = initial.group_id if initial else config.YEARBOOK_GROUP_ID
        _require(group, '尚未安装年报，请先部署或配置来源群')
        gate = Gate(year=YEAR, group_id=group, direct=initial is not None, serial=0, pending=None,
                    min_review=0, active=None, manifest_sha256=None, authors={}, people={})
    else:
        gate = Gate.model_validate(json.loads(read_file(path), object_pairs_hook=_unique_fields))
        _require('people' in gate.model_fields_set, '不能管理验收目录')
        if gate.pending is None:
            gate = read_gate(root)
        else:
            _require(gate.year == YEAR and gate.matches_source()
                     and not (gate.active or gate.authors or gate.people or gate.manifest_sha256)
                     and re.fullmatch(r'(stop|activate):[0-9a-f]{32}', gate.pending), '待处理记录无效')
    _require(expected is None or gate.serial == expected, '控制序号已变，请先重新查看 status')
    return gate


def _sync(directory: Path):
    if os.name == 'posix':
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _store(root: Path, gate: Gate, **changes) -> Gate:
    updated = gate.model_copy(update=dict(serial=gate.serial + 1, **changes))
    atomic(root / 'gate.json', updated.model_dump())
    _sync(root)
    return updated


def _pause(root: Path, gate: Gate, operation: str, minimum: int) -> Gate:
    # pending 与审核下限只做一次原子替换；之后任何失败都不能回退旧读权限。
    return _store(root, gate, pending=operation, min_review=minimum, active=None,
                  manifest_sha256=None, authors={}, people={})


def _inventory(folder: Path, book: Release):
    files = {'manifest.json', *book.info.files}
    dirs = {'clips', 'media', 'chapters', 'people', 'entries', 'usage', 'questions',
            'questions/media', 'souvenirs', 'exports'}
    todo = [folder]
    while todo:
        for path in todo.pop().iterdir():
            name = path.relative_to(folder).as_posix()
            if stat.S_ISDIR(checked_path(path).st_mode):
                _require(name in dirs, '发布目录包含未知子目录')
                todo.append(path)
            else:
                _require(name in files, '发布目录包含未登记文件')
                files.remove(name)
    _require(not files, '发布包缺少文件')


def _formal(book: Release):
    info = book.info
    _require(info.format == 3 and not info.preview_only and info.review == book.gate.min_review,
             '仅接受同一审核修订的正式版')


def _verify(book: Release):
    from webapp.yearbook.challenge import _bank, _sheet
    from webapp.yearbook.chapters import _edition, _personal
    from webapp.yearbook.keepsakes import _IMAGES, _works

    _formal(book)
    info = book.info
    _inventory(book.root, book)
    authors = set()
    for name in info.files:
        if not name.endswith('.json'):
            book._file(name)
            continue
        if name.startswith(('questions/', 'souvenirs/')):
            continue  # 下方按发布对象用对应的业务校验器核对。
        if name == 'book.json':
            _edition(book)
            continue
        data = book.json(name)
        if name == 'stats.json':
            _require(book._visible_clips() == info.clips.keys(), '片段与日期不符')
        elif name.startswith('clips/'):
            book._replay(Path(name).stem)
            authors.update(row['author'] for row in data['messages'])
        elif name.startswith('chapters/'):
            _require(ChapterContent.model_validate(data).key == Path(name).stem, '章节与目录不符')
        elif name.startswith('entries/'):
            _require(ChapterContent.model_validate(data).key in ('T04', 'T05'), '详情类型不符')
        elif name.startswith('usage/'):
            _require(data == {} or ChapterContent.model_validate(data).key == 'C02', '本人使用章节不符')
        elif name == 'museum.json':
            items = TypeAdapter(list[Item]).validate_python(data, strict=True)
            _require(all(f'entries/{item.entry}.json' in info.files for item in items), '馆藏条目缺失')
        elif name == 'media-index.json':
            index = TypeAdapter(dict[str, list[str]]).validate_python(data, strict=True)
            _require(all(key in info.media and set(paths) <= info.files.keys() for key, paths in index.items()),
                     '媒体索引无效')
        elif name == 'images.json':
            _require(all('exports/' + image.key in info.files for image in _IMAGES.validate_python(data)), '分享图缺失')
        _require(all(url[len(MEDIA):] in info.media for url in pictures(data)), '正文图片缺失')
    _require(authors == set(book.gate.authors.values()), '回放作者与私有映射不符')
    # 复用读者投影的校验，遍历每个独立分片，不用部署账号代替读者。
    _sheet(book)
    _bank(book, False)
    for person in (*book.gate.people.values(), 'guest'):
        book.person = person
        _personal(book)
        _bank(book, True)
        list(_works(book))


def _transfer(root: Path, source: Path, digest: str, *, direct=False) -> Gate:
    source = source.absolute()
    validate_root(source)
    _require(not (source.is_relative_to(root) or root.is_relative_to(source)), '传输目录须独立于部署目录')
    _require({p.name for p in source.iterdir()} == {'release', 'transfer.json'}, '只能上传正式包和传输记录')
    transfer = json.loads(read_file(source / 'transfer.json', digest), object_pairs_hook=_unique_fields)
    _require(isinstance(transfer, dict) and transfer.keys() == {
        'year', 'group_id', 'active', 'manifest_sha256', 'authors', 'people', 'review'}, '传输记录字段不符')
    transfer['min_review'] = transfer.pop('review')
    gate = Gate.model_validate(dict(transfer, serial=0, pending=None, direct=direct))
    if (not gate.active or not gate.manifest_sha256 or gate.year != YEAR or not gate.matches_source()
            or any(len(m) != len(set(m.values())) for m in (gate.authors, gate.people))):
        raise Refused('传输记录与部署不符')
    return gate


def _prepare(source: Path, gate: Gate, stage: Path) -> Release:
    assert gate.active
    folder = source.absolute() / 'release'
    checked_path(folder)
    target = stage / 'releases' / gate.active
    target.mkdir(parents=True)
    (target / 'manifest.json').write_bytes(read_file(folder / 'manifest.json', gate.manifest_sha256))
    # 必须先通过 Release 的文件名白名单，之后才能把清单里的名字当作路径。
    book = Release(stage, gate)
    _formal(book)
    _inventory(folder, book)
    for name, checksum in book.info.files.items():
        path = target / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open('xb') as stream:
            stream.write(read_file(folder / name, checksum))
    _verify(book)
    return book


def _install(root: Path, old: Gate, book: Release) -> Gate:
    gate = book.gate
    releases = root / 'releases'
    if os.path.lexists(releases):
        checked_path(releases)
    destination = releases / book.info.revision
    _require(not os.path.lexists(destination), '不能覆盖或重新启用历史版本')
    pending = _pause(root, old, 'activate:' + book.info.revision, gate.min_review)
    releases.mkdir(exist_ok=True, mode=0o700)
    checked_path(releases)
    book.root.rename(destination)
    _sync(releases)
    # 锁外已在私有暂存目录核对全部字节，锁内再核对最终清单和部署序号。
    Release(root, gate)
    _require(_state(root, pending.serial) == pending, '切换过程中控制记录有变')
    return _store(root, pending, pending=None, active=gate.active, manifest_sha256=gate.manifest_sha256,
                  authors=gate.authors, people=gate.people, direct=gate.direct)


def _summary(gate: Gate):
    return dict(serial=gate.serial, min_review=gate.min_review, active=gate.active,
                pending=gate.pending, online=config.YEARBOOK_ONLINE,
                direct=bool(gate.active and gate.direct and config.YEARBOOK_DIRECT_ALLOWED),
                direct_test=bool(config.YEARBOOK_TEST_USER and not gate.direct))


def deploy_direct(root: Path, source: Path, digest: str) -> dict:
    """仅用于已独立核验的快捷包；不自动换版，不恢复停供版。"""
    candidate = _transfer(root, source, digest, direct=True)
    old = _state(root, None, initial=candidate)
    _require(not old.pending, '上次切换中断，请先用 status 核实')
    if old.active:
        _require(old.model_copy(update={'direct': True, 'serial': 0}) == candidate,
                 '当前生效版与上传包不一致，不自动换版')
        _verify(Release(root, old))
        with transaction():
            _require(_state(root, old.serial) == old, '复验期间控制记录有变')
            return _summary(old if old.direct else _store(root, old, direct=True))

    _require(not old.serial and not old.min_review, '年报已停供，不重新启用旧包')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        book = _prepare(source, candidate, stage)
        with transaction():
            _require(_state(root, old.serial, stage, initial=candidate) == old, '准备期间控制记录有变')
            return _summary(_install(root, old, book))


def _maintenance(root: Path, gate: Gate, args, conn):
    from webapp.yearbook import wall

    result = _summary(gate)
    if args.command == 'remove':
        # 停供期间也应能处理撤下请求，不能要求先把旧内容重新开放。
        _require(gate.serial and ASSET.fullmatch(args.entry) and ASSET.fullmatch(args.version), '留言标识或版本无效')
        wall.remove_entry(conn, YEAR, args.entry, args.version)
        _require(_state(root, gate.serial) == gate, '撤下过程中控制记录有变')
        return result
    book = Release(root, gate)
    _formal(book)
    if args.command == 'seal':
        result['seal'] = wall.seal(conn, YEAR)
    elif args.command == 'snapshot':
        data = wall.snapshot(conn, YEAR, root)
        revision = data['revision']
        _require(ASSET.fullmatch(revision), '封存修订无效')
        directory = root / 'snapshots'
        directory.mkdir(exist_ok=True, mode=0o700)
        checked_path(directory)
        path = directory / (revision + '.json')
        if os.path.lexists(path):
            _require(json.loads(read_file(path), object_pairs_hook=_unique_fields) == data, '已有快照内容不符')
        else:
            atomic(path, data)
        result.update(seal=revision, count=len(data['items']))
    elif args.command == 'publish':
        from webapp.yearbook.collection import publish

        _require(ASSET.fullmatch(args.collection), '收藏版标识无效')
        publish(root, conn, book.info.revision, args.collection)
        result['collection'] = args.collection
    book.verify()
    return result


def run(args) -> dict:
    root = config.YEARBOOK_ROOT
    gate = _state(root, args.expected)
    command = args.command
    if command == 'status':
        return _summary(gate)
    _require((gate.pending is not None) == (command == 'recover'), '请核对是否有中断待处理')
    if command in ('check', 'activate'):
        if args.source is None:
            _require(not args.sha256 and gate.active, '未指定传输目录，也没有可检查的当前版')
            _verify(Release(root, gate))
            _require(_state(root, gate.serial) == gate, '检查过程中控制记录有变')
            return _summary(gate)
        _require(args.sha256 and re.fullmatch('[0-9a-f]{64}', args.sha256), '请提供独立复核的传输摘要')
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp)
            candidate = _transfer(root, args.source, args.sha256)
            book = _prepare(args.source, candidate, stage)
            _require(book.info.review >= gate.min_review, '审核修订低于部署下限')
            if command == 'check':
                _require(_state(root, gate.serial, stage) == gate, '检查过程中控制记录有变')
                return dict(_summary(gate), candidate=book.info.revision, review=book.info.review)
            _require(config.YEARBOOK_ONLINE or bool(config.YEARBOOK_TEST_USER), '未开启正式访问或单账号直链测试')
            with transaction():
                _require(_state(root, gate.serial, stage) == gate, '准备过程中控制记录有变')
                return _summary(_install(root, gate, book))
    with transaction() as conn:
        _require(_state(root, gate.serial) == gate, '控制记录有变')
        if command == 'stop':
            if not gate.active:
                raise Refused('没有当前启用版')
            minimum = gate.min_review + 1 if args.min_review is None else args.min_review
            _require(minimum > gate.min_review, '停供必须提高审核下限')
            gate = _pause(root, gate, 'stop:' + gate.active, minimum)
        if command in ('recover', 'stop'):
            return _summary(_store(root, gate, pending=None))
        return _maintenance(root, gate, args, conn)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('status', help='只显示部署序号、访问模式、版次、待处理和审核下限').set_defaults(expected=None)
    for name, help_text in [('check', '检查当前版或指定传输包'), ('activate', '正式启用指定传输包'),
                            ('stop', '停供并提高审核下限'), ('recover', '将中断操作收束到停供，不恢复旧版'),
                            ('seal', '手动封存留言'), ('remove', '撤下指定版本的留言'),
                            ('snapshot', '导出已封存且同意的留言'), ('publish', '明确发布已核对的群体收藏版')]:
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument('--expected', type=int, required=True, help='status 显示的控制序号')
        if name in ('check', 'activate'):
            cmd.add_argument('source', type=Path, nargs='?' if name == 'check' else None)
            cmd.add_argument('--sha256', required=name == 'activate', help='制作机独立复核的 transfer.json SHA256')
        elif name == 'stop':
            cmd.add_argument('--min-review', type=int, help='新审核下限，默认当前修订 + 1')
        elif name == 'remove':
            cmd.add_argument('--entry', required=True)
            cmd.add_argument('--version', required=True)
        elif name == 'publish':
            cmd.add_argument('--collection', required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except Refused as exc:
        parser.exit(1, str(exc) + '\n')
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RecursionError, HTTPException):
        parser.exit(1, '维护未完成，请核对配置、摘要、文件完整性和 status；不要手改控制记录。\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
