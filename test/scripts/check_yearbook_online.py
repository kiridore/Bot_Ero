"""ON-10：专用回环与正式部署分离；全程使用临时配置、合成包及进程内客户端。"""
import json
import os
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from secrets import token_hex
from threading import Event
from unittest.mock import patch

from _env import write_config
from check_yearbook_access import AUTHOR, OTHER, PAGE, READER, SITE, STATS, auth, client, get, read
from yearbook_fixture import GROUP, PORT, build_release, digest, sunset, write_json
from yearbook_online_fixture import PUBLIC_HEADERS, PUBLIC_ORIGIN, _build, setup

API = '/api/yearbook/2026'
EDITION = API + '/edition'


def cli(command, *args, fail=False) -> dict:
    from scripts.manage_yearbook import main

    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            main([command, *map(str, args)])
        except SystemExit as exc:
            assert fail and exc.code == 1, (command, err.getvalue())
            assert not out.getvalue() and err.getvalue() and AUTHOR not in err.getvalue()
            return {}
    assert not fail, command
    return json.loads(out.getvalue())


def upload(command, source, serial, *, fail=False, checksum=None):
    return cli(command, source, '--sha256', checksum or digest(source / 'transfer.json'), '--expected', serial, fail=fail)


def package(work, release, review):
    source = work / release['active']
    target = source / 'release'
    shutil.copytree(work / 'yearbook' / 'releases' / release['active'], target)
    manifest = target / 'manifest.json'
    write_json(manifest, dict(read(manifest), review=review))
    data = dict(year=2026, group_id=GROUP, review=review, **release)
    data['manifest_sha256'] = digest(manifest)
    write_json(source / 'transfer.json', data)
    return source


def check_legacy(work):
    # 单独执行配置读取，不冻结本进程稍后要用的合成站点配置；online 键一律忽略。
    cases = [({}, None), ({'online': 'true'}, None), ({'online': 1}, None), ({'online': False}, None),
             ({'online': True, 'test_user': AUTHOR}, AUTHOR), ({'online': True, 'test_user': None}, None),
             ({'test_user': AUTHOR}, AUTHOR), ({'online': 'false', 'test_user': AUTHOR}, AUTHOR)]
    cases += [({'online': False, 'test_user': bad}, None) for bad in (True, 0, -1, 1.0, [AUTHOR], '１２３', '01')]
    for section, expected in cases:
        cfg = write_config(str(work), **({'yearbook': section} if section else {}))
        with patch.dict(os.environ, BOTERO_CONFIG=cfg):
            settings = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'core/config.py'))
        assert 'YEARBOOK_ONLINE' not in settings
        assert settings['YEARBOOK_ROOT'] == work / 'server_data/yearbook/live'
        assert settings['YEARBOOK_TEST_USER'] == expected
        assert settings['YEARBOOK_DIRECT_ALLOWED'] is (expected is not None or 'test_user' not in section)
    for account in (AUTHOR, int(AUTHOR)):
        cfg = write_config(str(work), yearbook=dict(online=False, test_user=account))
        with patch.dict(os.environ, BOTERO_CONFIG=cfg):
            settings = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'core/config.py'))
        assert 'YEARBOOK_ONLINE' not in settings and settings['YEARBOOK_TEST_USER'] == AUTHOR
        assert settings['YEARBOOK_DIRECT_ALLOWED'] is True


def check_preview(fixture, work):
    from core import config
    from webapp.__main__ import yearbook_preview_app
    from webapp.app import app
    from webapp.yearbook import access

    http = fixture.http
    fixture.apply('inactive')
    with patch.object(access, 'Release', side_effect=AssertionError('未授权不能读包')):
        for path in (PAGE, STATS, EDITION, fixture.originals[0]):
            get(http, path, 404)
        assert http.get('/api/nav', headers=auth(READER)).status_code == 200
    fixture.apply('a')
    legacy = work / 'preview'
    record, image = build_release(legacy, 'a')
    write_json(legacy / 'gate.json', dict(year=2026, group_id=GROUP, serial=1, pending=None, min_review=1, **record))
    with patch.object(config, 'YEARBOOK_ROOT', legacy), patch.object(app.state, 'yearbook_preview', False):
        for path in (PAGE, STATS, EDITION, image):
            get(http, path, 404)
        try:
            yearbook_preview_app('0.0.0.0', PORT)
        except ValueError:
            pass
        else:
            raise AssertionError('验收实例允许非回环监听')
        yearbook_preview_app('127.0.0.1', PORT)
        get(client(app, '192.0.2.1'), PAGE, 403)
        get(http, PAGE)
        get(http, image)
        get(http, EDITION, 404)
    print('ok: 旧配置与非布尔值默认关闭、社区导航可用、普通站拒绝回环验收包')


