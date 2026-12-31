"""只用合成演练工作区；不连站点、不读取机器人配置或真实资料。"""
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import review_yearbook
from scripts.yearbook import desktop_edition as editor, edition, workspace
from scripts.yearbook.demo import create_demo
from scripts.yearbook.quiz_book import picture
from scripts.yearbook.release import atomic, digest, public_image


@pytest.fixture
def work(tmp_path):
    with closing(workspace.Workspace(*create_demo(tmp_path), demo=True)) as w:
        yield w


def _candidates(w, *rows):
    path = w.work / 'candidates.json'
    atomic(path, {'batch': w.catalog.signature, 'items': rows})
    return path


def _candidate(key='question', **extra) -> dict:
    return dict(category='game', id=key, title='看图回忆', text='选项：清晨、傍晚。揭晓：清晨。',
                anchors=['m0', 'm1'], basis={'rules': '按北京时间', 'correct': 0}, **extra)


def test_import_diff_requires_unchanged_file_and_keeps_preexisting_denials(work):
    path = _candidates(work, _candidate())
    signature, summary, lines = editor.candidate_diff(work, path)
    assert '新增 1 项' in summary and '看图回忆' in lines[1]
    assert 'game:question' not in work.index
    path.write_bytes(path.read_bytes() + b' ')
    with pytest.raises(ValueError, match='核对期间'):
        editor.import_reviewed(work, path, signature)
    assert 'game:question' not in work.index
    work.import_candidates(path)
    assert not any(work.approved().values())
    work.decide(['game:question'], ['share'], 'rejected')
    work.decide(['game:question'], ['game'], 'approved')
    assert '未变化 1 项' in editor.candidate_diff(work, path)[1]
    row = _candidate()
    row['basis']['correct'] = 1
    path = _candidates(work, row)
    signature, summary, _ = editor.candidate_diff(work, path)
    assert '内容或依据变化 1 项' in summary
    editor.import_reviewed(work, path, signature)
    states = work.store.statuses()['game:question']
    assert states['game'] == 'changed' and states['share'] == 'rejected'
    assert work.detail('game:question')['state'] == 'rejected'
    assert not any(work.approved().values())


@pytest.mark.parametrize('change', ['规则', '身份', '依赖', '标题'])
def test_reimport_only_invalidates_affected_material(work, change):
    row, other = _candidate(), _candidate('other')
    other['anchors'] = ['m7']
    work.import_candidates(_candidates(work, row, other))
    work.choose(['game:question', 'game:other'], 'approved')
    if change == '规则':
        row['basis']['rules'] = '新窗口'
    elif change == '身份':
        work.identities['55501']['nickname'] = '新昵称'
    elif change == '依赖':
        row['deps'] = [work.rows('image')[0]['id']]
    else:
        row['title'] = '新题面'
    work.import_candidates(_candidates(work, row, other))
    assert work.detail('game:question')['state'] == 'changed'
    assert work.approved()['game'] == ['game:other']


def _word_samples():
    base = dict(category='word', text='待核对', anchors=['m1', 'm4'])
    return [
        dict(base, id='low', title='海浪', basis=dict(word='海浪', months=[1, 2] + [0] * 10)),
        dict(base, id='high', title='海岸', basis=dict(word='海岸', months=[11, 9] + [0] * 10)),
        dict(base, id='again', title='复读', anchors=['m1', 'm2', 'm3', 'm4'], basis=dict(mode='连续复读')),
        dict(base, id='group', title='复读', anchors=['m1', 'm3', 'm4'], basis=dict(mode='集体复读')),
        dict(base, id='line', title='原话', basis=dict(scope='本人完整句', quote_ids=['m1', 'm2', 'm3', 'm4', 'm5'])),
    ]


