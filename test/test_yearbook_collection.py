"""ON-09：合成封存、独立发行、双账号下载、断网阅读与修订。"""
import asyncio
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest


_API = '/api/yearbook/2026'


def _context(cutoff):
    from scripts.yearbook.demo import artwork
    from scripts.yearbook.edition_context import BookContext

    months = {f'2026-{n:02}': dict(partial=n == 12, has_gap=n == 5) for n in range(1, 13)}
    counts = {m: dict(messages=100 * n, speakers=n) for n, m in enumerate(months, 1)}
    stats = dict(start_ms=1767240000000, cutoff_ms=cutoff, months=months,
                 members=dict(messages=7800, active_days=302, speakers=12, months=counts),
                 bot=dict(messages=12, active_days=12, months={m: dict(messages=1) for m in months}),
                 people={'private': dict(first_id='private-id')})
    return BookContext(stats=stats, identities={'7654321': dict(nickname='柳树')},
                       rows=[dict(text='原始记录')], media={'raw': '秘密链接'}, people={'7654321': {'B01': '私人报告'}},
                       facts=dict(words_offline={'晚风': 50}, words_share={'只供分享': 60},
                                  wins_offline={'7654321': ['日出收藏家']}, wins={'7654321': ['站内奖项']},
                                  bot_counts={'7654321': {'功能': 9}}), offline_images={'raw': artwork('green', True)},
                       offline_clips=[dict(messages=[dict(nickname='柳树', text='夕阳正好'),
                                                     dict(nickname='山风', text='整段回放')])])


def test_monthly_totals_use_current_records_without_gap_footnotes():
    from scripts.yearbook.collection import _html

    content = _html(_context(1798536394000), dict(items=[])).decode()
    assert '5 月' in content and '12 月' in content
    assert '＊' not in content and '记录不连续' not in content
    assert '序章' not in content and '#start' not in content
    assert '<nav id="toc" aria-label="目录"><a href="#months">' in content
    assert '群友统计不含小埃' in content.split('<section id="months">')[1].split('</section>')[0]


def test_create_rejects_unsealed_or_unsafe_material_and_cleans_stage(tmp_path):
    from scripts.yearbook.collection import create

    ctx = _context(1798536394000)
    for invalid in ({}, dict(year=2026, revision='', items=[]), dict(year=2025, revision='b'*32, items=[])):
        with pytest.raises(ValueError):
            create(ctx, invalid, tmp_path, 'a'*32)
    snap: dict = dict(year=2026, revision='b'*32, items=[dict(signature='小白', text='白 山', image_base64='')])
    ctx.sources['aliases'] = ['白山']
    with pytest.raises(ValueError):
        create(ctx, snap, tmp_path, 'a'*32)
    snap['items'][0]['text'] = '7654321'
    with pytest.raises(ValueError):
        create(ctx, snap, tmp_path, 'a'*32)
    with patch('scripts.yearbook.collection._pdf', side_effect=TimeoutError):
        with pytest.raises(TimeoutError):
            create(ctx, dict(snap, items=[]), tmp_path, 'a'*32)
    assert not list(tmp_path.iterdir())


_OFFLINE = '''
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch()
    try:
        page = browser.new_page(offline=True, viewport={'width':320, 'height':720})
        requests = []
        page.on('request', lambda req: requests.append(req.url))
        url = Path(sys.argv[1]).as_uri()
        page.goto(url)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.evaluate('[...document.images].every(i => i.complete && i.naturalWidth > 0)')
        assert page.locator('footer').inner_text() == '今年辛苦了，现在可以休息一下哦'
        assert page.locator('script, iframe, link, object, embed').count() == 0
        page.get_by_role('link', name='群聊的节拍').click()
        assert page.url.endswith('#months')
        assert page.locator('#months .messages').is_visible() and not page.locator('.speakers').is_visible()
        page.get_by_label('发言人数').check()
        assert page.locator('.speakers').is_visible() and not page.locator('#months .messages').is_visible()
        assert page.locator('#bot .messages').is_visible()
        page.emulate_media(media='print')
        assert page.locator('#months .messages').is_visible() and page.locator('.speakers').is_visible()
        assert requests == [url], requests
    finally:
        browser.close()
'''