def check_invalid(root, source):
    from core import config

    transfer, folder = source / 'transfer.json', source / 'release'
    original, manifest = transfer.read_bytes(), folder / 'manifest.json'
    info = read(manifest)
    with patch.object(config, 'IMAGE_ROOT', root.parent):
        cli('status', fail=True)
    upload('check', source, 0)
    upload('activate', source, 0, fail=True)
    upload('activate', source, 0, checksum='0' * 64, fail=True)
    transfer.write_bytes(b'{"year":2026,' + original[1:])
    upload('activate', source, 0, fail=True)
    for changes in ({'review': 0}, {'group_id': '42'}, {'year': 2025}, {'active': '../bad'},
                    {'people': {}}, {'authors': {}}, {'serial': 10}, {'review': True}):
        write_json(transfer, dict(json.loads(original), **changes))
        upload('activate', source, 0, fail=True)
    for changes in ({'format': 2}, {'preview_only': True}, {'files': {**info['files'], '../secret': '1' * 64}},
                    {'files': {**info['files'], 'people/all.json': '1' * 64}}):
        write_json(manifest, dict(info, **changes))
        write_json(transfer, dict(json.loads(original), manifest_sha256=digest(manifest)))
        upload('check', source, 0, fail=True)
        upload('activate', source, 0, fail=True)
    from core.yearbook_format import SCORE_SHEET
    sheet = folder / SCORE_SHEET
    initial = sheet.read_bytes()
    for damaged in (initial[:26], b''):
        if damaged:
            sheet.write_bytes(damaged)
        else:
            sunset(64, 64, .4).save(sheet, 'PNG')
        write_json(manifest, dict(info, files={**info['files'], SCORE_SHEET: digest(sheet)}))
        write_json(transfer, dict(json.loads(original), manifest_sha256=digest(manifest)))
        upload('check', source, 0, fail=True)
        upload('activate', source, 0, fail=True)
    sheet.write_bytes(initial)
    write_json(manifest, info)
    transfer.write_bytes(original)
    data = folder / 'people/guest.json'
    raw = data.read_bytes()
    data.write_bytes(raw + b' ')
    upload('activate', source, 0, fail=True)
    data.unlink()
    upload('activate', source, 0, fail=True)
    data.write_bytes(raw)
    alias = root.parent / 'alias'
    alias.hardlink_to(data)
    upload('activate', source, 0, fail=True)
    alias.unlink()
    (folder / 'unexpected').write_bytes(b'private')
    upload('activate', source, 0, fail=True)
    (folder / 'unexpected').unlink()
    assert upload('check', source, 0)['candidate'] == info['revision']
    # 旧目录和旧文件必须配对；管理脚本与读者端接受相同的章节集合。
    book, prologue = folder / 'book.json', folder / 'chapters/01.json'
    header = read(book)
    write_json(prologue, dict(key='01', title='旧序章'))
    legacy = ['00', '01', *header['chapters'][1:]]
    for chapters, reject in ((header['chapters'], True), (legacy + ['01'], True), (legacy, False)):
        write_json(book, dict(header, chapters=chapters))
        files = {**info['files'], 'book.json': digest(book), 'chapters/01.json': digest(prologue)}
        write_json(manifest, dict(info, files=files))
        write_json(transfer, dict(json.loads(original), manifest_sha256=digest(manifest)))
        upload('check', source, 0, fail=reject)
    prologue.unlink()
    write_json(book, header)
    write_json(manifest, info)
    transfer.write_bytes(original)
    assert not list(root.iterdir()) and cli('status')['active'] is None
    print('ok: 拒绝目录别名、错摘要、身份、重复字段、旧包、v3 preview_only、缺件、篡改与清单外文件；仅检查不启用')