def test_word_frequency_uses_full_counts_not_anchor_samples(work):
    path = _candidates(work, *_word_samples())
    work.import_candidates(path)
    work.choose(['word:high'], 'approved')
    initial = work.store.revision
    rows = work.rows('word')
    assert [r['id'] for r in rows[:3]] == ['word:high', 'word:line', 'word:again']
    assert [r['frequency'] for r in rows] == [20, 5, 4, 3, 3, None, None]
    assert work.rows('word', status='approved') == rows[:1]
    approved = work.approved()
    assert all(approved[key] == ['word:high'] for key in ('excerpt', 'share', 'offline'))
    assert [r['id'] for r in work.rows('word', query='海', sort='title')] == ['word:high', 'word:low']
    assert work.store.revision == initial and '未变化 5 项' in editor.candidate_diff(work, path)[1]
    assert not any('frequency' in work.index[r['id']]['payload'] for r in rows)


def test_quotations_and_repetitions_are_not_word_families(work):
    work.import_candidates(_candidates(work, *_word_samples()))
    for suffix in ('again', 'group', 'line'):
        with pytest.raises(ValueError, match='词条'):
            work.group(['word:low', 'word:' + suffix])
    assert not work.store.resolutions('family')
    work.group(['word:high', 'word:low'])
    assert len(work.store.resolutions('family')) == 2


def test_rebuild_question_images_and_refuse_stale_choices(work):
    image = next(r['id'] for r in work.rows('image') if r['payload']['frames'] == 1)
    raw = public_image(work.image_bytes(image))[0]
    avatar = picture(public_image(work.avatar_bytes('55501'))[0])
    left, right, full = picture(raw, 'left'), picture(raw, 'right'), picture(raw)
    assert left and right
    q: dict = dict(variant='crop', image=digest(left), full=digest(full), choices=[dict(text='', image=digest(right))])
    row = dict(deps=[image], payload={'basis': {'question': q, 'proof': ['55501']}})
    assert [data for _, data in editor.question_pictures(work, row)] == [left, right, full]
    q['choices'][0]['image'] = '0' * 64
    with pytest.raises(ValueError, match='题图'):
        editor.question_pictures(work, row)
    q.update(variant='speaker', image='', full='', choices=[dict(text='青松', image=digest(avatar))])
    assert editor.question_pictures(work, row)[0][1] == avatar
    q['choices'][0]['image'] = '1' * 64
    with pytest.raises(ValueError, match='头像'):
        editor.question_pictures(work, row)


def test_group_review_counts_people_and_shows_transitive_exceptions(work):
    clip = work.rows('clip')[0]
    excluded = clip['deps'][0]
    work.choose([excluded], 'rejected')
    work.import_candidates(_candidates(work, _candidate(deps=[clip['id']])))
    row = work.detail('game:question')
    scope, lines = editor.selection_review(work, [row])
    assert '直接依据 2 条，发送者 2 人' in scope and excluded + ' · 已排除' in scope
    assert clip['id'] in scope and '未选入' in scope
    assert '揭晓：清晨' in lines[0] and 'correct' in lines[0]
    work.choose(['game:question'], 'approved')
    assert not work.approved()['game']


def test_selection_review_requires_clip_and_only_direct_images_for_structured_questions(work):
    clip = work.rows('clip')[0]
    key, photo = clip['id'], clip['deps'][0]
    work.choose([photo], 'rejected')
    work.decide([key], ['replay'], 'approved')  # 旧工作台只选过回放
    first = _candidate('annual-text', deps=[key])
    second = _candidate('annual-image', deps=[key, photo])
    first['basis']['question'] = dict(kind='D02', variant='text')
    second['basis']['question'] = dict(kind='D02', variant='image')
    work.import_candidates(_candidates(work, first, second, _candidate('annual-plain', deps=[key])))
    text, image, plain = [work.detail('game:annual-' + name) for name in ('text', 'image', 'plain')]
    scope, _ = editor.selection_review(work, [text])
    assert '依赖 1 项，未获准 0 项' in scope and photo not in scope
    scope, _ = editor.selection_review(work, [text, image])
    assert '依赖 2 项，未获准 1 项' in scope and photo + ' · 已排除' in scope
    scope, _ = editor.selection_review(work, [text, plain])
    assert photo + ' · 已排除' in scope and '未选入' in scope
    assert work.approved()['game'] == [key]
    work.choose([text['id'], image['id'], plain['id']], 'approved')
    assert set(work.approved()['game']) == {key, text['id']}
    work.withdraw([key])
    assert key + ' · 已撤下' in editor.selection_review(work, [text])[0]
    assert not work.approved()['game']


