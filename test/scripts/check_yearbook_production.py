"""合成制作库到站点的全链路：不复用手写 reader 包，不读真实数据。"""
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from _env import write_config
from check_yearbook_access import PORT, READER, SITE, auth, client, get
from check_yearbook_online import API, cli, upload
from yearbook_fixture import digest
from yearbook_online_fixture import equip_titles

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.yearbook_format import PAGES, REPORT, STORED, TEMPLATES
from scripts.collect_yearbook import collect
from scripts.yearbook.demo import create_demo
from scripts.yearbook.edition import coordinate
from scripts.yearbook.facts import build_facts
from scripts.yearbook.release import atomic, load
from scripts.yearbook.workspace import AUDITED_FILES, Workspace


def sample(root):
    # 在合成输入上单独构造正式核验文件结构；不借用演练版的输出权限。
    root.mkdir()
    plan, run = create_demo(root)
    path = run / 'messages.jsonl'
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    for row in rows:
        row['parts'] = [p for p in row['parts'] if p['type'] != 'face']
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf8')
    audit = load(run / 'audit.json')
    del audit['demo']
    atomic(run / 'audit.json', audit)
    for name in ('priority.jsonl', 'stats.json'):
        (run / name).unlink()
    build_facts(run)
    audit.update(verified=True, fixed_2026=True, input_sha256=digest(plan),
                 outputs={key: digest(run / key) for key in AUDITED_FILES})
    atomic(run / 'audit.json', audit)
    return plan, run


def compose(w, target):
    clip = w.rows('clip')[0]['id']
    w.choose([clip], 'approved')
    stickers = [r['id'] for r in w.rows('image') if r['payload'].get('path')]
    w.choose(stickers, 'approved')
    path = Path(coordinate(w, 'calculate')['candidates'])
    rows = load(path)['items']
    keys = [it['category'] + ':' + it['id'] for it in rows]
    assert len(keys) > 10
    w.import_candidates(path)
    assert not set(keys).intersection(w.approved()['excerpt'])
    w.choose(keys, 'approved')
    again = load(Path(coordinate(w, 'calculate')['candidates']))
    assert again == load(Path(coordinate(w, 'calculate')['candidates']))
    version = coordinate(w, 'generate')['version']
    assert not w.publisher.gate()['active']
    coordinate(w, 'export', version=version, target=target)
    assert {p.name for p in target.iterdir()} == {'transfer.json', 'release'}
    people = load(target / 'transfer.json')['people']
    for person in (*people.values(), 'guest'):
        profile = load(target / 'release' / 'people' / (person + '.json'))
        assert profile['titles'] == []
        impression = profile['pages'][REPORT.index('B13')]
        assert '推荐给你' not in impression.get('lead', '')
        assert all(block['key'] != 'titles' for block in impression.get('blocks', []))
    assert not any((target / 'release' / name).exists()
                   for name in ('review.sqlite3', 'evidence.jsonl', 'metrics.json', 'candidates.json', 'messages.jsonl'))
    return version, clip


def check(http, version):
    reports = []
    for uid, name, titles in [('55501', '青松', ['板油', '幸运星', '光之战士']), ('55502', '小舟', ['猫']), (READER, '', [])]:
        info = get(http, API + '/edition', 200, uid).json()
        assert info['revision'] == version and info['chapters'] == list(PAGES)
        assert info['chapters'][:2] == ['00', '02'] and '01' not in info['chapters']
        get(http, API + '/chapters/01', 404, uid)
        for key in (*STORED, *REPORT):
            chapter = get(http, API + '/chapters/' + key, 200, uid).json()
            assert chapter['key'] == key and chapter['revision'] == version
            if key in ('00', '02'):
                assert not chapter['blocks']
            if key == 'E01':
                assert {b['key'] for b in chapter['blocks']} == {'moments', 'members'}
        me = get(http, API + '/me', 200, uid).json()
        assert me['nickname'] == name and [page['key'] for page in me['pages']] == list(REPORT)
        gallery = get(http, API + '/museum', 200, uid).json()
        assert gallery['total'] and gallery['items'][0]['entry']
        get(http, API + '/entries/' + gallery['items'][0]['entry'], 200, uid)
        get(http, API + '/challenges/current', 200, uid)
        works = get(http, API + '/souvenirs', 200, uid).json()['items']
        assert not any(w['kind'] == 'page' for w in works)
        card, = [w for w in works if w['kind'] == 'card']
        assert card['chapter'] == 'B14' and card['label'] == me['pages'][-1]['title'] == '个人年度总结图'
        assert card['templates'] == list(TEMPLATES)
        assert card['titles'] == me['titles'] == titles
        options = urlencode(dict(template=TEMPLATES[2], fields=''))
        path = card['export_url'] + '?' + options
        assert get(http, path, 200, uid).content.startswith(b'\x89PNG')
        get(http, path + '&title=', 422, uid)
        report, = [w['export_url'] for w in works if w['kind'] == 'report']
        pdf = get(http, report, 200, uid).content
        assert pdf.startswith(b'%PDF-') and b'/Count 14' in pdf
        reports.append(report)
    assert len(set(reports)) == 3
    get(http, reports[0], 404, READER)
    get(http, reports[0], 404, '55502')
    get(http, reports[0], 401, None)
    return reports[0]


