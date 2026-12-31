"""在线版接口与浏览器演练（全合成；不使用制作库）。

单独进程运行 python test/scripts/yearbook_online_fixture.py [--port 8765]。
打开打印的回环地址，使用临时目录的 login.key、other.key（同名）、reader.key
（无发言）、single.key（单条）、image.key（纯图）、high.key（高活跃长名）。
向同目录 control.txt 写一条命令，待文件消失再继续：inactive 未启用，a/b 启用
两个不同版本，suspend/restore 停供与恢复，fault/recover 控制记录损坏与恢复，
stop 退出并清理目录。--fail-first-original 让回放首张横图首次取大图时失去登录。

check_*.py 在 import core / webapp 前调用 setup(tmp)，不监听端口。题库与纪念品
默认为空，测试用 replace 注入各自领域的数据；不作为正式制作器的完整性验收。
"""

import argparse
import asyncio
import logging
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from itertools import count
from pathlib import Path
from secrets import token_hex
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import yearbook_fixture as p0
from _env import write_config
from check_yearbook_access import AUTHOR, OTHER, READER, SITE, auth, client, read
from core.yearbook_format import ASSET, PAGES, REPORT, STORED, TEMPLATES, book_files

HIGH, SINGLE, IMAGE = p0.THIRD, '900007', '900008'
PUBLIC_ORIGIN = 'https://book.example'
PUBLIC_HEADERS = {'Origin': PUBLIC_ORIGIN, 'Referer': PUBLIC_ORIGIN + '/yearbook/2026', 'Sec-Fetch-Site': 'same-origin'}
ACCOUNTS = dict(login=AUTHOR, other=OTHER, reader=READER, single=SINGLE, image=IMAGE, high=HIGH)
NAMES = {**p0.NAMES, SINGLE: '小帆', IMAGE: '晚霞'}
TITLES = ('好久不见', '这一年的你', '你的年度足迹', '你的生物钟', '你最热闹的一天', '你的语言习惯',
          '一看就知道是你', '你的表情包收藏', '你和大家', '你的年度精彩瞬间', '你和小埃',
          '年初与年末的你', '你的年度印象', '个人年度总结图')


def _key(seed):
    return sha256(seed.encode()).hexdigest()[:32]


def equip_titles(uid, *ids):
    from core import config
    from core.db.titles import TitlesManager

    with closing(sqlite3.connect(config.DB_PATH)) as conn:
        titles = TitlesManager(conn)
        titles.clear_equipped(uid)
        for tid in ids:
            titles.unlock(uid, tid)
            assert titles.equip(uid, tid) == (True, 'ok')


def _personal(uid, avatar, summary, clip):
    pages = {key: dict(key=key, title=title, blocks=[]) for key, title in zip(REPORT, TITLES, strict=True)}
    if uid:
        items = [dict(key=key, label=label, value=str(n)) for key, label, n in zip(
            ('messages', 'days', 'characters', 'stickers'), ('发言条数', '活跃天数', '文字字数', '表情包次数'),
            summary, strict=True)]
        pages['B02']['blocks'] = [dict(key='totals', items=items)]
        pages['B14']['blocks'] = [dict(key='summary', items=items)]
    else:
        for page in pages.values():
            page['lead'] = '群体视角 · 一起回顾海边的落日。'
    if uid in p0.SPEAKERS or not uid:
        pages['B10']['blocks'] = [dict(key='moments', items=[dict(label='海边的落日', clip=clip)])]
    return dict(nickname=NAMES.get(uid, ''), avatar=avatar, titles=[],
                templates=TEMPLATES, pages=list(pages.values()))


