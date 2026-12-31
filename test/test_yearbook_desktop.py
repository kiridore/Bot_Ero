"""桌面演练：仅使用临时合成图、内存候选和不显示的 Tk 窗口。"""

import json
import threading
import time
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

tk = pytest.importorskip('tkinter')
from scripts.yearbook import desktop as ui
from scripts.yearbook.catalog import Catalog


def make_catalog(directory, count):
    (directory / 'identity.json').write_text(json.dumps({'fake': {'nickname': '虚构昵称'}}))
    (directory / 'stats.json').write_bytes(b'{}')
    for name in ('review_ids.txt', 'evidence.jsonl', 'media.jsonl', 'priority.jsonl'):
        (directory / name).write_bytes(b'')
    with (directory / 'messages.jsonl').open('w', encoding='utf8') as f:
        for i in range(count):
            parts = [dict(type='text', text=f'正文{i}')]
            if i % 2 == 0:
                parts.append(dict(type='image', key='1'))
            if i == 100:
                parts.append(dict(type='face', id='3'))
            row = dict(id=f'm{i}', sender='fake', bot=False, ms=i * 1000, break_before=i == 3, parts=parts)
            f.write(json.dumps(row) + '\n')
    catalog = Catalog(directory, directory)
    catalog.faces['m100', 2] = '[微笑]'
    return catalog


class FakeWorkspace:
    demo = True

    def __init__(self, directory):
        self.run_dir = directory
        self.progress = {}
        self.actions = []
        self.items = {}
        for category in ui.CATEGORIES:
            for i in range(53 if category == 'image' else 3):
                item = f'{category}:{i}'
                payload: dict = dict(text=f'原文 {i}', reason='推荐理由')
                if category == 'image':
                    payload.update(uses=100-i, quality='thumbnail' if i%2 else 'original', similar=['image:1'] if not i else [])
                if category == 'clip':
                    payload.update(start='m1', end='m4', highlights=['m1'])
                self.items[item] = dict(id=item, category=category, title=f'候选 {i}', deps=[], payload=payload,
                                        withdrawn=False, state='pending')
        self.catalog = make_catalog(directory, 6)
        self.path = directory / 'sample.gif'
        Image.new('RGB', (32, 20), 'red').save(self.path, save_all=True, append_images=[Image.new('RGB', (32, 20), 'blue')])

    def rows(self, category, status='', query='', sort='uses'):
        return [row.copy() for row in self.items.values() if row['category'] == category
                and (not status or row['state'] == status) and query in row['title']]

    def image_path(self, key):
        assert key.startswith(('image:', 'evidence:'))
        return self.path

    def detail(self, key):
        if key == 'evidence:near':
            return dict(id=key, category='evidence', title='临时取证图', payload={})
        return self.items[key]

    def impact(self, ids):
        return [*ids, 'clip:1 · 引用图片', 'game:2 · 题面引用，未选入']

    def pending_summary(self):
        return ['待完成操作：撤下', '直接对象：clip:0']

    def save_progress(self, value):
        self.progress = value.copy()

    def load_progress(self):
        return self.progress.copy()

    def choose(self, ids, decision):
        self.actions.append((ids, decision))
        for item in ids:
            self.items[item]['state'] = decision

    def group(self, ids):
        self.actions.append(('group', ids))

    def scene(self, key, extra=0):
        assert extra in (0, 20)
        if key.startswith('recovery:'):
            return [dict(id='near', inside=True, time='12:00', nickname='虚构昵称', text='核查原图',
                         images=['evidence:near'], break_before=True)]
        return self.catalog.scene(self.items[key], extra)

    def range(self, key, start, end, highlights):
        self.actions.append((key, start, end, highlights))

    def versions(self):
        return []

    def generate(self):
        self.actions.append('generate')
        return 'synthetic'

    def activate(self, revision):
        self.actions.append(('activate', revision))


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def button(parent, text):
    return next(w for w in widgets(parent) if isinstance(w, ui.ttk.Button) and w['text'] == text)


def _tk_root():
    try:
        return tk.Tk()
    except tk.TclError as exc:
        if 'no display name' in str(exc) or "couldn't connect to display" in str(exc):
            pytest.skip(f'需要本机 Tk 显示环境：{exc}')
        raise