def check_wall(http, root, state):
    from core.db.yearbook import transaction
    from scripts.yearbook.catalog import fingerprint

    serial = state['serial']
    for uid, consent in ((AUTHOR, True), (OTHER, False)):
        body = dict(revision=state['active'], expected='', text='同意' if consent else '仅在线',
                    image_action='remove', offline_consent=consent)
        response = http.put(API + '/wall/me', headers=auth(uid), json=body)
        assert response.status_code == 200, response.status_code
    with transaction() as conn:
        entry, version = conn.execute('SELECT entry, version FROM yearbook_wall WHERE year=? AND user_id=?',
                                      (2026, AUTHOR)).fetchone()
    cli('snapshot', '--expected', serial, fail=True)
    cli('seal', '--expected', serial - 1, fail=True)
    seal = cli('seal', '--expected', serial)['seal']
    result = cli('snapshot', '--expected', serial)
    assert result['seal'] == seal and result['count'] == 1
    snapshot = read(root / 'snapshots' / (seal + '.json'))
    assert snapshot['items'] == [dict(signature='小舟', text='同意', image_base64='')]
    cli('publish', '--expected', serial, '--collection', token_hex(16), fail=True)
    # 本套只演练运维边界；整本排印和离线阅读由收藏版专项另测。
    stage = root / 'collections' / 'incoming'
    stage.mkdir(parents=True)
    sunset(96, 64, .5).save(stage / 'book.pdf', 'PDF')
    (stage / 'book.html').write_text('<!doctype html><title>合成册</title>', encoding='utf-8')
    write_json(stage / 'manifest.json', dict(format=1, year=2026, build=token_hex(16), revision=state['active'],
               cutoff_ms=get(http, EDITION).json()['cutoff_ms'], seal=seal, snapshot_sha256=fingerprint(snapshot),
               files={name: digest(stage / name) for name in ('book.pdf', 'book.html')}))
    collection = digest(stage / 'manifest.json')[:32]
    stage.rename(stage.parent / collection)
    assert not get(http, API + '/souvenirs').json()['items']
    cli('publish', '--expected', serial, '--collection', collection)
    links = [item['export_url'] for item in get(http, API + '/souvenirs').json()['items']]
    assert len(links) == 2
    for link in links:
        get(http, link)
    cli('remove', '--expected', serial, '--entry', entry, '--version', token_hex(16), fail=True)
    cli('remove', '--expected', serial, '--entry', entry, '--version', version)
    result = cli('snapshot', '--expected', serial)
    assert result['seal'] != seal and result['count'] == 0
    assert get(http, API + '/wall').json()['sealed']
    for link in links:
        get(http, link, 404)
    cli('publish', '--expected', serial, '--collection', collection, fail=True)
    print('ok: 手动封存、仅同意快照、独立发行 PDF/HTML，撤下后旧下载和旧版再发行均失效')


def check_public_origin(http):
    from core.auth import make_login_key
    from core.web.auth_deps import AUTH_COOKIE_NAME

    wall, game = API + '/wall', API + '/challenges'
    me = wall + '/me'
    before = get(http, wall, 200, READER).json()
    progress = get(http, game + '/current', 200, READER).json()
    body = dict(revision=before['revision'], text='只在本站发表', expected='', image_action='keep')
    cookie = {'Cookie': f'{AUTH_COOKIE_NAME}={make_login_key(READER)}'}
    assert http.put(me, headers=PUBLIC_HEADERS, json=body).status_code == 401
    for headers in (cookie, {**cookie, 'Authorization': 'Bearer   '}):
        response = http.put(me, headers=headers, json=body)
        assert response.status_code == 403, ('Cookie 不能代替缺失的 Bearer 令牌', response.status_code)
    for fields in (
        {'Origin': 'http://book.example'}, {'Origin': PUBLIC_ORIGIN + '.invalid'},
        {'Origin': PUBLIC_ORIGIN + ':8443'}, {'Origin': SITE}, {'Origin': 'null'},
        {'Referer': PUBLIC_ORIGIN + '.invalid/'}, {'Referer': SITE + PAGE},
        {'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'},
        {'Origin': 'https://other.example', 'Referer': 'https://other.example' + PAGE,
         'X-Forwarded-Host': 'other.example',
         'X-Forwarded-Proto': 'https', 'Forwarded': 'host=other.example;proto=https'},
    ):
        headers = {**auth(READER), 'Origin': PUBLIC_ORIGIN, **fields}
        assert http.put(me, headers=headers, json=body).status_code == 403
        assert http.post(game, headers=headers, json={}).status_code == 403
    for extra in [('Origin', PUBLIC_ORIGIN), ('Referer', SITE + PAGE), ('Sec-Fetch-Site', 'cross-site')]:
        duplicate = list({**auth(READER), **PUBLIC_HEADERS}.items()) + [extra]
        assert http.put(me, headers=duplicate, json=body).status_code == 403
    assert get(http, wall, 200, READER).json() == before
    assert get(http, game + '/current', 200, READER).json() == progress

    created = http.put(me, headers={**cookie, **PUBLIC_HEADERS}, json=body)
    assert created.status_code == 200, created.status_code
    saved = get(http, wall, 200, READER).json()['mine']
    assert saved == created.json()['mine'] and saved['text'] == body['text']
    removal = dict(revision=body['revision'], expected=saved['version'])
    assert http.request('DELETE', me, headers=auth(READER), json=removal).status_code == 200
    print('ok: 反代直链、Cookie 与 Bearer、拒绝错误来源且不写留言和进度')