def _check(fixture):
    from argparse import Namespace
    from fastapi.responses import StreamingResponse
    from scripts.manage_yearbook import run
    from test.scripts.check_yearbook_access import AUTHOR, OTHER, READER, SITE, auth, get, read
    from core.db.yearbook import transaction
    from scripts.yearbook.collection import create
    from scripts.yearbook.demo import artwork
    from webapp.yearbook import collection, wall
    from webapp.yearbook.access import open_edition

    root, http, version = fixture.root, fixture.http, fixture.version
    ctx = _context(read(fixture.folder / 'book.json')['cutoff_ms'])
    target = root / 'collections'

    def available(uid=AUTHOR):
        items = get(http, _API + '/souvenirs', 200, uid).json()['items']
        return {i['mime']: i['export_url'] for i in items if i['kind'] == 'collection'}

    def publish(key):
        with transaction() as conn:
            collection.publish(root, conn, version, key)

    for uid, text, consent in [(AUTHOR, '今夜有灯 <script>123</script>', True), (OTHER, '只留在墙上', False)]:
        image = base64.b64encode(artwork('red' if consent else 'blue')).decode()
        response = http.put(_API + '/wall/me', headers={**auth(uid), 'Origin': SITE},
                            json=dict(revision=version, expected='', text=text, image_action='replace',
                                      image_base64=image, offline_consent=consent))
        assert response.status_code == 200, response.status_code
    assert not available()
    with transaction() as conn:
        with pytest.raises(ValueError, match='尚未封存'):
            wall.snapshot(conn, 2026, root)
        wall.seal(conn, 2026)
        snapshot = wall.snapshot(conn, 2026, root)
        assert len(snapshot['items']) == 1
    assert not available()
    wrong = create(ctx, dict(snapshot, items=[]), target, version)
    with pytest.raises(ValueError, match='授权'):
        publish(wrong)
    key = create(ctx, snapshot, target, version)
    folder = target / key
    assert {p.name for p in folder.iterdir()} == {'manifest.json', 'book.pdf', 'book.html'}
    assert not available()
    with pytest.raises(ValueError):
        publish('../' + key)
    path = folder / 'book.html'
    data = path.read_bytes()
    path.write_bytes(data + b'changed')
    with pytest.raises(ValueError):
        publish(key)
    # 即使同时重签清单，制作机独立核对的收藏编号也不再匹配。
    manifest = folder / 'manifest.json'
    original = manifest.read_bytes()
    changed = json.loads(original)
    changed['files']['book.html'] = sha256(path.read_bytes()).hexdigest()
    manifest.write_bytes(json.dumps(changed).encode())
    with pytest.raises(ValueError):
        publish(key)
    manifest.write_bytes(original)
    path.write_bytes(data)
    assert not available()
    assert run(Namespace(command='publish', expected=fixture.serial, collection=key))['collection'] == key
    with patch.object(collection, '_current', wraps=collection._current) as current:
        response = get(http, _API + '/souvenirs').json()
        assert '群体收藏版已发布' in response['notice']
        assert len([i for i in response['items'] if i['kind'] == 'collection']) == 2
        assert current.call_count == 1, '下载项和发行通知须来自同一次有效性核验'
    assets = available()
    assert assets == available(READER) and assets.keys() == {'text/html', 'application/pdf'}
    for mime, url in assets.items():
        get(http, url, 401, None)
        response = get(http, url, 200, AUTHOR)
        assert response.headers['Content-Type'].split(';')[0] == mime
        assert response.headers['Content-Disposition'].startswith('attachment;')
        assert int(response.headers['Content-Length']) == len(response.content)
        assert response.headers['X-Content-SHA256'] == sha256(response.content).hexdigest()
        assert response.content == get(http, url, 200, READER).content
        if mime == 'application/pdf':
            assert response.content == (folder / 'book.pdf').read_bytes()
            assert response.content.startswith(b'%PDF-') and response.content.rstrip().endswith(b'%%EOF')
            assert b'/URI' not in response.content and b'/JavaScript' not in response.content
            continue
        assert response.content == data
        body = response.content.decode()
        for value in ('小埃的 2026', '2026-12-29 17:26:34', '晚风', '夕阳正好', '柳树', '日出收藏家',
                      '今夜有灯 &lt;script&gt;123&lt;/script&gt;', '当月不同发言者'):
            assert value in body, value
        for private in ('<script', '整段回放', '站内奖项', '原始记录', '只留在墙上', '私人报告', '只供分享', '秘密链接',
                        '/api/', 'private-id', '7654321', 'http:', 'https:', snapshot['revision'], version):
            assert private not in body, private
        assert body.count('src="data:image/png;base64,') == 3
        saved = root.parent / 'saved.html'
        saved.write_bytes(response.content)
        python = ['py', '-3.13'] if os.name == 'nt' and not importlib.util.find_spec('playwright') else [sys.executable]
        subprocess.run([*python, '-c', _OFFLINE, str(saved)], timeout=60, check=True)
    path.write_bytes(data + b'changed')
    get(http, assets['text/html'], 503)
    path.write_bytes(data)

    async def withdraw():
        with open_edition(AUTHOR) as book:
            response = collection.download(book, assets['text/html'].split('/')[-1])
        assert isinstance(response, StreamingResponse)
        stream = aiter(response.body_iterator)
        assert await anext(stream) == data[:4096]
        with transaction() as conn:
            row = conn.execute('SELECT entry, version FROM yearbook_wall WHERE user_id=? AND year=?',
                               (AUTHOR, 2026)).fetchone()
            wall.remove_entry(conn, 2026, *row)
        assert await anext(stream, None) is None

    with patch.object(collection, '_CHUNK', 4096):
        asyncio.run(withdraw())
    assert not available()
    for endpoint in ('/edition', '/souvenirs'):
        assert '暂停下载' in get(http, _API + endpoint).json()['notice']
    with pytest.raises(ValueError):
        publish(key)
    with transaction() as conn:
        revised = wall.snapshot(conn, 2026, root)
    assert revised['revision'] != snapshot['revision'] and not revised['items']
    publish(create(ctx, revised, target, version))
    for url in assets.values():
        get(http, url, 404)
    fresh = available(READER)
    assert fresh.keys() == assets.keys() and not set(fresh.values()).intersection(assets.values())
    for endpoint in ('/edition', '/souvenirs'):
        assert '修订版已发布' in get(http, _API + endpoint).json()['notice']
    assert '今夜有灯' not in get(http, fresh['text/html']).content.decode()
    assert (root.parent / 'saved.html').read_bytes() == data
    fixture.apply('b')
    assert not available()
    fixture.apply('a')
    for url in fresh.values():
        get(http, url, 404)


def test_collection_seal_publish_offline_and_revise():
    # 集成夹具只能在 core.config 首次导入前绑定全新临时数据库。
    subprocess.run([sys.executable, str(Path(__file__).resolve())], check=True, timeout=240)


if __name__ == '__main__':
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent / 'scripts')]
    from test.scripts.yearbook_online_fixture import setup

    with tempfile.TemporaryDirectory() as tmp:
        _check(setup(tmp))