@pytest.fixture(scope='module')
def root():
    root = _tk_root()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def app(tmp_path, monkeypatch, root):
    errors = []
    root.report_callback_exception = lambda kind, err, tb: errors.append(err)
    monkeypatch.setattr(ui.messagebox, 'askokcancel', lambda *args, **kwargs: True)
    try:
        desktop = ui._Desktop(root, FakeWorkspace(tmp_path))
        root.update()
        yield desktop
        assert not errors
    finally:
        for child in root.winfo_children():
            child.destroy()
        root.update()


def select(combo, value):
    combo.current(combo['values'].index(value))
    combo.event_generate('<<ComboboxSelected>>')
    combo.update()


def choose(app, item):
    select(app.categories, ui.CATEGORIES[item.split(':')[0]])
    app.queue.selection_set(item)
    app.root.update()
    assert app.current == item


def test_real_demo_reopen_select_generate_activate_and_withdraw(root, monkeypatch):
    import socket
    import sys
    from scripts import review_yearbook
    from scripts.yearbook.workspace import Workspace

    errors, opened = [], []
    monkeypatch.setattr(sys, 'argv', ['review_yearbook.py', 'demo'])
    monkeypatch.setattr(tk, 'Tk', lambda: root)
    monkeypatch.setattr(root, 'destroy', lambda: None)
    monkeypatch.setattr(socket.socket, 'bind', lambda *a: pytest.fail('演练不得开监听'))
    monkeypatch.setattr(ui.messagebox, 'askokcancel', lambda *a, **kw: True)
    monkeypatch.setattr(ui.messagebox, 'askyesno', lambda *a, **kw: len(opened) == 1)
    monkeypatch.setattr(ui, '_confirm', lambda *a: True)

    def run(window, work):
        assert window is root and isinstance(work, Workspace) and work.demo
        try:
            window.withdraw()
            window.report_callback_exception = lambda kind, err, tb: errors.append(err)
            d = ui._Desktop(window, work)
            window.update()
            opened.append(work.run_dir)

            def click(label, parent=window):
                button(parent, label).invoke()
                window.update()
                assert not errors

            clip = work.rows('clip')[0]['id']
            if len(opened) == 2:
                assert opened[0] == opened[1] and d.current == clip
                assert d.visible[clip]['state'] == 'approved' and 'purpose' not in work.load_progress()
                assert all(ids == [clip] for ids in work.approved().values())
                assert len(work.rows('image', 'rejected')) == 1
                assert d.revision.get() == '' and len(d.revision['values']) == 1
                d.revision.current(0)
                click('启用所选包')
                assert work.publisher.gate()['active'] == d.revision.get()
                click('停供')
                assert not work.publisher.gate()['active']
                click('启用所选包')
                click('撤下')
                assert not work.publisher.gate()['active'] and not work.preview()['clips']
                return
            click('批次核验')
            click('关闭报告', window.grab_current())
            click('邻近依据')
            click('关闭现场', window.grab_current())
            click('核实无关')
            assert work.rows('recovery')[0]['state'] == 'approved'
            choose(d, work.rows('word')[0]['id'])
            click('跳过')
            click('排除')
            assert len(work.rows('word', 'rejected')) == 1
            assert len(work.rows('word', 'pending')) == 1 and not any(work.approved().values())
            keys = [r['id'] for r in work.rows('image') if r['payload']['frames'] == 1]
            choose(d, keys[0])
            click('设为重点')
            assert keys[0] in work.manual
            click('取消手动重点')
            assert keys[0] not in work.manual
            d.quality.set('原件')
            click('筛选')
            click('仅选本页')
            third = next(k for k in d.checked if k not in keys)
            monkeypatch.setattr(d.queue, 'identify_column', lambda x: '#1')
            monkeypatch.setattr(d.queue, 'identify_row', lambda y: third)
            d.tick(SimpleNamespace(x=0, y=1))
            window.update()
            assert d.checked == set(keys)
            click('并排比较')
            click('归并正在比较的两张图', window.grab_current())
            assert len(work.store.resolutions('family')) == 2
            click('重置')
            choose(d, clip)
            click('起止与精彩点')
            scene = window.grab_current()
            table = next(w for w in widgets(scene) if isinstance(w, ui.ttk.Treeview))
            for idx, label in [(1, '设为起点'), (5, '设为终点'), (2, '切换精彩点')]:
                table.selection_set(str(idx))
                click(label, scene)
            click('保存范围', scene)
            assert not any(work.approved().values())
            click('选入')
            assert all(ids == [clip] for ids in work.approved().values())
            assert all(row['state'] == 'pending' for row in work.rows('image'))
            before = work.preview()['clips'][0]['messages']
            assert sum(p['kind'] == 'image' for m in before for p in m['parts']) == 3
            excluded = work.scene(clip)[1]['images'][0]
            choose(d, excluded)
            click('排除')
            assert work.rows('clip')[0]['state'] == 'changed' and not work.preview()['clips']
            choose(d, clip)
            click('选入')
            preview = work.preview()
            replay = preview['clips'][0]
            messages = replay['messages']
            assert len(messages) == 5 and messages[1]['id'] in replay['highlights']
            assert all(m['is_me'] is False for m in messages)
            assert [p['kind'] for p in messages[1]['parts']] == ['text']
            assert [m['parts'][-1]['kind'] for m in messages[2:]] == ['image', 'image', 'missing']
            assert messages[0]['parts'][0]['kind'] == 'text'
            assert messages[2]['parts'][0]['target'] == messages[1]['id']
            with monkeypatch.context() as mp:
                mp.setattr(work, 'preview', lambda: preview)
                for name in ('detail', 'image_path', 'avatar_bytes'):
                    mp.setattr(work, name, lambda *a: pytest.fail('读者预览不得反查制作库'))
                click('读者预览')
                reader = window.grab_current()
                menu = next(w for w in widgets(reader) if isinstance(w, ui.ttk.Treeview))
                menu.selection_set('0')
                window.update()
                picker = next(w for w in widgets(reader) if isinstance(w, ui.ttk.Combobox))
                image = messages[3]['parts'][-1]
                for label, url in [('头像', messages[3]['avatar']), ('大图', image['media']), ('缩略图', image['thumb'])]:
                    picker.current(next(i for i, text in enumerate(picker['values'])
                                        if text.startswith('#4 ') and text.endswith(label)))
                    click('逐帧核查', reader)
                    view = window.grab_current()
                    canvas = next(w for w in widgets(view) if isinstance(w, tk.Canvas))
                    click('原尺寸', view)
                    with Image.open(BytesIO(preview['media'][url])) as expected:
                        for frame in range(getattr(expected, 'n_frames', 1)):
                            if frame:
                                click('下一帧', view)
                            expected.seek(frame)
                            photo = canvas.itemcget(canvas.find_all()[0], 'image')
                            assert canvas.tk.call(photo, 'get', 45, 42) == expected.convert('RGB').getpixel((45, 42))
                    click('关闭图片', view)
                menu.selection_set('stats')
                window.update()
                assert button(reader, '逐帧核查').instate(['disabled'])
                click('关闭预览', reader)
            assert preview['allowed'] == dict.fromkeys(('replay', 'excerpt', 'game', 'share', 'offline'), 1)
            assert not work.versions()
            click('生成新包')
            assert not work.publisher.gate()['active']
            package = work.publisher.releases / d.revision.get()
            generated = json.loads(next((package / 'clips').glob('*.json')).read_bytes())
            assert ui._preview_text(generated) == ui._preview_text(replay)
            assert sorted(p.read_bytes() for p in (package / 'media').iterdir()) == sorted(preview['media'].values())
        finally:
            for child in window.winfo_children():
                child.destroy()

    monkeypatch.setattr(ui, 'run', run)
    review_yearbook.main()
    assert len(opened) == 2 and not opened[0].exists() and not errors


