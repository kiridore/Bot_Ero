"""ON-04：仅用临时 Git 对象和合成工作台，验证补充依据而非授权。"""
import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from scripts.yearbook import bot_book, desktop_edition, production, quiz_book
from scripts.yearbook.demo import create_demo
from scripts.yearbook.release import atomic, load
from scripts.yearbook.workspace import Workspace
from scripts.yearbook_history import generate
from test.test_yearbook_bot import START, repository
from webapp.yearbook.edition_models import ChapterContent

CUTOFF = 1798536394000
LAST = (CUTOFF - START) // 1000
MENU = 'plugins/menu/bot_menu_text.py'


def test_cli_to_workbench_candidates_and_chapter_contract(tmp_path, monkeypatch):
    repo, app, output = tmp_path / 'main', tmp_path / 'client', tmp_path / '依据.json'
    repository(repo, [
        (-1, {MENU: 'BOT_MENU_TEXT="旧菜单 /旧指令"'}),
        (0, {'app': ''}),
        (1, {MENU: 'BOT_MENU_TEXT=f"{UNKNOWN} 不确定菜单"'}),
        (LAST, {MENU: 'BOT_MENU_TEXT=f"{NICKNAME}菜单 /打卡 https://example.invalid/page\\n旧站：/profile/trpg"',
                'core/config.py': 'BOTERO_VERSION="2.3.4"\n', 'private_name/file.py': 'SECRET_CODE\n'}),
        (LAST + 1, {MENU: 'BOT_MENU_TEXT="截止后菜单"'})])
    repository(app, [(LAST, {'lib/main.dart': 'SOURCE\n', 'pubspec.yaml': 'version: 1.0.0+2\n'})])
    dirty = repo / MENU
    dirty.parent.mkdir(parents=True)
    dirty.write_text('BOT_MENU_TEXT="未提交菜单"', encoding='utf8')
    script = Path(__file__).resolve().parents[1] / 'scripts/yearbook_history.py'
    subprocess.run([sys.executable, '-B', str(script), '--repo', repo, '--app-repo', app, '--output', output],
                   cwd=tmp_path, check=True)
    assert '未提交菜单' in dirty.read_text(encoding='utf8')
    raw = output.read_text(encoding='utf8')
    assert not any(s in raw for s in ('example.invalid', '/profile/', '不确定', '截止后', '未提交', 'private_name',
                                      'file.py', 'SECRET_CODE', 'SOURCE', 'BOT_MENU_TEXT', 'test@', 'verified'))
    sources = json.loads(raw)
    assert set(sources) == {'bot'} and set(sources['bot']) == {'history'}
    history = sources['bot']['history']
    assert history['main']['cutoff_ms'] == history['app']['cutoff_ms'] == CUTOFF
    assert history['main']['first_ms'] == START - 1000 and history['app']['first_ms'] == CUTOFF
    assert history['main']['head_ms'] == history['app']['head_ms'] == CUTOFF
    assert history['main']['days'] == {'2026-01-01': 1, '2026-12-29': 1}
    assert history['main']['last']['modules']['其他'] == 1
    assert history['app']['last']['languages'] == {'Dart': 1}
    assert history['app']['versions'][0]['version'] == '1.0.0+2'
    menus = [row['menu'] for row in history['main']['menus']]
    assert menus == ['旧菜单 /旧指令', '〔昵称〕菜单 /打卡 〔链接略〕\n旧站：〔链接略〕']

    # 演练原本只覆盖一天；只构建小埃篇和工作台核算汇总需要的题量。
    plan, run = create_demo(tmp_path / 'demo')
    stats = run / 'stats.json'
    atomic(stats, dict(load(stats), cutoff_ms=CUTOFF))

    def build(ctx):
        bot_book.build(ctx)
        quiz_book.build(ctx)

    monkeypatch.setattr(production, 'build', build)
    with closing(Workspace(plan, run, demo=True)) as work:
        result = desktop_edition.run_action(work, 'calculate', sources=output)
        candidates = Path(result['candidates'])
        signature, _, _ = desktop_edition.candidate_diff(work, candidates)
        desktop_edition.import_reviewed(work, candidates, signature)
        assert not any(work.approved().values())
        ctx = production._source(work, sources)
        bot_book.build(ctx)
        assert not ctx.chapters['C04']['blocks'] and not ctx.facts['bot_counts']
        assert bot_book.command_matcher(ctx)('/打卡', CUTOFF) is None
        assert ChapterContent.model_validate(ctx.chapters['C03']).blocks
        key = next(k for k, item in ctx.candidates.items() if item['text'] == menus[1])
        work.decide([key], ['excerpt'], 'approved')
        ctx = production._source(work, sources)
        bot_book.build(ctx)
        page = ChapterContent.model_validate(ctx.chapters['C04']).with_revision('a' * 32)
        assert [item.value for block in page.blocks for item in block.items] == [menus[1]]
        assert history['main']['head'] not in page.model_dump_json()


def test_untrusted_menu_or_version_never_becomes_source(tmp_path):
    repo, output = tmp_path / 'repo', tmp_path / 'new.json'
    menus = ['菜单 123456789', '菜单 user@example.invalid', '菜单 /tmp/secret', '菜单 C:\\private\\file',
             '菜单 print(123)', '菜单 foo.invalid', '菜单 localhost:8080', '其他回复']
    repository(repo, [(0, {'core/config.py': 'BOTERO_VERSION="private_id"'})] + [
        (i, {MENU: f'BOT_MENU_TEXT={text!r}'}) for i, text in enumerate(menus, 1)])
    generate(repo, output, cutoff_ms=CUTOFF + 987)
    history = load(output)['bot']['history']
    assert set(history) == {'main'} and history['main']['cutoff_ms'] == CUTOFF + 987
    assert not history['main']['menus'] and history['main']['versions'][0]['version'] == ''
    assert 'private_id' not in output.read_text(encoding='utf8')


def test_bad_inputs_never_replace_or_create_output(tmp_path):
    repo, output = tmp_path / 'main', tmp_path / 'new.json'
    repository(repo, [(LAST + 1, {'late.py': 'late'})])
    for ms in (CUTOFF - 1, CUTOFF + 1000):
        with pytest.raises(ValueError, match='17:26:34'):
            generate(repo, output, cutoff_ms=ms)
    for app in (repo, repo / 'app'):
        with pytest.raises(ValueError):
            generate(repo, output, app)
    linked = tmp_path / 'linked'
    subprocess.run(['git', '-C', repo, 'worktree', 'add', '--detach', '--no-checkout', linked], check=True)
    with pytest.raises(ValueError, match='独立仓库'):
        generate(repo, output, linked)
    with pytest.raises(ValueError):
        generate(repo, repo / 'output.json')
    with pytest.raises(ValueError, match='截止前'):
        generate(repo, output)
    assert not output.exists() and not (repo / 'output.json').exists()
    output.write_bytes(b'old')
    with pytest.raises(ValueError, match='不能覆盖'):
        generate(repo, output)
    assert output.read_bytes() == b'old'
