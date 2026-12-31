"""1.3：手工合成的正式包通过实际读包边界；不在 pytest 内监听端口。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import yearbook_online_fixture as sample
from core import config
from core.yearbook_format import PAGES, REPORT, STORED
from webapp.app import app
from webapp.yearbook.access import open_edition
from webapp.yearbook.edition_models import ChapterContent, Edition, Item, PersonalContent
from webapp.yearbook.release import read_gate


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    root = tmp_path.resolve() / 'yearbook'
    monkeypatch.setattr(config, 'YEARBOOK_GROUP_ID', sample.p0.GROUP)
    monkeypatch.setattr(config, 'YEARBOOK_ROOT', root)
    monkeypatch.setattr(config, 'YEARBOOK_ONLINE', True)
    return sample.Fixture(root)


def test_setup_isolated_before_import(tmp_path):
    # conftest 已加载了会话配置。与各个 check_*.py 一样，在全新进程里验证 setup。
    script = '''
import sys
from pathlib import Path
sys.path.insert(0, 'test/scripts')
from yearbook_online_fixture import setup, auth, READER
root = Path(sys.argv[1]).resolve()
fixture = setup(root)
from core import config
assert config.YEARBOOK_ROOT == fixture.root == root / 'yearbook'
assert config.YEARBOOK_ONLINE and config.HOST == '127.0.0.1'
for path in (config.CONFIG_PATH, config.DB_PATH, config.MESSAGE_LOG_DB_PATH, config.PYTHON_DATA_PATH,
             config.LLONEBOT_DATA_PATH, config.IMAGE_ROOT, config.TRPG_CHARS_ROOT, config.ACTIVITY_ROOT,
             config.FORUM_IMAGES_ROOT, config.USER_SETTINGS_ROOT, config.DONATE_DIR, config.THUMB_CACHE_DIR):
    assert Path(path).is_relative_to(root)
assert config.DB_PATH.is_file()
response = fixture.http.get('/api/yearbook/2026/stats', headers=auth(READER))
assert response.status_code == 200 and response.json()['revision'] == fixture.version
'''
    subprocess.run([sys.executable, '-c', script, str(tmp_path)], check=True, timeout=60,
                   cwd=Path(__file__).resolve().parents[1], env=dict(os.environ, BOTERO_CONFIG=str(tmp_path / 'absent')))


def test_deterministic_complete_packages(fixture, tmp_path):
    assert sample.Fixture(tmp_path / 'second').releases == fixture.releases
    for edition in ('a', 'b'):
        fixture.apply(edition)
        with open_edition(sample.READER) as book:
            assert book.info.format == 3 and book.info.revision == fixture.version
            assert set(book.gate.authors) < set(book.gate.people) and book.person == 'guest'
            for name in book.info.files:
                assert book._file(name)
            meta = Edition.model_validate(book.json('book.json'))
            assert meta.revision == fixture.version and tuple(meta.chapters) == PAGES
            assert meta.cutoff_ms == book.info.cutoff_ms
            for key in STORED:
                assert ChapterContent.model_validate(book.json(f'chapters/{key}.json')).key == key
            museum = [Item.model_validate(item) for item in book.json('museum.json')]
            word = book.json('chapters/A07.json')['blocks'][0]['items'][0]
            for item in [Item.model_validate(word), *museum]:
                detail = ChapterContent.model_validate(book.json(f'entries/{item.entry}.json'))
                assert detail.key == ('T05' if item.image else 'T04')
            assert book.json('images.json') == []
            for key in (*fixture.people.values(), 'guest', 'public'):
                assert book.json(f'questions/{key}.json') == book.json(f'souvenirs/{key}.json') == []


def test_speakers_and_non_speakers(fixture):
    names, summaries, mine = {}, {}, {}
    totals = set()
    for uid in sample.ACCOUNTS.values():
        with open_edition(uid) as book:
            data = PersonalContent.model_validate(book.personal())
            assert tuple(page.key for page in data.pages) == REPORT
            assert book.json(f'usage/{book.person}.json') == {}
            names[uid] = data.nickname
            clip, = book.info.clips
            mine[uid] = {m.id for m in book.replay(clip).messages if m.is_me}
            if uid == sample.READER:
                assert not data.nickname and not data.avatar and not data.pages[-1].blocks
                assert '群体视角' in data.pages[1].lead
            else:
                summaries[uid] = {i.key: int(i.value) for i in data.pages[-1].blocks[0].items}
            totals.add(sum(day.messages for day in book.stats(1, 100).items))
    assert names[sample.AUTHOR] == names[sample.OTHER] != ''
    assert mine[sample.AUTHOR] and mine[sample.OTHER] and mine[sample.AUTHOR].isdisjoint(mine[sample.OTHER])
    assert not any(mine[uid] for uid in (sample.READER, sample.SINGLE, sample.IMAGE))
    assert summaries[sample.SINGLE]['messages'] == 1 and summaries[sample.SINGLE]['characters'] > 0
    assert summaries[sample.IMAGE] == dict(messages=2, days=1, characters=0, stickers=2)
    assert summaries[sample.HIGH]['messages'] > 100_000
    assert totals == {sum(row['messages'] for row in summaries.values())}


def test_activation_fault_and_recovery(fixture):
    with sample.client(app) as http:
        stats = '/api/yearbook/2026/stats'
        assert http.get('/yearbook/2026').status_code == 302
        assert http.get(stats).status_code == 401
        avatar = sample.read(fixture.folder / ('people/' + fixture.people[sample.IMAGE] + '.json'))['avatar']
        assert http.get(avatar, headers=sample.auth(sample.IMAGE)).status_code == 200
        assert http.get(avatar, headers=sample.auth(sample.READER)).status_code == 404
        initial = read_gate(fixture.root)
        serial = initial.serial
        for command, status in [('inactive', 404), ('a', 200), ('fault', 503), ('recover', 200),
                                ('suspend', 404), ('restore', 200), ('b', 200)]:
            fixture.apply(command)
            result = http.get(stats, headers=sample.auth(sample.READER))
            assert result.status_code == status
            if status == 200:
                assert result.json()['revision'] == fixture.version
            if status != 503:
                gate = read_gate(fixture.root)
                assert gate.serial > serial
                serial = gate.serial
                if status == 404:
                    assert gate.active is None and not gate.people and not gate.authors
        assert initial.active != fixture.version
        assert set(initial.people.values()).isdisjoint(fixture.people.values())


def test_replace_resigns_only_allowed_files(fixture):
    before = read_gate(fixture.root)
    entry = 'exports/' + '2' * 32
    media = 'questions/media/' + '3' * 32
    fixture.apply('suspend')
    fixture.replace(entry, b'export')
    assert read_gate(fixture.root).active is None
    fixture.apply('restore')
    serial = read_gate(fixture.root).serial
    fixture.replace_many({
        media: b'question',
        'souvenirs/public.json': [{'label': '纪念'}],
        'questions/public.json': [{'kind': 'D01'}],
    })
    assert read_gate(fixture.root).serial == serial + 1
    with pytest.raises(ValueError):
        fixture.replace_many({media: b'changed', '../gate.json': b'x'})
    assert (fixture.folder / media).read_bytes() == b'question'
    assert read_gate(fixture.root).serial == serial + 1
    asset = '4' * 32
    raw = (fixture.folder / 'media' / fixture.originals[0].split('/')[-1]).read_bytes()
    fixture.replace('media/' + asset, raw)
    fixture.replace('usage/guest.json', dict(key='C02', title='工作报告', blocks=[
        dict(key='mine', items=[dict(label='落日', image=sample.p0.MEDIA + asset)])]))
    with open_edition(sample.READER) as book:
        assert book.media(asset) == (raw, 'image/png')
        assert book.gate.manifest_sha256 != before.manifest_sha256 and book.gate.active == before.active
        assert book._file(entry) == b'export' and book._file(media) == b'question'
        assert book.json('souvenirs/public.json') == [{'label': '纪念'}]
        assert book.json('questions/public.json') == [{'kind': 'D01'}]
    for name in ('../gate.json', 'manifest.json', 'work.db', 'people/public.json', 'questions/../book.json',
                 'exports/../gate.json', 'exports/' + 'A' * 32, str(fixture.root / 'gate.json')):
        with pytest.raises(ValueError):
            fixture.replace(name, b'x')
    alias = fixture.folder / 'exports' / ('5' * 32)
    alias.hardlink_to(fixture.root / 'gate.json')
    with pytest.raises(ValueError):
        fixture.replace('exports/' + alias.name, b'x')
    alias.unlink()
    fixture.apply('b')
    with open_edition(sample.READER) as book:
        assert entry not in book.info.files and book.json('questions/public.json') == []