def _result(path, *, version='', candidates=''):
    return dict(summary='本机核验结果', path=str(path), version=version, candidates=str(candidates))


def test_cli_compare_import_and_four_independent_actions(tmp_path, monkeypatch, capsys):
    plan, run = create_demo(tmp_path)
    real = workspace.Workspace
    with closing(real(plan, run, demo=True)) as w:
        file = _candidates(w, _candidate())
    monkeypatch.setattr(workspace, 'Workspace', lambda p, r: real(p, r, demo=True))
    coordinate = Mock(return_value=_result(tmp_path, candidates=str(file)))
    monkeypatch.setattr(edition, 'coordinate', coordinate)

    def invoke(mode, *options):
        monkeypatch.setattr(sys, 'argv', ['review_yearbook.py', mode, str(plan), str(run), *map(str, options)])
        review_yearbook.main()
        return capsys.readouterr().out

    sources = tmp_path / 'sources.json'
    atomic(sources, {'bot': {}})
    assert '尚未导入' in invoke('calculate', '--sources', sources)
    assert coordinate.call_args.kwargs['sources'] == {'bot': {}}
    assert '新增 1 项' in invoke('compare', file)
    monkeypatch.setattr('builtins.input', lambda _: '')
    assert '取消' in invoke('import', file) and '新增 1 项' in invoke('compare', file)
    monkeypatch.setattr('builtins.input', lambda _: '确认导入')
    assert '已导入，未自动选入。请在工作台按类别核对，每项只需选一次。' in invoke('import', file)
    assert '未变化 1 项' in invoke('compare', file)
    with closing(real(plan, run, demo=True)) as w:
        assert not any(w.approved().values())
    coordinate.return_value = _result(tmp_path)
    assert '--host 127.0.0.1' in invoke('preview')
    revision = 'a' * 32
    coordinate.return_value = _result(tmp_path, version=revision)
    assert revision in invoke('generate')
    with pytest.raises(SystemExit):
        invoke('export', '--version', revision, '--target', tmp_path)
    coordinate.return_value = _result(tmp_path / 'out')
    assert '未上传、未启用' in invoke('export', '--version', revision, '--target', tmp_path / 'out')
    assert coordinate.call_args.kwargs == dict(version=revision, sources=None, target=tmp_path / 'out')
    assert [call.args[1] for call in coordinate.call_args_list] == ['calculate', 'preview', 'generate', 'export']
    atomic(sources, [])
    with pytest.raises(SystemExit):
        invoke('calculate', '--sources', sources)
    assert coordinate.call_count == 4


def test_tk_annual_diff_group_decisions_and_version_separation():
    # Windows 的 Tcl 在同一 pytest 进程第二次启动时可能无法读取主题文件。
    result = subprocess.run([sys.executable, '-m', 'test.test_yearbook_edition_desktop'],
                            cwd=Path(__file__).resolve().parents[1], timeout=40)
    if result.returncode == 77:
        pytest.skip('需要本机 Tk 显示环境')
    result.check_returncode()