def check_origin_settings(http, work):
    from core import config
    from webapp.app import app

    # 无效正文 422 表示已通过来源检查，不在各组配置之间留下留言。
    def probe(origin):
        headers = {**auth(READER), 'Origin': origin, 'Referer': origin + PAGE}
        return http.put(API + '/wall/me', headers=headers, json={}).status_code

    with patch.object(app.state, 'yearbook_preview', True), patch.object(app.state, 'yearbook_port', PORT, create=True):
        assert probe(SITE) == 422 and probe(PUBLIC_ORIGIN) == 403
        assert http.put(API + '/wall/me', headers={**auth(READER), 'X-Forwarded-Proto': 'https'}, json={}).status_code == 403

    port = PUBLIC_ORIGIN + ':8443'
    invalid = (None, False, 0, [], {}, 'http://book.example', 'https://', 'https://*.example',
               PUBLIC_ORIGIN + ':', PUBLIC_ORIGIN + ':0', PUBLIC_ORIGIN + ':65536',
               'https://user:secret@book.example', PUBLIC_ORIGIN + PAGE, PUBLIC_ORIGIN + '//',
               PUBLIC_ORIGIN + '?', PUBLIC_ORIGIN + '#', PUBLIC_ORIGIN + '\\', PUBLIC_ORIGIN + '\n',
               ' https://book.example', PUBLIC_ORIGIN + ',https://other.example', 'https://bad..example',
               'https://-bad.example', 'https://192.0.2.999', 'https://[bad::address]', 'https://[::::]')
    valid = [({}, SITE), ({'public_origin': ''}, SITE), ({'public_origin': port + '/'}, port),
             ({'public_origin': 'https://192.0.2.1'}, 'https://192.0.2.1'),
             ({'public_origin': 'https://[2001:DB8::1]:443/'}, 'https://[2001:db8::1]')]
    for section, allowed in [*valid, *(({'public_origin': item}, None) for item in invalid)]:
        cfg = write_config(str(work / 'origins'), yearbook=section)
        with patch.dict(os.environ, BOTERO_CONFIG=cfg):
            settings = runpy.run_path(config.__file__)
        # 单独初始化这一组配置的中间件；数据库和启用记录仍在合成站点。
        with (
            patch.object(config, 'YEARBOOK_PUBLIC_ORIGIN', settings['YEARBOOK_PUBLIC_ORIGIN']),
            patch.object(app, 'middleware_stack', None),
            patch('webapp.yearbook.writes.logger.error') as log,
        ):
            for origin in {SITE, PUBLIC_ORIGIN, port, allowed or SITE}:
                assert probe(origin) == (422 if origin == allowed else 403), (section, origin)
            if allowed is None:
                assert http.put(API + '/wall/me', headers=auth(READER), json={}).status_code == 403
                get(http, API + '/wall')
                nav = http.get('/api/nav', headers=auth(READER))
                assert nav.status_code == 200 and nav.headers['Cache-Control'] == 'no-cache'
                assert log.call_count == 1 and 'yearbook.public_origin' in str(log.call_args)
                assert 'secret' not in str(log.call_args)
            else:
                log.assert_not_called()
    print('ok: 旧配置、端口、无效来源只禁止正式年报写入、预览仅回环')