def test_desktop_legacy_progress_and_immediate_close_after_selection(root, tmp_path):
    from contextlib import closing
    from scripts.yearbook.demo import create_demo
    from scripts.yearbook.workspace import Workspace

    source = create_demo(tmp_path)
    with closing(Workspace(*source, demo=True)) as work:
        clip = work.rows('clip')[0]['id']
        other = 'clip:custom-other'
        work.range(clip, 'm1', 'm5', ['m2'])
        path = tmp_path / 'extra.json'
        path.write_text(json.dumps(dict(batch=work.catalog.signature, items=[
            dict(category='clip', id='other', anchors=['m0', 'm1'])])))
        work.import_candidates(path)
        work.decide([clip], ['replay'], 'approved')
        work.decide([other], ['excerpt'], 'approved')
        work.save_progress(dict(category='clip', status='approved', purpose='excerpt', anchor=other))
        before = work.store.statuses()
    with closing(Workspace(*source, demo=True)) as work:
        d = ui._Desktop(root, work)
        try:
            root.update()
            assert list(d.visible) == [clip] and d.current == clip and d.status.get() == '已选入'
            assert d.visible[clip]['payload']['highlights'] == ['m2']
            assert work.store.statuses() == before and 'purpose' not in work.load_progress()
            select(d.status, '全部状态')
            choose(d, other)
            assert d.queue.set(other, '状态') == '未选入'
            root.after_idle(lambda: button(root.grab_current(), '确认选入').invoke())
            button(root, '选入').invoke()
            root.tk.call(root.protocol('WM_DELETE_WINDOW'))
        finally:
            for child in root.winfo_children():
                child.destroy()
    with closing(Workspace(*source, demo=True)) as work:
        assert set(work.approved()['replay']) == {clip, other}
        assert not work.versions() and not work.publisher.gate()['active']