def _tk_review(work, monkeypatch):
    from test.test_yearbook_desktop import _tk_root, button, choose, select, ui, widgets

    root = _tk_root()
    errors = []
    root.report_callback_exception = lambda kind, err, tb: errors.append(err)
    root.attributes('-alpha', 0)
    path = _candidates(work, _candidate(), _candidate('second'))
    revision = 'b' * 32
    calls = []

    def coordinate(w, action, **kwargs):
        assert w is work and threading.current_thread() != threading.main_thread()
        calls.append(action)
        return _result(work.work, version=revision if action == 'generate' else '', candidates=path)

    monkeypatch.setattr(edition, 'coordinate', coordinate)
    monkeypatch.setattr(ui.messagebox, 'askokcancel', lambda *a, **kw: True)
    show_confirm = ui._confirm
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, '_confirm', confirm)
    try:
        d = ui._Desktop(root, work)
        root.geometry('1100x660')
        root.update()

        def click(label):
            b = button(root.grab_current() or root, label)
            assert b.winfo_ismapped() and b.winfo_width() >= b.winfo_reqwidth(), label
            b.invoke()
            until = time.monotonic() + 5
            while d.busy and time.monotonic() < until:
                root.update()
                time.sleep(.01)
            root.update()
            assert not d.busy and not errors

        click('年度核算')
        assert 'game:question' not in work.index
        click('查看差异并导入')
        assert '新增 2 项' in confirm.call_args.args[2] and 'game:question' not in work.index
        confirm.return_value = True
        monkeypatch.setattr(ui.filedialog, 'askopenfilename', lambda **kw: str(path))
        click('导入候选')
        assert 'game:question' in work.index and not any(work.approved().values())
        choose(d, 'game:question')
        assert '按北京时间' in d.evidence.get('1.0', 'end')
        d.query.insert(0, '看图回忆')
        click('筛选')
        click('仅选本页')
        assert d.checked == {'game:question', 'game:second'}
        click('选入')
        summary, lines = confirm.call_args.args[2:]
        assert '2 项' in summary and '所有适用位置' in summary and '发送者 2 人' in lines[0]
        assert 'game:question' in lines[0] and 'game:second' in lines[1]
        assert set(work.approved()['game']) == {'game:question', 'game:second'}
        assert not d.checked and not work.approved()['share']
        rejected = d.current
        click('排除')
        click('仅选本页')
        with pytest.raises(ValueError, match='已排除'):
            d.apply('approved')
        with pytest.raises(ValueError, match='已选入'):
            d.apply('unselect')
        click('清空勾选')
        select(d.status, '已排除')
        click('取消排除')
        assert work.detail(rejected)['state'] == 'pending' and len(work.approved()['game']) == 1
        select(d.status, '已选入')
        click('取消选入')
        assert not any(work.approved().values())
        click('整本预览')
        text = next(w for w in widgets(root.grab_current()) if isinstance(w, ui.tk.Text))
        assert 'yearbook.group_id 与批次一致' in text.get('1.0', 'end') and 'yearbook.online' not in text.get('1.0', 'end')
        click('关闭结果')
        click('生成正式包')
        click('关闭结果')
        assert d.version.get() == revision and not d.revision.get() and not work.publisher.gate()['active']
        monkeypatch.setattr(ui.filedialog, 'asksaveasfilename', lambda **kw: str(work.plan.parent / 'delivery'))
        click('导出部署文件')
        click('关闭结果')
        assert calls == ['calculate', 'preview', 'generate', 'export'] and not work.publisher.gate()['active']

        image = next(r['id'] for r in work.rows('image') if r['payload']['frames'] == 1)
        raw = public_image(work.image_bytes(image))[0]
        item = _candidate('picture', deps=[image])
        item['basis']['question'] = dict(image=digest(picture(raw)), full='', choices=[])
        work.import_candidates(_candidates(work, item))
        d.reset()
        choose(d, 'game:picture')
        monkeypatch.setattr(ui, '_confirm', show_confirm)
        images = []

        def cancel_after_inspection():
            win = root.grab_current()
            try:
                box = next(w for w in widgets(win) if isinstance(w, ui.tk.Text))
                images.extend(box.image_names())
            finally:
                button(win, '取消').invoke()

        root.after_idle(cancel_after_inspection)
        click('选入')
        assert len(images) == 1 and work.detail('game:picture')['state'] == 'pending'
        _tk_overview(d, work, errors)
    finally:
        root.destroy()