def check_quick(fixture, source):
    """使用合成回执走快捷部署，不能把上传件自身当作信任依据。"""
    from core import config
    from fastapi import HTTPException
    from scripts import deploy_yearbook as deploy, manage_yearbook as manager
    from scripts.manage_yearbook import Refused

    http = fixture.http
    inbox = config.YEARBOOK_INBOX
    root = inbox / 'live'
    inbox.mkdir(parents=True)
    archive = inbox.parent / deploy.PACKAGE
    nested = inbox / archive.name

    def pack(extra=None):
        with tarfile.open(archive, 'w:gz') as tar:
            for path in source.rglob('*'):
                if path.is_file():
                    tar.add(path, arcname=path.relative_to(source))
            if extra:
                tar.addfile(extra)

    def refused(error: type[Exception] = Refused):
        try:
            deploy.deploy()
        except error:
            return
        raise AssertionError('快捷部署错误放行')

    assert config.DEFAULT_GROUP_ID is None and int(READER) not in config.SUPER_USER
    with patch.multiple(config, YEARBOOK_ROOT=root, YEARBOOK_GROUP_ID=''), \
            patch.object(deploy, 'TRANSFER_SHA256', digest(source / 'transfer.json')):
        refused()
        for name in ('../outside', '/release/unsafe', 'release/../outside', 'transfer.json', 'release/link'):
            extra = tarfile.TarInfo(name)
            if name.endswith('link'):
                extra.type, extra.linkname = tarfile.SYMTYPE, '../outside'
            pack(extra)
            with patch.object(deploy, 'PACKAGE_SHA256', digest(archive)):
                refused()
        assert not (inbox.parent / 'outside').exists()
        pack()
        get(http, PAGE, 404)
        assert 'X-Yearbook-Entry' not in get(http, EDITION, 404).headers
        refused()  # 未知摘要
        assert not (root / 'gate.json').exists()
        with patch.object(deploy, 'PACKAGE_SHA256', digest(archive)):
            with patch.object(config, 'YEARBOOK_GROUP_ID', '42'):
                refused()
            with patch.object(config, 'IMAGE_ROOT', inbox):
                refused()
            with patch.object(config, 'YEARBOOK_ROOT', inbox):
                refused()
            shutil.copyfile(archive, nested)
            refused()
            nested.unlink()
            state = deploy.deploy()
            assert state['direct'] and cli('status') == state
            gate = root / 'gate.json'
            before = gate.read_bytes()
            archive.rename(nested)
            with patch.object(sys, 'argv', ['deploy_yearbook.py']), redirect_stdout(StringIO()) as output:
                deploy.main()
            assert '首页时间线将显示年度总结横幅' in output.getvalue()
            assert '首页时间线的「年度总结」，或直达 /yearbook/2026' in output.getvalue()
            assert cli('status') == state and gate.read_bytes() == before
            installed = root / 'releases' / state['active'] / 'stats.json'
            raw = installed.read_bytes()
            installed.write_bytes(raw + b'!')
            refused(HTTPException)
            assert gate.read_bytes() == before and installed.read_bytes() == raw + b'!'
            installed.write_bytes(raw)
            check_public_origin(http)
            for uid in (READER, AUTHOR, OTHER):
                get(http, PAGE, 200, uid)
                assert get(http, EDITION, 200, uid).headers['X-Yearbook-Entry'] == '1'
                assert get(http, API + '/me', 200, uid).json()['nickname'] == ('' if uid == READER else '小舟')
                for path in (STATS, fixture.originals[0], API + '/wall', API + '/challenges/current', API + '/souvenirs'):
                    get(http, path, 200, uid)
            for path in (PAGE, EDITION, fixture.originals[0]):
                assert 'X-Yearbook-Entry' not in get(http, path, 302 if path == PAGE else 401, None).headers
            with patch.object(config, 'YEARBOOK_TEST_USER', AUTHOR):
                get(http, PAGE, 200, OTHER)
                with patch.object(config, 'YEARBOOK_DIRECT_ALLOWED', False):
                    assert 'X-Yearbook-Entry' not in get(http, EDITION, 200, AUTHOR).headers
            with patch.object(config, 'YEARBOOK_GROUP_ID', '42'):
                get(http, PAGE, 503)
                assert 'X-Yearbook-Entry' not in get(http, EDITION, 503).headers
            with patch.object(config, 'YEARBOOK_GROUP_ID', GROUP):
                write_json(gate, {k: v for k, v in read(gate).items() if k != 'direct'})
                with patch.object(config, 'YEARBOOK_TEST_USER', AUTHOR):
                    get(http, PAGE, 404, READER)
                    state = deploy.deploy()
                    get(http, PAGE, 200, READER)
                    assert state['direct'] and not state['direct_test']
            pending = dict(read(gate), active=None, people={}, authors={}, manifest_sha256=None,
                           pending='stop:' + state['active'])
            before = gate.read_bytes()
            write_json(gate, pending)
            refused()
            gate.write_bytes(before)
            verify = manager._verify

            def stop_during_check(book):
                verify(book)
                cli('stop', '--expected', state['serial'])

            with patch.object(manager, '_verify', stop_during_check):
                refused()
            assert not cli('status')['active']
            before = gate.read_bytes()
            refused()
            assert gate.read_bytes() == before
            get(http, PAGE, 404)
            assert 'X-Yearbook-Entry' not in get(http, EDITION, 404).headers
    print('ok: 无配置快捷部署、同版复验、登录直链与首页入口、拒绝错误来源、异常归档和停供后重放')