def test_desktop_editor_controls_at_minimum_width(app):
    root = app.root
    root.geometry('1100x660')
    root.attributes('-alpha', 0)
    root.deiconify()
    try:
        choose(app, 'image:0')
        assert '素材编辑工作台' in root.title()
        assert not hasattr(app, 'purpose') and '未选入' in app.status['values']
        labels = {w['text'] for w in widgets(root) if isinstance(w, (ui.ttk.Button, ui.ttk.Label))}
        assert not labels.intersection({'名单与展示', '回放进度', '选入回放', '用途'})
        assert [w['text'] for w in widgets(root) if isinstance(w, ui.ttk.Checkbutton)] == ['仅有相似候选']
        assert [w for w in widgets(root) if isinstance(w, ui.ttk.Treeview)] == [app.queue]
        for label in ('批次核验', '导入候选', '读者预览', '生成新包', '启用所选包', '停供', '重置',
                      '并排比较', '确认归并', '排除', '选入'):
            control = button(root, label)
            assert control.winfo_ismapped() and control.winfo_width() >= control.winfo_reqwidth(), label
        x, y, width, height = app.queue.bbox('image:0', '#1')
        app.queue.event_generate('<Button-1>', x=x + width // 2, y=y + height // 2)
        root.update()
        assert app.checked == {'image:0'}
        for category in ('clip', 'image', 'word', 'fun', 'award', 'game', 'bot'):
            app.w.items[category + ':1']['state'] = 'approved'
            app.w.items[category + ':2']['state'] = 'rejected'
            choose(app, category + ':0')
            assert not app.checked and '立即保存' in app.scope['text']
            assert '用途' not in app.guide['text'] + app.scope['text']
            assert not any('站内回放' in w['values'] for w in widgets(root) if isinstance(w, ui.ttk.Combobox))
            for label in ('选入', '排除', '跳过', '撤下', '取消排除', '取消选入'):
                control = button(root, label)
                assert control.winfo_ismapped() and control.winfo_width() >= control.winfo_reqwidth(), (category, label)
            if category == 'clip':
                assert button(root, '起止与精彩点').winfo_ismapped()
    finally:
        root.withdraw()
        root.attributes('-alpha', 1)


def test_desktop_image_exceptions_do_not_restore_withdrawn_material(app, monkeypatch):
    confirm = Mock(return_value=True)
    monkeypatch.setattr(ui, '_confirm', confirm)
    app.w.items['image:1'].update(withdrawn=True, state='rejected')
    app.w.items['image:2']['state'] = 'rejected'
    choose(app, 'image:0')
    with pytest.raises(ValueError, match='已排除'):
        app.apply('pending')
    app.select_page()
    with pytest.raises(ValueError, match='已永久撤下'):
        app.apply('pending')
    assert not app.w.actions
    confirm.assert_not_called()
    select(app.status, '已排除')
    assert app.current == 'image:1' and app.queue.set(app.current, '状态') == '已撤下'
    select(app.status, '全部状态')
    choose(app, 'image:1')
    with pytest.raises(ValueError, match='已永久撤下'):
        app.apply('approved')
    assert not app.w.actions


def test_desktop_checked_scope_filters_compare_frames_and_group(app, monkeypatch):
    choose(app, 'image:0')
    assert len(app.visible) == ui.PAGE
    button(app.root, '仅选本页').invoke()
    button(app.root, '下一页').invoke()
    assert len(app.visible) == 3 and not app.checked
    button(app.root, '上一页').invoke()
    monkeypatch.setattr(app.queue, 'identify_column', lambda x: '#1')
    monkeypatch.setattr(app.queue, 'identify_row', lambda y: f'image:{y}')
    for i in (0, 1, 2, 2):
        app.tick(SimpleNamespace(x=0, y=i))
        app.root.update()
    assert app.checked == {'image:0', 'image:1'}
    button(app.root, '并排比较').invoke()
    win = app.root.grab_current()
    canvases = [w for w in widgets(win) if isinstance(w, tk.Canvas)]
    assert len(canvases) == 2
    for canvas in canvases:
        canvas.event_generate('<Configure>')
    button(win, '原尺寸').invoke()
    canvas = canvases[0]

    def pixel():
        image = canvas.itemcget(canvas.find_all()[0], 'image')
        return canvas.tk.call(image, 'get', 0, 0)

    assert pixel() == (255, 0, 0)
    button(win, '下一帧').invoke()
    assert pixel() == (0, 0, 255)
    button(win, '上一帧').invoke()
    assert pixel() == (255, 0, 0)
    button(win, '放大').invoke()
    assert canvas.bbox('all')[2] - canvas.bbox('all')[0] > 32
    button(win, '关闭图片').invoke()
    assert not app.w.actions
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, '_confirm', confirm)
    button(app.root, '确认归并').invoke()
    assert not app.w.actions
    confirm.return_value = True
    button(app.root, '确认归并').invoke()
    assert app.w.actions == [('group', ['image:0', 'image:1'])]
    button(app.root, '仅选本页').invoke()
    app.quality.set('原件')
    app.minimum.set('95')
    button(app.root, '筛选').invoke()
    assert not app.checked and list(app.visible) == ['image:0', 'image:2', 'image:4']
    app.similar.set(True)
    button(app.root, '筛选').invoke()
    assert list(app.visible) == ['image:0']
    button(app.root, '仅选本页').invoke()
    button(app.root, '排除').invoke()
    assert app.w.actions[-1] == (['image:0'], 'rejected')
    summary, lines = confirm.call_args.args[2:]
    assert '1 项' in summary and '所有适用位置' in summary and 'image:0' in lines[0]
    assert '重新选片' in summary
    button(app.root, '取消排除').invoke()
    assert app.w.actions[-1] == (['image:0'], 'pending')
    button(app.root, '选入').invoke()
    assert app.w.actions[-1] == (['image:0'], 'approved')
    button(app.root, '取消选入').invoke()
    assert app.w.actions[-1] == (['image:0'], 'pending')
    assert '仍可随片段使用' in confirm.call_args.args[2]