def _build(root, edition):
    # 仅固定合成包的资源键；登录盐仍由每个测试进程独立生成。
    sequence = count()
    with patch.object(p0, 'token_hex', lambda size: _key(f'{edition}:{next(sequence)}')):
        release, original = p0.build_release(root, edition)
    version, authors = release['active'], release['authors']
    assert isinstance(version, str) and isinstance(authors, dict)
    folder = root / 'releases' / version
    manifest = folder / 'manifest.json'
    info = read(manifest)
    clip, = info['clips']
    messages = read(folder / f'clips/{clip}.json')['messages']
    people = release['people'] = {uid: _key(version + uid) for uid in (*authors, SINGLE, IMAGE)}
    avatars, summaries = {}, {}
    for uid, key in authors.items():
        rows = [m for m in messages if m['author'] == key]
        avatars[uid] = rows[0]['avatar'] or ''
        parts = [p for row in rows for p in row['parts']]
        summaries[uid] = [len(rows), 1, sum(len(p['text']) for p in parts if p['kind'] == 'text'),
                          sum(p['kind'] == 'image' for p in parts)]
    # 未入选回放的两位作者，以及回放之外的高活跃日，计入相同的日统计。
    summaries[SINGLE] = [1, 1, len('好漂亮！'), 0]
    summaries[IMAGE] = [2, 1, 0, 2]
    stats = read(folder / 'stats.json')
    word_count = 0
    for i, day in enumerate(stats['items']):
        if day['clips']:
            continue
        n = 2000 + i + (edition == 'b')
        day.update(messages=n, speakers=1)
        word_count += n
        summaries[HIGH][0] += n
        summaries[HIGH][1] += 1
        summaries[HIGH][2] += n * len('晚安')
    for day, uid in zip(stats['items'][:2], (SINGLE, IMAGE), strict=True):
        day['messages'] += summaries[uid][0]
        day['speakers'] += 1
    p0.write_json(folder / 'stats.json', stats)

    for sub in ('people', 'usage', 'questions/media', 'souvenirs', 'chapters', 'entries', 'exports'):
        (folder / sub).mkdir(parents=True)
    private = _key(version + 'avatar')
    p0.sunset(64, 64, .4).save(folder / 'media' / private, 'PNG')
    info['media'][private] = 'image/png'
    avatars[IMAGE] = p0.MEDIA + private
    for uid, person in {**people, '': 'guest'}.items():
        data = _personal(uid, avatars.get(uid, ''), summaries.get(uid), clip)
        p0.write_json(folder / f'people/{person}.json', data)
        p0.write_json(folder / f'usage/{person}.json', {})
    for person in (*people.values(), 'guest', 'public'):
        for sub in ('questions', 'souvenirs'):
            p0.write_json(folder / f'{sub}/{person}.json', [])
    from core.yearbook_format import SCORE_SHEET
    from scripts.yearbook.keepsakes import score_sheet
    (folder / SCORE_SHEET).write_bytes(score_sheet())
    p0.write_json(folder / 'images.json', [])
    p0.write_json(folder / 'book.json', dict(revision=version, name='板油还不可以休息哦 · 2026 年度回顾',
                  cutoff_ms=info['cutoff_ms'], chapters=PAGES, notice='合成版 ' + edition.upper()))
    photos = [p for m in messages for p in m['parts'] if p['kind'] == 'image' and not p['animated']]
    museum = [dict(label=label, values=values, tags=[hall], image=p['media'], thumb=p['thumb'],
                   entry=_key(version + label), clip=clip) for p, label, values, hall in zip(
                       photos, ('海上落日', '灯塔晚霞'), ([3, 2, 2, 48], [1, 1, 1, 0]),
                       ('镇馆之宝', '月度精选'), strict=True)]
    p0.write_json(folder / 'museum.json', museum)
    word = dict(label='晚安', entry=_key(version + '晚安'), value=str(word_count))
    for item in [word, *museum]:
        detail = dict(key='T04' if item is word else 'T05', title=item['label'],
                      blocks=[dict(key='detail', items=[{k: v for k, v in item.items() if k != 'entry'}])])
        p0.write_json(folder / ('entries/' + item['entry'] + '.json'), detail)
    total = sum(day['messages'] for day in stats['items'])
    facts = [dict(key='messages', label='群友发言', value=str(total)),
             dict(key='days', label='活跃日', value=str(len(stats['items'])))]
    moments = [dict(label='海边的落日', clip=clip)]
    ending = [dict(key='members', items=[dict(label=NAMES[uid], image=avatars[uid]) for uid in authors]),
              dict(key='moments', items=moments)]
    items = {'A01': facts, 'A02': moments, 'A07': [word], 'A08': museum}
    for key in STORED:
        blocks = ending if key == 'E01' else []
        if key in items:
            blocks = [dict(key='main', items=items[key])]
        chapter = dict(key=key, title='海边的落日 · ' + key, blocks=blocks)
        p0.write_json(folder / f'chapters/{key}.json', chapter)
    info.update(format=3, files={path.relative_to(folder).as_posix(): p0.digest(path)
                               for path in sorted(folder.rglob('*')) if path.is_file() and path != manifest})
    p0.write_json(manifest, info)
    release['manifest_sha256'] = p0.digest(manifest)
    return release, original