def _tk_overview(d, work, errors):
    from test.test_yearbook_desktop import button, select, ui, widgets

    def mouse(widget):
        assert widget.winfo_ismapped() and widget.winfo_width() >= widget.winfo_reqwidth()
        for event in ('<Enter>', '<ButtonPress-1>', '<ButtonRelease-1>'):
            widget.event_generate(event, x=widget.winfo_width()//2, y=widget.winfo_height()//2)
        d.root.update()
        assert not errors

    def cards(category):
        select(d.categories, ui.CATEGORIES[category])
        mouse(button(d.root, '本页速览'))
        win = d.root.grab_current()
        result = [w for w in widgets(win) if isinstance(w, ui.ttk.Checkbutton)]
        assert len(result) == len(d.visible)
        return result

    def back():
        mouse(button(d.root.grab_current(), '返回列表'))
        assert not d.root.grab_current()

    before = work.store.statuses()
    select(d.categories, ui.CATEGORIES['clip'])
    assert '合格配图随片段' in d.guide['text'] and not button(d.root, '本页速览').winfo_ismapped()
    wall = cards('image')
    assert sum(bool(c['image']) for c in wall) == 3
    assert any('3 帧' in c['text'] for c in wall) and any('缺失' in c['text'] for c in wall)
    mouse(wall[0])
    assert d.checked == {next(iter(d.visible))}
    mouse(wall[0])
    assert not d.checked
    back()

    words = [dict(category='word', id=f'w{i}', title=f'合成词{i}', text='原写法', anchors=['m1']) for i in range(51)]
    award = dict(category='award', id='r01', title='R01 · 日出', text='共同获奖：青松、小舟。',
                 anchors=['m1', 'm2'], basis={'sample': 8})
    item = _candidate('annual-next')
    item['basis']['question'] = dict(kind='D02', prompt='下一句是什么？', choices=[{'text': '早安'}, {'text': '晚安'}],
                                     correct=1, reveal='发生在傍晚。')
    work.import_candidates(_candidates(work, *words, award, item))
    tiles = cards('word')
    assert len(tiles) == 50 and all('合成词50' not in c['text'] for c in tiles)
    mouse(tiles[0])
    mouse(tiles[1])
    assert all(c.instate(['selected']) for c in tiles[:2])
    canvas = next(w for w in widgets(d.root.grab_current()) if isinstance(w, ui.tk.Canvas))
    canvas.winfo_toplevel().geometry('800x360')
    d.root.update()
    tiles[0].event_generate('<MouseWheel>', delta=-120)
    d.root.update()
    assert canvas.yview()[0] > 0 and all(c.winfo_width() >= c.winfo_reqwidth() for c in tiles)
    back()
    assert len(d.checked) == 2 and all(d.queue.set(k, '勾选') == '☑' for k in d.checked)
    mouse(button(d.root, '下一页'))
    assert not d.checked and len(cards('word')) == 3
    back()
    work.import_candidates(_candidates(work, *_word_samples()))
    d.reset()
    d.root.update()
    assert d.word_kind.winfo_ismapped() and d.minimum.winfo_ismapped()
    assert d.queue.set('word:high', '频次') == '20'
    assert d.queue.set('word:0', '频次') == ''
    mouse(button(d.root, '仅选本页'))
    select(d.word_kind, '连续复读')
    assert not d.checked and list(d.visible) == ['word:again']
    select(d.word_kind, '集体复读')
    assert list(d.visible) == ['word:group']
    select(d.word_kind, '本人完整句')
    assert list(d.visible) == ['word:line']
    select(d.word_kind, '词条')
    d.minimum.set('10')
    mouse(button(d.root, '筛选'))
    assert list(d.visible) == ['word:high']
    d.resume()
    d.root.update()
    assert d.word_kind.get() == '词条' and d.minimum.get() == '10' and d.current == 'word:high'
    mouse(button(d.root, '重置'))
    assert len(d.rows) == 58 and not d.checked
    assert any('共同获奖：青松、小舟' in c['text'] and '有效样本 8 人' in c['text'] for c in cards('award'))
    back()
    assert any('D02 猜后续' in c['text'] and '1. 早安' in c['text'] and '答案：晚安' in c['text']
               and '揭晓：发生在傍晚。' in c['text'] for c in cards('game'))
    back()
    assert work.store.statuses() == before


if __name__ == '__main__':
    try:
        with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
            with closing(workspace.Workspace(*create_demo(Path(tmp)), demo=True)) as w:
                _tk_review(w, patch)
    except pytest.skip.Exception:
        sys.exit(77)