def test_desktop_scene_extra_range_highlights_and_images(app):
    choose(app, 'clip:0')
    button(app.root, '起止与精彩点').invoke()
    win = app.root.grab_current()
    button(win, '查看前后各 20 条').invoke()
    table = next(w for w in widgets(win) if isinstance(w, ui.ttk.Treeview))
    assert len(table.get_children()) == 6 and '断点' in table.item('3', 'values')[0]
    table.selection_set('2')
    app.root.update()
    button(win, '核对图片').invoke()
    button(app.root.grab_current(), '关闭图片').invoke()
    assert app.root.grab_current() == win
    button(win, '设为起点').invoke()
    button(win, '切换精彩点').invoke()
    table.selection_set('3')
    button(win, '设为终点').invoke()
    assert not app.w.actions
    button(win, '保存范围').invoke()
    assert app.w.actions == [('clip:0', 'm2', 'm3', ['m2'])]


def test_desktop_evidence_picture_not_a_candidate(app):
    app.w.image_path = Mock(wraps=app.w.image_path)
    button(app.root, '邻近依据').invoke()
    app.root.update()
    scene = app.root.grab_current()
    button(scene, '核对图片').invoke()
    app.w.image_path.assert_called_once_with('evidence:near')
    view = app.root.grab_current()
    assert any(isinstance(w, tk.Canvas) for w in widgets(view))
    button(view, '关闭图片').invoke()
    button(scene, '关闭现场').invoke()