def check_preview(w, http):
    from core import config
    from webapp.__main__ import yearbook_preview_app
    from webapp.app import app

    root = Path(coordinate(w, 'preview')['path']) / 'reader'
    version = load(root / 'gate.json')['active']
    with patch.object(config, 'YEARBOOK_ROOT', root), patch.object(app.state, 'yearbook_preview', False):
        get(http, '/yearbook/2026', 404)
        get(http, API + '/edition', 404)
        with patch.object(config, 'YEARBOOK_ONLINE', False):
            yearbook_preview_app('127.0.0.1', PORT)
            get(http, '/yearbook/2026')
            report = check(http, version)
        app.state.yearbook_preview = False
        get(http, report, 404, '55501')
    assert not w.publisher.gate()['active']
    print('ok: 整本预览限回环实例，三账号可走读；普通站拒绝页面、目录和下载')


def run(tmp):
    root = tmp / 'site'
    root.mkdir()
    logging.getLogger('httpx').setLevel(logging.WARNING)
    os.environ['BOTERO_CONFIG'] = write_config(str(tmp), paths=dict(yearbook=str(root), donate=str(tmp / 'donate')),
        yearbook=dict(group_id='100', online=True), webapp=dict(host='127.0.0.1', port=PORT))
    from core import config
    from scripts.manage_yearbook import deploy_direct
    from core.database_manager import init_schema
    from webapp.app import app

    with closing(sqlite3.connect(config.DB_PATH)) as conn:
        init_schema(conn, conn.cursor())
        conn.commit()
    equip_titles('55501', 55, 1, 43)
    equip_titles('55502', 10)
    target = tmp / 'transfer'
    with closing(Workspace(*sample(tmp / 'workshop'))) as w, client(app) as http:
        version, clip = compose(w, target)
        check_preview(w, http)
        checked = upload('check', target, 0)
        assert checked and checked['candidate'] == version and checked['active'] is None
        state = upload('activate', target, 0)
        assert state and state['active'] == version
        report = check(http, version)
        with patch.object(config, 'YEARBOOK_ONLINE', False):
            state = deploy_direct(root, target, digest(target / 'transfer.json'))
            assert state['direct'] and not state['online']
            assert get(http, report, 200, '55501').content.startswith(b'%PDF-')
            get(http, report, 404, '55502')
            get(http, report, 404, READER)
            get(http, report, 401, None)
        serial = state['serial']
        print('ok: 真实生成链路、完整目录、三账号各 30 页、名片及两种模式 PDF 归属')
        for uid, text, consent in [('55501', '书里再见', True), ('55502', '只留在此处', False)]:
            res = http.put(API + '/wall/me', headers={**auth(uid), 'Origin': SITE}, json=dict(
                expected='', revision=version, text=text, image_action='remove', offline_consent=consent))
            assert res.status_code == 200
        cli('snapshot', '--expected', serial, fail=True)
        sealed = cli('seal', '--expected', serial)
        snapshot = cli('snapshot', '--expected', serial)
        assert snapshot and sealed and snapshot['seal'] == sealed['seal'] and snapshot['count'] == 1
        snap = root / 'snapshots' / (sealed['seal'] + '.json')
        try:
            collect(w, version, snap, {'different': True})
        except ValueError as exc:
            assert '来源' in str(exc)
        else:
            raise AssertionError('不能换一份生产依据')
        from scripts.yearbook import production

        modules = production.algorithms()
        with patch.object(production, 'algorithms', return_value={**modules, 'facts.py': '0' * 64}):
            try:
                collect(w, version, snap)
            except ValueError as exc:
                assert '来源' in str(exc)
            else:
                raise AssertionError('公共统计程序变动后，不能沿用旧版来源重算收藏册')
        folder = collect(w, version, snap)
        html = (folder / 'book.html').read_text('utf8')
        assert '书里再见' in html and '只留在此处' not in html
        assert not (root / 'collections').exists()
        shutil.copytree(folder, root / 'collections' / folder.name)

        def downloads():
            works = get(http, API + '/souvenirs', 200, READER).json()['items']
            return [work['export_url'] for work in works if work['kind'] == 'collection']

        assert not downloads()
        cli('publish', '--expected', serial, '--collection', folder.name)
        links = downloads()
        assert len(links) == 2
        assert {get(http, url, 200, READER).content for url in links} == {
            (folder / name).read_bytes() for name in ('book.pdf', 'book.html')}
        print('ok: 只收同意留言、上传不发行、明确发布后取回同版双文件')
        stopped = cli('stop', '--expected', serial)
        assert stopped and not stopped['active']
        get(http, report, 404, '55501')
        for url in links:
            get(http, url, 404, READER)
        upload('activate', target, stopped['serial'], fail=True)
        w.choose([clip], 'rejected')
        try:
            coordinate(w, 'export', version=version, target=tmp / 'invalid')
        except ValueError as exc:
            assert '选材' in str(exc)
        else:
            raise AssertionError('已变更的选材不能再次导出')
        assert not (tmp / 'invalid').exists()
        print('ok: 封存前无快照、核对来源、停供、旧链接失效及旧审核不能重新导出')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