class Fixture:
    http: TestClient  # 仅 setup 在加载临时配置后绑定。

    def __init__(self, root: Path):
        self.root = root
        self.releases = {}
        self.originals = []
        for edition in ('a', 'b'):
            self.releases[edition], original = _build(root, edition)
            self.originals.append(original)
        self.serial = 0
        self.apply('a')

    def apply(self, command):
        if command in self.releases:
            self.edition = command
            self.state = 'active'
            self.fault = False
        elif command in ('inactive', 'suspend', 'restore'):
            self.state = 'active' if command == 'restore' else command
        elif command in ('fault', 'recover'):
            self.fault = command == 'fault'
        else:
            raise ValueError('无效命令：' + command)
        self._write_gate()

    def _write_gate(self):
        self.serial += 1
        release = self.releases[self.edition]
        self.version = release['active']
        self.folder = self.root / 'releases' / self.version
        self.people = release['people']
        if self.state != 'active':
            release = dict(active=None, manifest_sha256=None, authors={}, people={})
        gate = dict(year=2026, group_id=p0.GROUP, serial=self.serial, min_review=int(self.state != 'inactive'),
                    pending=None, direct=True, **release)
        tmp = self.root / 'gate.tmp'
        p0.write_json(tmp, {} if self.fault else gate)
        tmp.replace(self.root / 'gate.json')

    def replace(self, name: str, obj: dict | list | bytes):
        self.replace_many({name: obj})

    def replace_many(self, files: dict):
        """同一轮准备先校验所有路径，再逐文件核算，只更新一次清单和控制记录。"""
        from webapp.yearbook.release import checked_path

        manifest = self.folder / 'manifest.json'
        checked_path(manifest)
        info = read(manifest)
        allowed = book_files(files, self.people.values()) | {'stats.json'}
        allowed.update(f'clips/{key}.json' for key in info['clips'] if ASSET.fullmatch(key))
        for name, obj in files.items():
            asset = name.removeprefix('media/')
            media = name.startswith('media/') and ASSET.fullmatch(asset)
            if not media and name not in allowed:
                raise ValueError('不在测试清单内')
            path = self.folder / name
            checked_path(path.parent)
            if path.exists() or path.is_symlink():
                checked_path(path)
            if not isinstance(obj, (dict, list) if name.endswith('.json') else bytes):
                raise ValueError('需要 JSON 对象、数组或二进制资源')
            if media:
                with Image.open(BytesIO(obj)) as image:
                    if image.format is None:
                        raise ValueError('无法识别图片格式')
                    info['media'][asset] = Image.MIME[image.format]
        for name, obj in files.items():
            path = self.folder / name
            if isinstance(obj, bytes):
                path.write_bytes(obj)
            else:
                p0.write_json(path, obj)
            info['files'][name] = p0.digest(path)
        p0.write_json(manifest, info)
        self.releases[self.edition]['manifest_sha256'] = p0.digest(manifest)
        self._write_gate()


def setup(tmp, *, port=p0.PORT, public_origin=None):
    work = Path(tmp).resolve()
    if 'core.config' in sys.modules or any(work.iterdir()):
        raise RuntimeError('请在全新进程和空临时目录中运行')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    root = work / 'yearbook'
    (work / 'donate').mkdir()
    site = f'http://{p0.HOST}:{port}'
    yearbook = dict(group_id=p0.GROUP)
    if public_origin is not None:
        yearbook['public_origin'] = public_origin
    os.environ['BOTERO_CONFIG'] = write_config(
        str(work), paths=dict(yearbook=str(root), donate=str(work / 'donate')),
        yearbook=yearbook, auth=dict(salt=token_hex(32)),
        bot=dict(edition='community', qq=p0.BOT, default_group=None, super_users=[int(OTHER)], ws_url='ws://127.0.0.1:1'),
        webapp=dict(host=p0.HOST, port=port), panel=dict(host=p0.HOST), timeline=dict(url=''),
        weekly=dict(web_base_url=site, notify=False), live=dict(flv_url=site))
    from core import config
    from core.database_manager import init_schema

    with closing(sqlite3.connect(config.DB_PATH)) as db:
        init_schema(db, db.cursor())
        db.commit()
    fixture = Fixture(root)
    from webapp.app import app

    fixture.http = client(app)
    return fixture


async def _serve(work, port, fail_first):
    import uvicorn
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    fixture = setup(work, port=port)
    from core.auth import make_login_key
    from webapp.app import app

    for name, uid in ACCOUNTS.items():
        (work / (name + '.key')).write_text(make_login_key(uid), encoding='ascii')
    target = p0.fail_first_original(app, fixture.originals) if fail_first else app
    target = TrustedHostMiddleware(target, allowed_hosts=[p0.HOST])
    server = uvicorn.Server(uvicorn.Config(target, host=p0.HOST, port=port, proxy_headers=False,
                                          access_log=False, timeout_graceful_shutdown=3))
    control = work / 'control.txt'
    with (patch('webapp.app.resolve_display_name', side_effect=NAMES.get),
          patch('webapp.app.resolve_avatar_url', return_value='')):
        task = asyncio.create_task(server.serve())
        while not server.started and not task.done():
            await asyncio.sleep(.05)
        if server.started:
            print(f'http://{p0.HOST}:{port}/yearbook/2026\n{control}: inactive a b suspend restore fault recover stop', flush=True)
        while not task.done():
            await asyncio.sleep(.15)
            if not control.is_file() or control.is_symlink():
                continue
            try:
                raw = control.read_bytes()
                command = raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig').strip().lower()
                if not command:
                    continue
                if command == 'stop':
                    server.should_exit = True
                else:
                    fixture.apply(command)
                control.unlink()
            except PermissionError:
                continue
            except ValueError as exc:
                print(exc, flush=True)
                control.unlink()
        await task


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=p0.PORT)
    parser.add_argument('--fail-first-original', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('无效端口')
    with tempfile.TemporaryDirectory(prefix='yearbook-online-') as tmp:
        try:
            # Windows Proactor 遇浏览器中断读图可能留下无法关闭的连接。
            asyncio.run(_serve(Path(tmp).resolve(), args.port, args.fail_first_original),
                        loop_factory=asyncio.SelectorEventLoop)
        except KeyboardInterrupt:
            pass