def test_desktop_scene_reads_only_visible_page_and_counts_without_reading(app, monkeypatch):
    catalog = app.w.catalog = make_catalog(app.w.run_dir, 205)
    app.w.items['clip:0']['payload'].update(start='m1', end='m203', highlights=['m1', 'm201'])
    data = catalog.path.read_bytes()
    reads = []

    class Reader(BytesIO):
        def readline(self, size=-1, /):
            line = super().readline(size)
            reads.append(json.loads(line)['id'])
            return line

    catalog.path = Mock()
    catalog.path.open.side_effect = lambda mode: Reader(data)
    choose(app, 'clip:0')
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, '_confirm', confirm)
    button(app.root, '选入').invoke()
    summary, lines = confirm.call_args.args[2:]
    assert '范围：m1 至 m203（203 条）' in lines and 'clip:0' in lines[0]
    assert '合格配图随片段' in summary and '不自动选入独立馆藏、整题' in summary and not app.w.actions
    assert not reads
    button(app.root, '起止与精彩点').invoke()
    win = app.root.grab_current()
    app.root.update()
    assert reads == [f'm{i}' for i in range(1, 51)]
    button(win, '下一页').invoke()
    app.root.update()
    button(win, '设为起点').invoke()
    button(win, '切换精彩点').invoke()
    button(win, '保存范围').invoke()
    assert app.w.actions == [('clip:0', 'm51', 'm203', ['m51', 'm201'])]
    assert reads == [f'm{i}' for i in range(1, 101)] and catalog.path.open.call_count == 2
    choose(app, 'image:1')
    reads.clear()
    catalog.path.reset_mock()
    button(app.root, '使用现场').invoke()
    win = app.root.grab_current()
    button(win, '下一页').invoke()
    app.root.update()
    table = next(w for w in widgets(win) if isinstance(w, ui.ttk.Treeview))
    assert '断点' in table.item('50', 'values')[0] and '[微笑]' in table.item('50', 'values')[3]
    assert reads == [f'm{i}' for i in range(0, 200, 2)] and catalog.path.open.call_count == 2
    button(win, '关闭现场').invoke()


def test_catalog_scene_slice_index_iteration_and_context(tmp_path):
    catalog = make_catalog(tmp_path, 205)
    scene = catalog.scene(dict(id='image:1', category='image', payload={}), 0)
    assert scene[-1]['id'] == 'm204' and [m['id'] for m in scene] == [f'm{i}' for i in range(0, 205, 2)]
    assert [m['id'] for m in scene[51:48:-1]] == ['m102', 'm100', 'm98']
    clip = dict(id='clip:1', category='clip', payload=dict(start='m3', end='m101'))
    extended = catalog.scene(clip, 20)
    assert not isinstance(extended, list)
    assert len(extended) == 122 and extended.position('m101') == 101
    assert [m['inside'] for m in extended[2:5]] == [False, True, True]
    assert [m['inside'] for m in extended[100:103]] == [True, True, False]


def test_desktop_skip_reject_resume_and_explicit_activation(app):
    choose(app, 'game:0')
    select(app.status, '未选入')
    app.root.after_idle(lambda: button(app.root.grab_current(), '确认排除').invoke())
    button(app.root, '排除').invoke()
    assert app.current == 'game:1'
    button(app.root, '跳过').invoke()
    assert app.current == 'game:2'
    assert app.w.actions == [(['game:0'], 'rejected')]
    app.w.progress['purpose'] = 'offline'
    for child in app.root.winfo_children():
        child.destroy()
    other = ui._Desktop(app.root, app.w)
    assert other.current == 'game:2' and not other.checked
    assert other.status.get() == '未选入' and 'purpose' not in app.w.progress
    assert button(other.root, '选入')
    button(other.root, '生成新包').invoke()
    assert app.w.actions[-1] == 'generate'
    button(other.root, '启用所选包').invoke()
    assert app.w.actions[-1] == ('activate', 'synthetic')


def test_desktop_recompute_nonblocking_switch_clears_selection(app, monkeypatch):
    choose(app, 'image:0')
    app.select_page()
    release = threading.Event()

    def recompute():
        assert threading.current_thread() is not threading.main_thread()
        assert release.wait(2)
        app.w.run_dir = app.w.run_dir / 'second'
        app.w.progress = {}

    monkeypatch.setattr(app.w, 'recompute', recompute, raising=False)
    button(app.root, '重新复算').invoke()
    assert app.busy
    app.root.after_idle(release.set)
    until = time.monotonic() + 3
    while app.busy and time.monotonic() < until:
        app.root.update()
        time.sleep(.01)
    assert not app.busy and app.category == 'recovery' and not app.checked
    assert app.run_dir.name == 'second'