def check_online(fixture, work):
    from core import config
    from scripts import manage_yearbook as manager
    from webapp.app import app
    from webapp.yearbook.release import Release

    root = work / 'deployment'
    root.mkdir()
    config.YEARBOOK_ROOT = root
    http = fixture.http
    media = fixture.originals[0]
    key = token_hex(16)
    image = (fixture.folder / 'media' / media.rsplit('/', 1)[1]).read_bytes()
    fixture.replace('exports/' + key, image)
    fixture.replace('images.json', [dict(key=key, label='落日', mime='image/png')])
    export = API + '/exports/' + key
    source = package(work, fixture.releases['a'], 1)
    next_source = package(work, fixture.releases['b'], 2)
    check_invalid(root, source)
    check_quick(fixture, source)
    # 旧手工启用只在配置单个 test_user 时可用；未配置时直接拒绝。
    upload('activate', source, 0, fail=True)
    with patch.object(config, 'YEARBOOK_TEST_USER', AUTHOR):
        state = upload('activate', source, 0)
        assert state['direct_test'] and AUTHOR not in json.dumps(state)
        assert cli('status') == state
        for path in (PAGE, EDITION, STATS, API + '/me', API + '/chapters/00', media,
                     export, API + '/wall', API + '/challenges/current', API + '/souvenirs'):
            get(http, path)
            get(http, path, 302 if path == PAGE else 401, None)
            for uid in (OTHER, READER):
                get(http, path, 404, uid)
        assert 'X-Yearbook-Entry' not in get(http, EDITION).headers
        get(http, PAGE + '?test_user=' + OTHER, 404, OTHER)
        assert http.put(API + '/wall/me', headers=auth(OTHER), json={}).status_code == 404
        assert http.post(API + '/challenges', headers=auth(READER), json={}).status_code == 404
        assert http.get('/api/nav', headers=auth(OTHER)).status_code == 200
    get(http, PAGE, 404)
    print('ok: 单账号直链、无入口、跨号读写隔离和取消测试')
    # 以下复验、换版与封存演练用专用回环预览让全体账号可读并展示首页入口。
    config.YEARBOOK_TEST_USER = AUTHOR
    app.state.yearbook_preview = True
    state = cli('status')
    assert state['direct_test'] and not state['direct']
    serial = state['serial']
    assert cli('check', '--expected', serial) == state
    assert state['active'] == fixture.version and state['min_review'] == 1
    installed = root / 'releases' / fixture.version / 'exports' / key
    installed.write_bytes(image + b'!')
    cli('check', '--expected', serial, fail=True)
    get(http, export, 404)
    installed.write_bytes(image)
    upload('activate', source, serial, fail=True)
    upload('activate', next_source, 0, fail=True)
    assert get(http, EDITION).headers['X-Yearbook-Entry'] == '1'
    assert get(http, API + '/me').json()['nickname'] == '小舟'
    assert get(http, media, 200).content == get(http, export, 200).content == image

    # 在旧图字节已读取、尚未返回时，走真实 CLI 切换成另一份独立审核的包。
    ready, resume = Event(), Event()
    original = Release._file

    def pause(book, name):
        raw = original(book, name)
        if book.base == root and name.startswith('media/'):
            ready.set()
            assert resume.wait(30)
        return raw

    with patch.object(Release, '_file', pause), ThreadPoolExecutor(1) as pool:
        pending = pool.submit(get, http, media, 404, AUTHOR)
        try:
            assert ready.wait(10)
            state = upload('activate', next_source, serial)
        finally:
            resume.set()
        pending.result()
    serial = state['serial']
    assert get(http, EDITION).json()['revision'] == fixture.releases['b']['active']
    get(http, EDITION + '?revision=' + fixture.version, 409)
    stale_post = dict(revision=fixture.version, expected='', text='旧版留言', image_action='remove')
    assert http.put(API + '/wall/me', headers=auth(AUTHOR), json=stale_post).status_code == 409
    assert get(http, API + '/wall').json()['total'] == 0
    get(http, export, 404)
    get(http, media, 404)
    get(http, fixture.originals[1])
    cli('stop', '--expected', serial - 1, fail=True)
    cli('stop', '--expected', serial, '--min-review', 2, fail=True)
    state = cli('stop', '--expected', serial, '--min-review', 4)
    assert not state['active'] and not state['pending'] and state['min_review'] == 4
    for path in (PAGE, STATS, EDITION, media, fixture.originals[1], export):
        get(http, path, 404)
    assert http.get('/api/nav', headers=auth(AUTHOR)).status_code == 200
    serial = state['serial']
    upload('activate', source, serial, fail=True)
    stale, _ = _build(fixture.root, 'stale')
    upload('activate', package(work, stale, 3), serial, fail=True)
    print('ok: 读图中热切换、过期控制序号、主动停供、旧链和换标识但审核不足的包均拒绝')

    updated, _ = _build(fixture.root, 'updated')
    fresh = package(work, updated, 4)
    pause_gate = manager._pause

    def interrupt(*args):
        pause_gate(*args)
        raise OSError('模拟中断')

    with patch.object(manager, '_pause', interrupt):
        upload('activate', fresh, serial, fail=True)
    state = cli('status')
    assert state['pending'] == f"activate:{updated['active']}" and not state['active']
    cfg = write_config(str(work / 'restart'), yearbook=dict(group_id=GROUP, test_user=str(AUTHOR)),
                       paths=dict(yearbook=str(root), db=str(config.DB_PATH), donate=str(work / 'donate')))
    restarted = subprocess.check_output([sys.executable, manager.__file__, 'status'],
                                        env=dict(os.environ, BOTERO_CONFIG=cfg), timeout=30)
    assert json.loads(restarted) == state
    get(http, EDITION, 503)
    upload('activate', fresh, state['serial'], fail=True)
    cli('recover', '--expected', serial, fail=True)
    state = cli('recover', '--expected', state['serial'])
    assert state['min_review'] == 4 and not state['active']
    get(http, EDITION, 404)
    state = upload('activate', fresh, state['serial'])
    assert get(http, EDITION).json()['revision'] == updated['active']
    check_wall(http, root, state)
    with patch.object(manager, '_pause', interrupt):
        cli('stop', '--expected', state['serial'], fail=True)
    state = cli('status')
    assert state['pending'] == f"stop:{updated['active']}" and state['min_review'] == 5
    get(http, EDITION, 503)
    state = cli('recover', '--expected', state['serial'])
    get(http, EDITION, 404)
    upload('activate', fresh, state['serial'], fail=True)
    with manager.transaction() as conn:
        entry, version = conn.execute('SELECT entry, version FROM yearbook_wall WHERE year=? AND user_id=?',
                                      (2026, OTHER)).fetchone()
    cli('remove', '--expected', state['serial'], '--entry', entry, '--version', version)
    assert cli('status') == state
    with manager.transaction() as conn:
        assert not conn.execute('SELECT 1 FROM yearbook_wall WHERE year=?', (2026,)).fetchone()
    (root / 'gate.json').unlink()
    cli('status', fail=True)
    print('ok: 启用和停供中断跨调用保留待处理；恢复只到停供；下限不回退，控制丢失不初始化')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='yearbook-settings-') as tmp:
        check_legacy(Path(tmp))
    with tempfile.TemporaryDirectory(prefix='yearbook-deployment-') as tmp:
        fixture = setup(tmp, public_origin='https://BOOK.example:443/')
        with patch('core.onebot_client._call_onebot', side_effect=AssertionError) as onebot:
            check_origin_settings(fixture.http, Path(tmp))
            check_preview(fixture, Path(tmp))
            check_online(fixture, Path(tmp))
            onebot.assert_not_called()