def test_desktop_preview_reads_only_reader_messages():
    clip = dict(highlights=['m2'], messages=[
        dict(id='m1', nickname='甲', ms=0, break_before=False, parts=[dict(kind='text', text='已裁剪原文')]),
        dict(id='m2', nickname='乙', ms=1000, break_before=True, parts=[dict(kind='reply', target='m1'),
             dict(kind='reply', target='outside'), dict(kind='image', animated=True, media='private')])])
    text = ui._preview_text(clip)
    assert '★ #2' in text and '已裁剪原文' in text and '回复 甲' in text and '动图' in text and '不连续' in text
    assert 'outside' not in text and 'private' not in text


def test_desktop_recovery_withdraw_and_interruption_confirmations(app, monkeypatch):
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, '_confirm', confirm)
    app.w.recover = Mock()
    app.w.reconcile = Mock()
    app.w.withdraw = Mock()
    button(app.root, '核实无关').invoke()
    app.w.recover.assert_not_called()
    confirm.return_value = True
    button(app.root, '核实无关').invoke()
    app.w.recover.assert_called_once_with(['recovery:0'])
    choose(app, 'clip:0')
    button(app.root, '撤下').invoke()
    app.w.withdraw.assert_called_once_with(['clip:0'])
    assert '所有关联位置' in confirm.call_args.args[2] and '部署主机停供' in confirm.call_args.args[2]
    confirm.return_value = False
    button(app.root, '核对中断撤下').invoke()
    assert confirm.call_args.args[3] == ['待完成操作：撤下', '直接对象：clip:0']
    app.w.reconcile.assert_not_called()
    confirm.return_value = True
    button(app.root, '核对中断撤下').invoke()
    app.w.pending_summary = Mock(side_effect=ValueError('无待完成变更'))
    confirm.reset_mock()
    with pytest.raises(ValueError, match='无待完成变更'):
        app.reconcile()
    confirm.assert_not_called()
    app.w.reconcile.assert_called_once_with()


def test_desktop_changes_and_withdraw_list_reverse_dependencies(app, monkeypatch):
    choose(app, 'image:0')
    app.checked = {'image:1', 'image:2'}
    lines = app.w.impact(['image:1', 'image:2'])
    button(app.root, '查看变化').invoke()
    win = app.root.grab_current()
    text = next(w for w in widgets(win) if isinstance(w, tk.Text)).get('1.0', 'end')
    assert all(line in text for line in lines) and 'image:0' not in text
    button(win, '关闭详情').invoke()
    confirm = Mock(return_value=False)
    monkeypatch.setattr(ui, '_confirm', confirm)
    button(app.root, '撤下').invoke()
    assert confirm.call_args.args[3] == lines and not app.w.actions
    button(app.root, '查看变化').invoke()
    button(app.root.grab_current(), '筛选本类待确认').invoke()
    assert app.status.get() == '待确认' and not app.checked


def test_desktop_visible_reader_preview_and_queue_guard(app):
    day = dict(day='2026-01-01', messages=1, speakers=1, partial=True, has_gap=True,
               clips=[dict(id='visible', label='已选回放')])
    msg = dict(id='first', ms=0, nickname='虚构昵称', is_me=False, break_before=False,
               parts=[dict(kind='text', text='读者可见')])
    app.w.preview = Mock(return_value=dict(stats=dict(items=[day], cutoff_ms=0), allowed={'replay': 1},
                                          clips=[dict(id='visible', highlights=[], messages=[msg])]))
    button(app.root, '读者预览').invoke()
    app.root.update()
    win = app.root.grab_current()
    box = next(w for w in widgets(win) if isinstance(w, tk.Text))
    assert '部分覆盖' in box.get('1.0', 'end')
    next(w for w in widgets(win) if isinstance(w, ui.ttk.Treeview)).selection_set('0')
    app.root.update()
    assert '读者可见' in box.get('1.0', 'end') and '推荐理由' not in box.get('1.0', 'end')
    win.destroy()
    choose(app, 'image:0')
    app.select_page()
    app.query.insert(0, '尚未应用')
    with pytest.raises(ValueError, match='筛选'):
        app.apply('approved')
    assert not app.checked and not app.w.actions
    app.reset()
    with pytest.raises(ValueError, match='不支持'):
        app.apply('recover')
    assert not app.w.actions
