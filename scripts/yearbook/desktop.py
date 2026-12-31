"""年报制作机的 Tk 入口。这里只保留界面状态，决定、裁剪和文件定位均交给工作区。"""

from __future__ import annotations

import json
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from scripts.yearbook import desktop_edition as edition
from scripts.yearbook.review import personal_quote
from scripts.yearbook.workspace import WORD_KINDS


CATEGORIES = {
    'recovery': '数据复核', 'clip': '聊天片段', 'image': '图片与表情包', 'word': '板油大辞典',
    'fun': '趣味统计', 'award': '年度奖项', 'game': '回忆挑战', 'bot': '小埃与文案',
}
BATCH = {'image', 'word', 'fun', 'award', 'game', 'bot'}
OVERVIEW_COLUMNS = {'image': 4, 'word': 4, 'award': 2, 'game': 1}
SELECTION_SCOPE = '确认后立即保存，对所有适用位置生效。'
CLIP_SCOPE = '合格配图随片段使用，不自动选入独立馆藏、整题或其他素材。'
GUIDES = {
    'recovery': '仅逐条核实邻近隔离。不能排除疑点时跳过；核实无关后仍须复算。',
    'clip': '核对起止、精彩点、断点、原话、引用和配图。' + CLIP_SCOPE + '片段或配图有变动时须重新选片。',
    'image': '核对各帧文字与使用现场。仅作片段配图无需单独选入；排除或取消排除后须重新选片。归并不代替选入。',
    'word': '词条按全年次数、复读按当轮条数、本人原话按出现次数。空白表示频次未知。只有词条可归并。',
    'fun': '核实样本、并列和依据；确认适合点名后再选入。',
    'award': '核对门槛、并列与实际成果；选入表示同意颁发。',
    'game': '核对题面、所有选项、答案与揭晓。请确认来源片段和题目直接引用的图片已选入。',
    'bot': '对照历史菜单、版本和实际玩法成果，确认完整文案。',
}
STATES = {'': '全部状态', 'pending': '未选入', 'approved': '已选入', 'rejected': '已排除', 'changed': '待确认'}
ORDER = {'uses': '按频次', 'quality': '按质量', 'similar': '按相似', 'title': '按标题'}
QUALITY = {'original': '原件', 'cache_copy': '同尺寸副本', 'thumbnail': '缩略图', 'market_preview': '商城预览', 'missing': '缺失'}
PAGE = 50
INK = '#20384a'
TEAL = '#116c67'
MUTED = '#586e7a'
PAPER = '#f2f6f7'


def _bar(parent):
    line = ttk.Frame(parent)
    line.pack(fill='x', pady=3)
    return line


def _button(parent, text, command, primary=False):
    button = ttk.Button(parent, text=text, command=command, style='Primary.TButton' if primary else 'TButton')
    button.pack(side='left', padx=(0, 4))
    return button


def _combo(parent, values, width):
    menu = ttk.Combobox(parent, values=tuple(values), state='readonly', width=width)
    menu.current(0)
    menu.pack(side='left', padx=(0, 4))
    return menu


def _key(mapping, combo):
    return next(k for k, label in mapping.items() if label == combo.get())


def _scroll(parent, widget):
    scroll = ttk.Scrollbar(parent, command=widget.yview)
    scroll.pack(side='right', fill='y')
    widget.configure(yscrollcommand=scroll.set)
    widget.pack(fill='both', expand=True)
    return widget


def _table(parent, columns, height=5):
    panel = ttk.Frame(parent)
    panel.pack(fill='both', expand=True)
    view = ttk.Treeview(panel, columns=[title for title, _ in columns], show='headings',
                        selectmode='browse', height=height)
    for title, width in columns:
        view.heading(title, text=title)
        view.column(title, width=abs(width), stretch=width < 0, anchor='w' if width < 0 else 'center')
    view.tag_configure('odd', background='#f4f8fa')
    view.tag_configure('outside', foreground=MUTED, background='#edf0f1')
    view.tag_configure('changed', foreground='#9c481a', background='#fff3df')
    return _scroll(panel, view)


def _text(parent, height=5):
    frame = ttk.Frame(parent)
    frame.pack(fill='both', expand=True)
    return _scroll(frame, tk.Text(frame, wrap='char', width=10, height=height, font='TkDefaultFont',
                                  foreground=INK, padx=10, pady=8, spacing3=4, relief='flat', undo=False))


def _show(box, text):
    box.configure(state='normal')
    box.delete('1.0', 'end')
    box.insert('end', text)
    box.configure(state='disabled')


def _dialog(parent, title, width, height):
    win = tk.Toplevel(parent, background=PAPER, padx=14, pady=12)
    win.title(title)
    win.transient(parent)
    win.geometry(f'{min(width, win.winfo_screenwidth()-36)}x{min(height, win.winfo_screenheight()-90)}')
    # 嵌套查看图片后，鼠标控制仍归还现场窗口，不能落回候选列表。
    previous = parent.grab_current()
    win.grab_set()
    win.focus_set()
    if previous:
        win.bind('<Destroy>', lambda e: previous.grab_set() if e.widget == win and previous.winfo_exists() else None)
    win.bind('<Escape>', lambda e: win.destroy())
    return win


def _thumbnail(parent, source, size):
    with Image.open(source, formats=('JPEG', 'PNG', 'GIF', 'WEBP', 'BMP')) as image:
        image.thumbnail(size)
        return ImageTk.PhotoImage(image, master=parent)


def _confirm(parent, title, summary, lines, *, pictures=None):
    win = _dialog(parent, title, 680, 420)
    ttk.Label(win, text=summary, wraplength=630, style='Title.TLabel').pack(fill='x', pady=(0, 10))
    ok = False

    def accept():
        nonlocal ok
        ok = True
        win.destroy()

    line = ttk.Frame(win)
    line.pack(side='bottom', fill='x', pady=(10, 0))
    _button(line, '取消', win.destroy)
    _button(line, '确认' + title, accept, True)
    box = _text(win)
    photos = []
    for i, text in enumerate(lines):
        box.insert('end', text + '\n')
        for label, source in pictures[i] if pictures else ():
            photos.append(_thumbnail(box, source, (160, 160)))
            box.insert('end', label + ' ')
            box.image_create('end', image=photos[-1])
            box.insert('end', '\n')
        box.insert('end', '\n')
    box.configure(state='disabled')
    win.wait_window()
    return ok


def _describe(row):
    p = row['payload']
    info = f"{row['title']}  ·  {row['id']}"
    if row['category'] == 'image':
        q = p.get('quality', '')
        info += f"  ·  {QUALITY.get(q, q)}  ·  {p.get('uses', 0)} 次"
    return info


def _image_panel(parent, label, source):
    """只解码正在核查的帧。每张图有独立的帧指针和缩放比例。"""
    panel = ttk.Frame(parent, padding=5)
    panel.pack(side='left', fill='both', expand=True)
    ttk.Label(panel, text=label, wraplength=450).pack(fill='x')
    if not source:
        ttk.Label(panel, text='无可核查的本地文件', foreground=MUTED).pack(pady=30)
        return
    image = Image.open(source, formats=('JPEG', 'PNG', 'GIF', 'WEBP', 'BMP'))
    panel.bind('<Destroy>', lambda e: image.close())
    count = getattr(image, 'n_frames', 1)
    position = 0
    zoom = 0.0
    info = ttk.Label(panel, foreground=MUTED)
    info.pack(fill='x', pady=4)
    controls = _bar(panel)
    canvas = tk.Canvas(panel, background='#e0e8eb', width=200, height=160, highlightthickness=0)
    horizontal = ttk.Scrollbar(panel, orient='horizontal', command=canvas.xview)
    horizontal.pack(side='bottom', fill='x')
    canvas.configure(xscrollcommand=horizontal.set)
    _scroll(panel, canvas)

    photo = None

    def draw(frame, scale):
        nonlocal position, zoom, photo
        frame = max(0, min(count - 1, frame))
        w, h = image.size
        fit = min(canvas.winfo_width() / w, canvas.winfo_height() / h, 1)
        factor = scale or fit
        # 限制放大产生的额外像素，不缩减原图可核查的分辨率。
        factor = min(factor, max(1, (12_000_000 / (w*h)) ** .5))
        size = max(1, round(w * factor)), max(1, round(h * factor))
        image.seek(frame)
        rendered = image.convert('RGBA').resize(size, Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(rendered, master=canvas)
        canvas.delete('all')
        canvas.create_image(max(0, (canvas.winfo_width()-size[0])//2),
                            max(0, (canvas.winfo_height()-size[1])//2), image=photo, anchor='nw')
        canvas.configure(scrollregion=canvas.bbox('all'))
        position, zoom = frame, factor
        duration = f"   ·   {image.info['duration']} 毫秒" if 'duration' in image.info else ''
        info.configure(text=f'{w} × {h}   ·   {factor:.0%}   ·   第 {frame+1} / {count} 帧{duration}')

    _button(controls, '上一帧', lambda: draw(position-1, zoom))
    _button(controls, '下一帧', lambda: draw(position+1, zoom))
    _button(controls, '缩小', lambda: draw(position, zoom / 1.4))
    _button(controls, '放大', lambda: draw(position, zoom * 1.4))
    _button(controls, '原尺寸', lambda: draw(position, 1.0))
    _button(controls, '适应窗口', lambda: draw(position, 0))
    canvas.bind('<Configure>', lambda e: draw(position, zoom))


def _images(parent, workspace, ids):
    return _image_window(parent, [(_describe(workspace.detail(key)), workspace.image_path(key)) for key in ids])


def _image_window(parent, sources):
    win = _dialog(parent, '逐帧核查' if len(sources) == 1 else '变体并排核查', 750 if len(sources) == 1 else 1200, 760)
    bottom = ttk.Frame(win)
    bottom.pack(side='bottom', fill='x')
    _button(bottom, '关闭图片', win.destroy)
    ttk.Label(bottom, text='请核查各帧的文字与身份信息。比较不会自动归并或授权。', foreground=MUTED).pack(side='left')
    for label, source in sources:
        _image_panel(win, label, source)
    return win, bottom


class _Scene:
    def __init__(self, desktop, row):
        self.desktop = desktop
        self.w = desktop.w
        self.item = row['id']
        self.edit = row['category'] == 'clip'
        self.messages = self.w.scene(self.item, extra=0 if self.edit else 20)
        self.highlights = set(row['payload'].get('highlights', []))
        self.evidence = row['payload'].get('text', '')
        self.start, self.end = row['payload'].get('start'), row['payload'].get('end')
        self.win = _dialog(desktop.root, '聊天范围' if self.edit else '使用现场与依据', 1000, 760)
        line = _bar(self.win)
        if self.edit:
            _button(line, '查看前后各 20 条', self.expand)
            _button(line, '设为起点', lambda: self.mark('start'))
            _button(line, '设为终点', lambda: self.mark('end'))
            _button(line, '切换精彩点', lambda: self.mark('highlight'))
            _button(line, '保存范围', self.save, True)
        _button(line, '关闭现场', self.win.destroy)
        self.hint = ttk.Label(self.win, foreground=TEAL, wraplength=920)
        self.hint.pack(fill='x', pady=4)
        footer = ttk.Frame(self.win)
        footer.pack(side='bottom', fill='x')
        nav = _bar(footer)
        _button(nav, '上一页', lambda: self.goto(self.page-1))
        _button(nav, '下一页', lambda: self.goto(self.page+1))
        self.number = ttk.Label(nav)
        self.number.pack(side='left', padx=10)
        self.pictures = _combo(nav, ['此条无图片'], 24)
        _button(nav, '核对图片', self.picture)
        self.message = _text(footer, 6)
        self.table = _table(self.win, [('范围 / 断点', 148), ('时间', 162), ('昵称', 128), ('消息', -330), ('图片', 52)])
        self.table.bind('<<TreeviewSelect>>', lambda e: self.read())
        self.page = -1
        self.goto(0)

    def expand(self):
        current = self.current()
        if not current:
            return
        anchor = current['id']
        self.messages = self.w.scene(self.item, extra=20)
        self.page = -1
        self.goto(self.messages.position(anchor) // PAGE, anchor)

    def current(self):
        selected = self.table.selection()
        return self.visible[int(selected[0])] if selected else None

    def bounds(self):
        return self.messages.position(self.start), self.messages.position(self.end)

    def goto(self, page, anchor=None):
        pages = max(1, (len(self.messages)+PAGE-1)//PAGE)
        page = min(max(page, 0), pages-1)
        start = page * PAGE
        if page != self.page:
            self.visible = dict(enumerate(self.messages[start:start+PAGE], start))
            self.page = page
        self.number.configure(text=f'第 {self.page+1} / {pages} 页，共 {len(self.messages)} 条')
        lo, hi = self.bounds() if self.edit else (0, len(self.messages)-1)
        note = '起止无效，请重新选择' if lo > hi else f'起点 {lo+1}  →  终点 {hi+1}，共 {hi-lo+1} 条'
        self.hint.configure(text=f'{note}  ·  灰色为范围外，仅供核实。保存后请核对配图并重新选入片段。' if self.edit
                            else '本机核实依据，不会扩大选用范围。')
        self.table.delete(*self.table.get_children())
        for i, m in self.visible.items():
            marks = ['断点'] if m['break_before'] else []
            if self.edit:
                marks += [label for yes, label in ((i == lo, '起'), (i == hi, '止'),
                                                   (m['id'] in self.highlights, '★')) if yes]
            outside = self.edit and not lo <= i <= hi
            self.table.insert('', 'end', iid=str(i), tags=('outside' if outside else 'odd' if i%2 else '',),
                              values=('  '.join(marks), m['time'], m['nickname'], m['text'][:160], len(m['images'])))
        if self.messages:
            target = str(next((i for i, m in self.visible.items() if m['id'] == anchor or not anchor and m['inside']), start))
            self.table.selection_set(target)
            self.table.see(target)
        else:
            _show(self.message, '无可展开的邻近记录。\n' + self.evidence)

    def mark(self, kind):
        current = self.current()
        if not current:
            return
        item = current['id']
        if kind == 'start':
            self.start = item
        elif kind == 'end':
            self.end = item
        else:
            self.highlights.symmetric_difference_update([item])
        self.goto(self.page, item)

    def read(self):
        m = self.current()
        if not m:
            return
        _show(self.message, f"{m['time']}    {m['nickname']}    ·    {m['id']}\n{m['text']}")
        self.pictures.configure(values=m['images'] or ['此条无图片'])
        self.pictures.current(0)

    def picture(self):
        current = self.current()
        if current and self.pictures.get() in current['images']:
            _images(self.win, self.w, [self.pictures.get()])

    def save(self):
        lo, hi = self.bounds()
        if lo > hi:
            raise ValueError('请选择有效的起点和终点。')
        stars = sorted((mid for mid in self.highlights if lo <= self.messages.position(mid) <= hi),
                       key=self.messages.position)
        if not messagebox.askokcancel('保存范围', f'保存第 {lo+1} 至 {hi+1} 条，保留范围内 {len(stars)} 个精彩点。'
                                      '\n范围外精彩点不保留；更改后须重新选入片段。', parent=self.win):
            return
        self.w.range(self.item, self.start, self.end, stars)
        self.win.destroy()
        self.desktop.reload(self.item)


def _preview_text(clip):
    # 只从裁剪后的读者消息解析引用；不能反查制作库补文或补图。
    messages = clip['messages']
    targets = {m['id']: f"{m['nickname']} (#{i})" for i, m in enumerate(messages, 1)}
    lines = ['── 片段开始 ──']
    for n, m in enumerate(messages, 1):
        if m['break_before']:
            lines.append('── 此处记录不连续 ──')
        stamp = datetime.fromtimestamp(m['ms']/1000, timezone(timedelta(hours=8)))
        mark = '★ ' if m['id'] in clip['highlights'] else ''
        lines.append(f"{mark}#{n}  {m['nickname']}  ·  {stamp:%Y-%m-%d %H:%M:%S}")
        parts = []
        for p in m['parts']:
            kind = p['kind']
            if kind == 'reply' and p['target'] in targets:
                parts.append(f"↳ 回复 {targets[p['target']]}：")
            elif kind in ('text', 'at', 'face'):
                parts.append(p.get('text') or '')
            elif kind == 'image':
                parts.append('〔动图〕' if p['animated'] else '〔图片〕')
            elif kind == 'missing':
                parts.append('〔历史图片缺失〕')
        lines.append(''.join(parts) + '\n')
    return '\n'.join(lines + ['── 片段结束 ──'])


def _preview(parent, data):
    win = _dialog(parent, '读者预览 · 只读裁剪结果', 1000, 710)
    line = _bar(win)
    _button(line, '关闭预览', win.destroy)
    ttk.Label(line, foreground=TEAL, text='仅预览统计和已选回放，不代入读者身份。预览不会生成或启用新包。').pack(side='left', padx=8)
    pictures = _bar(win)
    ttk.Label(pictures, text='本次回放画面').pack(side='left', padx=5)
    picker = _combo(pictures, ['请选择回放'], 46)
    assets = []

    def inspect():
        label, url = assets[picker.current()]
        _image_window(win, [(label, BytesIO(data['media'][url]))])

    inspect_button = _button(pictures, '逐帧核查', inspect)
    left = ttk.Frame(win)
    left.pack(side='left', fill='y', padx=(0, 10))
    menu = _table(left, [('统计 / 已选回放', -218)])
    text = _text(win)
    stats = data['stats']
    menu.insert('', 'end', iid='stats', values=('全部统计',))
    links = {link['id']: f"{day['day']}  {link['label']}" for day in stats.get('items', []) for link in day['clips']}
    for i, clip in enumerate(data['clips']):
        menu.insert('', 'end', iid=str(i), values=(links.get(clip['id'], f'回放 {i+1}'),))

    def select(event):
        key = menu.selection()[0]
        assets.clear()
        if key != 'stats':
            clip = data['clips'][int(key)]
            _show(text, _preview_text(clip))
            for n, m in enumerate(clip['messages'], 1):
                who = f"#{n} {m['nickname']}"
                if m.get('avatar'):
                    assets.append((f'{who} · 头像', m['avatar']))
                images = (p for p in m['parts'] if p['kind'] == 'image')
                for i, part in enumerate(images, 1):
                    assets.append((f'{who} · 图片 {i} · 大图', part['media']))
                    if part.get('thumb'):
                        assets.append((f'{who} · 图片 {i} · 缩略图', part['thumb']))
        elif 'items' in stats:
            cutoff = datetime.fromtimestamp(stats['cutoff_ms']/1000, timezone(timedelta(hours=8)))
            _show(text, f'群聊统计截止时间（北京时间）：{cutoff:%Y-%m-%d %H:%M:%S}\n\n' + '\n'.join(
                                  f"{day['day']}    {day['messages']} 条    {day['speakers']} 人    "
                                  + ('部分覆盖  ' if day['partial'] else '') + ('有断点' if day['has_gap'] else '')
                                  for day in stats['items']))
        else:
            _show(text, json.dumps(stats, ensure_ascii=False, indent=2))
        picker.configure(values=[label for label, _ in assets] or ['请选择回放' if key == 'stats' else '无图片'])
        picker.current(0)
        inspect_button.configure(state='normal' if assets else 'disabled')

    menu.bind('<<TreeviewSelect>>', select)
    menu.selection_set('stats')


class _Desktop:
    def __init__(self, root, workspace):
        self.root = root
        self.w = workspace
        self.busy = False
        self.current = ''
        self.category = ''
        self.checked = set()
        self.page = 0
        self.rows = []
        self.visible = {}
        self.root.title('板油 · 2026 年度回顾    /    本机素材编辑工作台')
        self.root.geometry(f'{min(1340, root.winfo_screenwidth()-36)}x{min(860, root.winfo_screenheight()-85)}')
        self.root.minsize(1100, 660)
        self.root.configure(background=PAPER, padx=12, pady=9)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', background=PAPER, foreground=INK, font='TkDefaultFont')
        style.configure('Title.TLabel', font='TkHeadingFont', foreground=TEAL)
        style.configure('Treeview', background='white', fieldbackground='white', rowheight=25)
        style.map('Treeview', background=[('selected', TEAL)], foreground=[('selected', 'white')])
        style.configure('TButton', width=0, padding=(8, 5), background='white')
        style.configure('Primary.TButton', background=TEAL, foreground='white')
        style.map('Primary.TButton', background=[('active', '#0d534f')])
        header = _bar(root)
        self.batch = ttk.Label(header, style='Title.TLabel', width=23)
        self.batch.pack(side='left')
        _button(header, '批次核验', self.report)
        _button(header, '导入候选', self.import_candidates)
        ttk.Label(header, text='   本机回放  ', foreground=MUTED).pack(side='left')
        _button(header, '读者预览', lambda: _preview(root, self.w.preview()))
        _button(header, '生成新包', self.generate)
        self.revision = ttk.Combobox(header, width=34)
        self.revision.pack(side='left', padx=4)
        _button(header, '启用所选包', self.activate, True)
        _button(header, '停供', self.suspend)
        annual = _bar(root)
        ttk.Label(annual, text='整本制作  ', style='Title.TLabel').pack(side='left')
        _button(annual, '补充依据…', self.pick_sources)
        self.sources = tk.StringVar(root)
        ttk.Entry(annual, textvariable=self.sources, state='readonly', width=12).pack(side='left', fill='x', expand=True)
        _button(annual, '清除', lambda: self.sources.set(''))
        for action in ('calculate', 'preview', 'generate'):
            _button(annual, edition.ACTIONS[action], lambda a=action: self.annual(a), action == 'calculate')
        ttk.Label(annual, text=' 正式版次 ').pack(side='left')
        self.version = ttk.Entry(annual, width=34)
        self.version.pack(side='left', padx=4)
        _button(annual, edition.ACTIONS['export'], lambda: self.annual('export'))
        self.notice = ttk.Label(root, foreground=MUTED)
        self.notice.pack(side='bottom', fill='x', pady=(8, 0))
        split = ttk.Panedwindow(root, orient='horizontal')
        split.pack(fill='both', expand=True, pady=5)
        left = ttk.Frame(split, padding=(0, 0, 9, 0))
        right = ttk.Frame(split, padding=(9, 0, 0, 0))
        split.add(left, weight=2)
        split.add(right, weight=3)
        self._queue(left)
        self._evidence(right)
        self.resume()

    def _queue(self, left):
        head = _bar(left)
        _button(head, '查看变化', self.changes)
        _button(head, '重新复算', self.recompute)
        _button(head, '核对中断撤下', self.reconcile)
        scene = _bar(left)
        ttk.Label(scene, text='类别').pack(side='left', padx=3)
        self.categories = _combo(scene, CATEGORIES.values(), 13)
        self.categories.bind('<<ComboboxSelected>>', self.change_queue)
        ttk.Label(scene, text='状态').pack(side='left', padx=3)
        self.status = _combo(scene, STATES.values(), 10)
        filters = _bar(left)
        self.order = _combo(filters, ORDER.values(), 7)
        ttk.Label(filters, text='搜索').pack(side='left', padx=3)
        self.query = ttk.Entry(filters, width=10)
        self.query.pack(side='left', fill='x', expand=True, padx=(0, 5))
        _button(filters, '筛选', self.filter)
        _button(filters, '重置', self.reset)
        self.frequency_filters = ttk.Frame(left)
        self.word_kind = _combo(self.frequency_filters, ['全部类型', *WORD_KINDS], 13)
        self.word_kind.pack_forget()
        ttk.Label(self.frequency_filters, text='至少出现').pack(side='left')
        self.minimum = ttk.Spinbox(self.frequency_filters, from_=0, to=9999999, width=6)
        self.minimum.pack(side='left', padx=3)
        ttk.Label(self.frequency_filters, text='次    ').pack(side='left')
        self.image_filters = ttk.Frame(self.frequency_filters)
        self.quality = _combo(self.image_filters, ['全部质量'], 13)
        self.similar = tk.BooleanVar(left)
        ttk.Checkbutton(self.image_filters, text='仅有相似候选', variable=self.similar, command=self.filter).pack(side='left')
        for combo in [self.status, self.order, self.quality, self.word_kind]:
            combo.bind('<<ComboboxSelected>>', self.filter)
        self.minimum.configure(command=self.filter)
        for field in (self.query, self.minimum):
            field.bind('<Return>', self.filter)
        self.batch_bar = ttk.Frame(left)
        _button(self.batch_bar, '仅选本页', self.select_page)
        _button(self.batch_bar, '清空勾选', self.clear)
        self.selected = ttk.Label(self.batch_bar, foreground=TEAL)
        self.selected.pack(side='left', padx=5)
        self.overview_button = _button(self.batch_bar, '本页速览', self.overview)
        self.group_button = _button(self.batch_bar, '确认归并', self.group)
        nav = ttk.Frame(left)
        nav.pack(side='bottom', fill='x', pady=(5, 0))
        _button(nav, '上一页', lambda: self.display(self.page-1))
        _button(nav, '下一页', lambda: self.display(self.page+1))
        self.page_number = ttk.Spinbox(nav, from_=1, width=5)
        self.page_number.pack(side='left', padx=4)
        _button(nav, '跳页', lambda: self.display(int(self.page_number.get())-1))
        self.total = ttk.Label(nav, foreground=MUTED)
        self.total.pack(side='left', padx=4)
        self.list_area = ttk.Frame(left)
        self.list_area.pack(fill='both', expand=True)
        self.queue = _table(self.list_area, [('勾选', 49), ('候选', -145), ('频次', 58), ('质量', 90), ('相似', 50), ('状态', 72)], 6)
        self.queue.bind('<<TreeviewSelect>>', self.choose)
        self.queue.bind('<Button-1>', self.tick)
        self.queue.bind('<space>', lambda event: self.toggle(self.current))

    def _evidence(self, right):
        self.heading = ttk.Label(right, style='Title.TLabel', wraplength=510)
        self.heading.pack(fill='x', pady=5)
        self.guide = ttk.Label(right, wraplength=500, foreground=MUTED)
        self.guide.pack(fill='x', pady=5)
        self.actions = _bar(right)
        self.image = ttk.Label(right, anchor='center', cursor='hand2')
        self.image.bind('<Button-1>', lambda e: _images(self.root, self.w, [self.current]))
        bottom = ttk.Frame(right)
        bottom.pack(side='bottom', fill='x')
        self.scope = ttk.Label(bottom, foreground=TEAL)
        self.scope.pack(fill='x', pady=3)
        self.decisions = _bar(bottom)
        self.evidence = _text(right, 7)

    def resume(self):
        self.run_dir = self.w.run_dir
        self.batch.configure(text=('合成演练' if self.w.demo else '本机复核') + '  /  ' + self.run_dir.name[:10])
        saved = self.w.load_progress()
        self.sources.set('')
        self.version.delete(0, 'end')
        self.revision.set('')
        self.revision.configure(values=self.w.versions())
        self.category = saved.get('category') or 'recovery'
        self.categories.set(CATEGORIES[self.category])
        self.page = saved.get('page', 0)
        self._filters(saved)
        self.reload(saved.get('anchor', ''))

    def _filters(self, saved):
        self.states = dict(STATES, pending='未核实', approved='已核实无关') if self.category == 'recovery' else STATES
        self.status.configure(values=tuple(self.states.values()))
        self.status.set(self.states[saved.get('status', '')])
        orders = ('uses', 'title') if self.category == 'word' else tuple(ORDER)
        self.order.configure(values=[ORDER[k] for k in orders])
        sort = saved.get('sort', 'uses')
        self.order.set(ORDER[sort if sort in orders else 'uses'])
        self.word_kind.set(saved.get('word_kind', '全部类型'))
        self.query.delete(0, 'end')
        self.query.insert(0, saved.get('query', ''))
        self.quality.set(saved.get('quality', '全部质量'))
        self.minimum.set(saved.get('minimum', 0))
        self.similar.set(saved.get('similar', False))

    def change_queue(self, event):
        category = _key(CATEGORIES, self.categories)
        if category != self.category:
            self.category = category
            self.reset()

    def reset(self):
        self._filters({})
        self.filter()

    def report(self):
        audit = self.w.audit
        gate = self.w.publisher.gate()
        lines = ['批次：' + self.run_dir.name, '当前供读：' + (gate['active'] or '未启用'),
                 '消息：' + str(audit['kept']) + ' 条（含小埃 ' + str(audit['bot']) + ' 条）',
                 '覆盖：' + audit['first'] + ' 至 ' + audit['last']]
        if self.w.demo:
            lines.append('合成演练，不作为正式核验依据。')
        else:
            lines.extend([f"断点：{audit['seq_gaps']} 处 · 未见序号 {audit['unseen_seq']} 个，不等于缺失消息数。",
                          '旧批独有：' + str(len(audit['prior_only_reasons'])) + ' 条，依据见本机 P0核验报告.md。',
                          '本批与原批的差异、隔离变化与归因：',
                          json.dumps(audit['comparisons'], ensure_ascii=False, indent=2),
                          '图片质量与来源：', json.dumps(audit['media'], ensure_ascii=False, indent=2)])
        win = _dialog(self.root, '批次核验 · 仅本机', 840, 640)
        _button(_bar(win), '关闭报告', win.destroy)
        _show(_text(win), '\n'.join(lines))

    def changes(self):
        ids = [key for key in self.visible if key in self.checked] or ([self.current] if self.current else [])
        lines = self.w.impact(ids) if ids else ['当前筛选下没有候选。']
        win = _dialog(self.root, '变化详情 · 跨类别引用与影响', 840, 600)
        line = _bar(win)
        _button(line, '关闭详情', win.destroy)

        def changed_only():
            win.destroy()
            self.status.set(self.states['changed'])
            self.filter()

        _button(line, '筛选本类待确认', changed_only)
        ttk.Label(line, text=f'本次核对 {len(ids)} 项及其全部关联位置', foreground=TEAL).pack(side='left', padx=8)
        _show(_text(win), '\n\n'.join(lines))

    def filter(self, event=None):
        self.page = 0
        self.reload()

    def filters(self) -> dict:
        minimum = self.minimum.get().strip() or '0'
        if not minimum.isdecimal():
            raise ValueError('请输入非负的使用次数。')
        return dict(category=self.category, status=_key(self.states, self.status),
                    sort=_key(ORDER, self.order), query=self.query.get().strip(), minimum=int(minimum),
                    quality=self.quality.get(), similar=self.similar.get(), word_kind=self.word_kind.get())

    def reload(self, anchor=''):
        self.current = ''
        self.rows = []
        self.visible = {}
        self.checked.clear()
        self.queue.delete(*self.queue.get_children())
        self.details()
        self.applied = f = self.filters()
        self.frequency_filters.pack_forget()
        self.image_filters.pack_forget()
        self.word_kind.pack_forget()
        self.batch_bar.pack_forget()
        batch = self.category in BATCH
        self.overview_button.pack_forget()
        if self.category in OVERVIEW_COLUMNS:
            self.overview_button.pack(side='left', padx=(0, 4))
        self.group_button.pack_forget()
        if self.category in ('image', 'word'):
            self.frequency_filters.pack(fill='x', before=self.list_area, pady=3)
            if self.category == 'image':
                self.image_filters.pack(side='left')
            else:
                self.word_kind.pack(side='left')
            if self.category == 'image' or f['word_kind'] in ('全部类型', '词条'):
                self.group_button.pack(side='left', padx=(0, 4))
        if batch:
            self.batch_bar.pack(fill='x', before=self.list_area, pady=3)
        self.queue.configure(displaycolumns=('勾选', '候选', '频次', '质量', '相似', '状态') if self.category == 'image'
                             else ('勾选', '候选', '频次', '状态') if self.category == 'word'
                             else ('勾选', '候选', '状态') if batch else ('候选', '状态'))
        rows = self.w.rows(self.category, status=f['status'], query=f['query'], sort=f['sort'])
        if self.category == 'image':
            qualities = {'全部质量', f['quality'], *QUALITY.values()}
            result = []
            for row in rows:
                p = row['payload']
                q = p.get('quality', '')
                name = QUALITY.get(q, q)
                if name:
                    qualities.add(name)
                if p.get('uses', 0) >= f['minimum'] and f['quality'] in ('全部质量', name) and (not f['similar'] or p.get('similar')):
                    result.append(row)
            self.quality.configure(values=['全部质量', *sorted(qualities - {'全部质量'})])
            rows = result
        elif self.category == 'word':
            rows = [row for row in rows if (f['word_kind'] == '全部类型' or row.get('word_kind') == f['word_kind'])
                    and (row.get('frequency') or 0) >= f['minimum']]
        self.rows = rows
        if anchor:
            self.page = next((i//PAGE for i, row in enumerate(rows) if row['id'] == anchor), self.page)
        self.display(self.page, anchor)

    def display(self, page, anchor=''):
        pages = max(1, (len(self.rows)+PAGE-1)//PAGE)
        self.page = min(max(page, 0), pages-1)
        self.page_number.configure(to=pages)
        self.page_number.set(self.page + 1)
        self.total.configure(text=f'/ {pages} 页    共 {len(self.rows)} 项')
        self.checked.clear()
        self.queue.delete(*self.queue.get_children())
        start = self.page * PAGE
        self.visible = {r['id']: r for r in self.rows[start:start+PAGE]}
        self.overview_button.configure(state='normal' if self.visible else 'disabled')
        for i, (item, row) in enumerate(self.visible.items()):
            p = row['payload']
            q = p.get('quality', '')
            state = '已撤下' if row['withdrawn'] else self.states[row['state']]
            count = row.get('frequency', p.get('uses'))
            self.queue.insert('', 'end', iid=item, tags=('changed' if row['state'] == 'changed' else 'odd' if i%2 else '',),
                              values=('□', row['title'], '' if count is None else count, QUALITY.get(q, q),
                                      len(p.get('similar', [])), state))
        self.current = anchor if anchor in self.visible else next(iter(self.visible), '')
        if self.current:
            self.queue.selection_set(self.current)
            self.queue.see(self.current)
        self.details()
        self.save()

    def save(self):
        self.w.save_progress(dict(self.applied, anchor=self.current, page=self.page))
        self.notice.configure(text=f'已保存编辑位置    ·    {CATEGORIES[self.category]}    /    {self.status.get()}'
                              '      勾选仅在本页有效；切换筛选或翻页时清空。')

    def choose(self, event):
        selected = self.queue.selection()
        if selected and self.current != selected[0]:
            self.current = selected[0]
            self.details()
            self.save()

    def tick(self, event):
        item = self.queue.identify_row(event.y)
        if self.queue.identify_column(event.x) == '#1':
            return self.toggle(item)

    def toggle(self, item):
        if item and self.category in BATCH:
            self.checked.symmetric_difference_update([item])
            self.queue.set(item, '勾选', '☑' if item in self.checked else '□')
            self.queue.selection_set(item)
            self.selection()
            return 'break'

    def overview(self):
        if self.filters() != self.applied:
            raise ValueError('请先应用筛选，再查看本页。')
        title = f'本页速览 · {CATEGORIES[self.category]} · 第 {self.page+1} 页'
        win = _dialog(self.root, title, 980, 720)
        win.minsize(800, 360)
        header = _bar(win)
        _button(header, '返回列表', win.destroy)
        count = ttk.Label(header, foreground=TEAL, text=self.selected['text'])
        count.pack(side='left', padx=8)
        note = {'image': '仅首帧，回列表逐帧放大。', 'game': '题图、选项图与揭晓图在选入确认框核对。'}
        ttk.Label(header, text='点选或取消，不会自动选入。' + note.get(self.category, '')).pack(side='left')
        canvas = _scroll(win, tk.Canvas(win, highlightthickness=0, background=PAPER, yscrollincrement=36))
        grid = ttk.Frame(canvas)
        panel = canvas.create_window(0, 0, window=grid, anchor='nw')
        columns = OVERVIEW_COLUMNS[self.category]
        for i in range(columns):
            grid.columnconfigure(i, weight=1, uniform='cards')

        style = ttk.Style(win)
        style.configure('Overview.TCheckbutton', background='white', padding=7, justify='left')
        style.map('Overview.TCheckbutton', background=[('selected', '#d5efea'), ('active', '#e0f1ee')])

        def resize(event):
            canvas.itemconfigure(panel, width=event.width)
            style.configure('Overview.TCheckbutton', wraplength=event.width // columns - 56)

        def toggle(key):
            self.toggle(key)
            count.configure(text=self.selected['text'])

        canvas.bind('<Configure>', resize)
        grid.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        win.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-3 if e.delta > 0 else 3, 'units'))
        resources = []
        canvas.bind('<Destroy>', lambda e: resources.clear())
        rows = list(self.visible.values())
        if self.category == 'game':
            rows.sort(key=edition.question_kind)
        for i, row in enumerate(rows):
            key, p = row['id'], row['payload']
            text = edition.overview_text(row)
            photo = ''
            if self.category == 'image':
                quality = p.get('quality', '')
                text += f"\n{QUALITY.get(quality, quality)} · {p.get('uses', 0)} 次"
                if (p.get('frames') or 0) > 1:
                    text += f" · {p['frames']} 帧"
                try:
                    path = self.w.image_path(key)
                    if path:
                        photo = _thumbnail(grid, path, (136, 116))
                        resources.append(photo)
                except (OSError, ValueError, Image.DecompressionBombError):
                    text += '\n无法预览，请核查原件'
            label = f"{self.queue.set(key, '状态')} · {text}"
            checked = tk.BooleanVar(grid, value=key in self.checked)
            resources.append(checked)
            card = ttk.Checkbutton(grid, text=label, image=photo, compound='top', variable=checked,
                                   style='Overview.TCheckbutton', command=lambda k=key: toggle(k))
            card.grid(row=i//columns, column=i%columns, sticky='nsew', padx=4, pady=4)

    def select_page(self):
        self.checked = set(self.visible)
        for key in self.checked:
            self.queue.set(key, '勾选', '☑')
        self.selection()

    def clear(self):
        for key in self.checked:
            self.queue.set(key, '勾选', '□')
        self.checked.clear()
        self.selection()

    def selection(self):
        n = len(self.checked)
        self.selected.configure(text=f'已勾选 {n} / {len(self.visible)} 项')
        scope = f'本页勾选的 {n} 项' if n else '当前一项'
        if self.category != 'recovery':
            scope += '    ·    ' + SELECTION_SCOPE
        self.scope.configure(text='操作范围：' + scope if self.current else '')

    def details(self):
        self.image.pack_forget()
        self.image.configure(image='')
        self.thumbnail = None
        for bar in (self.actions, self.decisions):
            for button in bar.winfo_children():
                button.destroy()
        self.guide.configure(text=GUIDES[self.category])
        self.selection()
        if not self.current:
            self.heading.configure(text=CATEGORIES[self.category])
            _show(self.evidence, '此筛选下没有候选。')
            return
        self.heading.configure(text=CATEGORIES[self.category])
        _show(self.evidence, '')
        row = self.w.detail(self.current)
        p = row['payload']
        self.heading.configure(text=row['title'].split('\n', 1)[0][:80])
        metadata = {k: v for k, v in row.items() if k not in ('id', 'category', 'title', 'state', 'payload', 'withdrawn', 'deps')}
        body = [_describe(row), p.get('reason', ''), p.get('text', '')]
        if row['withdrawn']:
            body.insert(0, '已撤下 · 不可发布')
        body.append(('片段内配图：' if self.category == 'clip' else '依赖：') + ('、'.join(row['deps']) or '无'))
        if p.get('basis') is not None:
            body.append('年度核对依据\n' + json.dumps(p['basis'], ensure_ascii=False, indent=2))
        labels = {'start': '起点', 'end': '终点', 'highlights': '精彩点', 'anchors': '原话依据',
                  'family': '已确认归并', 'frames': '图像帧数', 'source': '素材来源',
                  'similar': '相似候选', 'answer': '题目答案', 'verified': '程序核实值', 'day': '日期'}
        for key, name in labels.items():
            if key in p and p[key] not in (None, []):
                body.append(f'{name}：' + json.dumps(p[key], ensure_ascii=False))
        metadata.update({k: v for k, v in p.items() if k not in labels and k not in ('text', 'reason', 'title', 'basis')})
        if metadata:
            body.append('详细依据与变化\n' + json.dumps(metadata, ensure_ascii=False, indent=2))
        _show(self.evidence, '\n\n'.join(part for part in body if part))
        if self.category in ('clip', 'recovery', 'image') or p.get('anchors'):
            label = {'clip': '起止与精彩点', 'recovery': '邻近依据', 'image': '使用现场'}.get(self.category, '核对原话')
            _button(self.actions, label, lambda: _Scene(self, row))
        if self.category == 'image':
            _button(self.actions, '逐帧放大', lambda: _images(self.root, self.w, [row['id']]))
            manual = row['payload'].get('manual', False)
            _button(self.actions, '取消手动重点' if manual else '设为重点', lambda: self.priority(not manual))
            candidates = p.get('similar', [])
            menu = _combo(self.actions, candidates or ['无推荐'], 13)
            _button(self.actions, '并排比较', lambda: self.compare(menu.get() if candidates else ''))
        if row['deps']:
            _button(self.actions, '配图明细' if self.category == 'clip' else '依赖明细', lambda: self.dependencies(row['deps']))
        _button(self.decisions, '上一项', lambda: self.move(-1))
        _button(self.decisions, '跳过', lambda: self.move(1))
        if self.category == 'recovery':
            self.choices = {'recover': '核实无关'}
        else:
            self.choices = {'withdraw': '撤下', 'rejected': '排除'}
            states = {r['state'] for r in self.visible.values() if not r['withdrawn']}
            if 'rejected' in states or (self.category == 'image' and 'changed' in states):
                self.choices['pending'] = '取消排除'
            if 'approved' in states:
                self.choices['unselect'] = '取消选入'
            self.choices['approved'] = '选入'
        for action, title in self.choices.items():
            _button(self.decisions, title, lambda a=action: self.apply(a), action in ('approved', 'recover'))
        if self.category == 'image':
            path = self.w.image_path(self.current)
            if path:
                self.thumbnail = _thumbnail(self.image, path, (440, 180))
                self.image.configure(image=self.thumbnail)
                self.image.pack(fill='x', before=self.evidence.master, pady=4)

    def dependencies(self, ids):
        win = _dialog(self.root, '依赖明细 · 本机核查', 820, 560)
        line = _bar(win)
        menu = _combo(line, ids, 36)
        _button(line, '查看依据', lambda: _show(detail, json.dumps(self.w.detail(menu.get()), ensure_ascii=False, indent=2)))
        _button(line, '关闭', win.destroy)
        detail = _text(win)
        _show(detail, json.dumps(self.w.detail(menu.get()), ensure_ascii=False, indent=2))

    def move(self, step):
        i = self.page * PAGE + list(self.visible).index(self.current) + step
        if 0 <= i < len(self.rows):
            self.display(i // PAGE, self.rows[i]['id'])
        else:
            self.notice.configure(text='已到本次筛选的边界，没有改变选择。')

    def compare(self, other):
        ids = [key for key in self.visible if key in self.checked]
        if not ids and other:
            ids = [self.current, other]
        if len(ids) != 2 or ids[0] == ids[1]:
            raise ValueError('请勾选两张图，或清空勾选后选择当前图片的相似候选。')
        win, footer = _images(self.root, self.w, ids)
        _button(footer, '归并正在比较的两张图', lambda: self.group(win, ids))

    def group(self, parent=None, ids=None):
        if ids is None:
            ids = [key for key in self.visible if key in self.checked]
        if len(ids) < 2:
            raise ValueError('请勾选至少两项再归并。')
        if self.filters() != self.applied:
            raise ValueError('请先应用筛选，再核对归并对象。')
        lines = [_describe(self.w.detail(key)) for key in ids]
        summary = f'{CATEGORIES[self.category]} · 归并以下 {len(ids)} 项，不相互授权。'
        if _confirm(parent or self.root, '归并', summary, lines):
            self.w.group(ids)
            if parent:
                parent.destroy()
            self.reload(self.current)
            self.notice.configure(text=f'已确认归并 {len(ids)} 项。保留原始记录，不自动选入。')

    def apply(self, action):
        if self.filters() != self.applied:
            self.clear()
            raise ValueError('筛选条件已修改，请先点击筛选，再核对范围。')
        ids = [key for key in self.visible if key in self.checked] or [self.current]
        if not self.current or action not in self.choices:
            raise ValueError('当前选择不支持此操作。')
        rows = [self.visible[key] for key in ids]
        if any(row['withdrawn'] for row in rows):
            raise ValueError('已永久撤下的素材不能重新选用，请从操作范围中移除。')
        states = {row['state'] for row in rows}
        if action == 'approved' and 'rejected' in states:
            raise ValueError('范围包含已排除项。请移出勾选，或单独取消排除后再核对。')
        if action == 'pending' and states - ({'rejected', 'changed'} if self.category == 'image' else {'rejected'}):
            raise ValueError('请只选择已排除项（配图也可选择待确认项）。')
        if action == 'unselect' and states != {'approved'}:
            raise ValueError('请只选择已选入项。')
        label = self.choices[action]
        if action == 'recover':
            effect = '仅解除当前疑点，仍须复算，不直接恢复。'
        elif action == 'withdraw':
            effect = '永久撤下，涉及所有关联位置。仅停供本机关联包；涉及线上版本请先在部署主机停供。'
        else:
            effect = SELECTION_SCOPE
            if action in ('pending', 'unselect'):
                effect += '恢复为未选入。'
            if action in ('rejected', 'pending') and any(personal_quote(row) for row in rows):
                effect += '原话排除变动后，相关选段和引用须重新确认。'
            if self.category == 'clip' and action == 'approved':
                effect += '请确认已核对原话、引用与配图。' + CLIP_SCOPE
            if self.category == 'image':
                if action in ('rejected', 'pending') or 'changed' in states:
                    effect += '配图变动后，相关回放须重新选片。'
                elif action == 'unselect':
                    effect += '合格图片仍可随片段使用；要移除配图，请选择「排除」。'
        lines = self.w.impact(ids) if action == 'withdraw' else [_describe(row) for row in rows]
        pictures = []
        if self.category in BATCH and action != 'withdraw':
            scope, evidence = edition.selection_review(self.w, rows)
            lines = [f"{line} · {self.states[row['state']]}\n{detail}" for line, row, detail in zip(lines, rows, evidence)]
            lines[0] = scope + '\n\n' + lines[0]
            if self.category == 'game' and action == 'approved':
                pictures = [[(name, BytesIO(raw)) for name, raw in edition.question_pictures(self.w, row)]
                            for row in rows]
            elif self.category == 'image' and action == 'approved' and len(ids) > 1:
                for key in ids:
                    path = self.w.image_path(key)
                    pictures.append([('首帧 · 动图请另逐帧核查', path)] if path else [])
        if self.category == 'clip':
            p = self.visible[self.current]['payload']
            lines.append(f"范围：{p['start']} 至 {p['end']}（{len(self.w.scene(self.current))} 条）")
        summary = f'{CATEGORIES[self.category]} · 第 {self.page+1} 页 · {label} {len(ids)} 项\n{effect}'
        if any(pictures):
            summary += '\n请逐项核对下列画面，存疑请取消并从本组移出。'
            confirmed = _confirm(self.root, label, summary, lines, pictures=pictures)
        else:
            confirmed = _confirm(self.root, label, summary, lines)
        if not confirmed:
            return
        anchor = self.current
        if action == 'withdraw':
            self.w.withdraw(ids)
        elif action == 'recover':
            self.w.recover(ids)
        else:
            self.w.choose(ids, 'pending' if action == 'unselect' else action)
            if self.category != 'image' or action == 'approved':
                i = self.page * PAGE + list(self.visible).index(self.current) + 1
                anchor = next((r['id'] for r in self.rows[i:] if r['id'] not in self.checked), self.current)
        self.reload(anchor)
        reminder = effect if action in ('withdraw', 'recover') else ''
        self.notice.configure(text=f'已保存：{label} {len(ids)} 项。{reminder}')

    def recompute(self):
        if self.busy or not messagebox.askokcancel('重新复算', '从固定输入重算并核实影响。完成前请勿关闭工作台。', parent=self.root):
            return

        def done(_):
            self.resume()
            self.notice.configure(text='复算完成。可点击「查看变化」核对待确认项。')

        self.background('复算', self.w.recompute, done)

    def background(self, label, task, done):
        if self.busy:
            return
        batch = self.run_dir
        dialog = _dialog(self.root, '正在' + label, 510, 120)
        dialog.protocol('WM_DELETE_WINDOW', lambda: None)
        dialog.unbind('<Escape>')
        ttk.Label(dialog, text=f'{batch.name}   ·   正在{label}，请勿关闭工作台…').pack(pady=10)
        bar = ttk.Progressbar(dialog, mode='indeterminate')
        bar.pack(fill='x')
        bar.start()
        self.busy = True
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(task)

        def poll():
            if not future.done():
                self.root.after(120, poll)
                return
            pool.shutdown()
            self.busy = False
            dialog.destroy()
            if batch == self.run_dir:
                if future.exception():
                    self.reload(self.current)
                done(future.result())

        poll()

    def pick_sources(self):
        file = filedialog.askopenfilename(parent=self.root, title='可选补充依据（核算、预览和生成共用）',
                                          filetypes=[('本机依据', '*.json')])
        if file:
            self.sources.set(file)

    def annual(self, action):
        label = edition.ACTIONS[action]
        sources = self.sources.get() or None
        version = target = None
        if action == 'export':
            sources = None
            version = self.version.get().strip()
            if not version:
                raise ValueError('请填写要导出的正式版次。')
            path = filedialog.asksaveasfilename(parent=self.root, title='指定不存在的新目录（不覆盖、不上传）',
                                                 initialfile='yearbook-2026', confirmoverwrite=False)
            if not path:
                return
            target = Path(path)
        elif action == 'generate' and not messagebox.askokcancel(
                label, '已核对整本预览及选材范围？将另建正式包，不会启用。\n补充依据：' + (sources or '无'), parent=self.root):
            return

        def done(result):
            if action == 'generate':
                self.version.delete(0, 'end')
                self.version.insert(0, result['version'])
            win = _dialog(self.root, label + ' · 仅本机', 790, 460)
            line = _bar(win)
            _button(line, '关闭结果', win.destroy)
            if action == 'calculate':
                def review():
                    win.destroy()
                    self.import_candidates(Path(result['candidates']))

                _button(line, '查看差异并导入', review, True)
            _show(_text(win), edition.result_text(action, result))

        self.background(label, lambda: edition.run_action(self.w, action, sources=sources,
                                                         version=version, target=target), done)

    def import_candidates(self, path=None):
        if path is None:
            file = filedialog.askopenfilename(parent=self.root, title='导入同批结构化候选', initialdir=self.run_dir,
                                              filetypes=[('候选文件', '*.json')])
            if not file:
                return
            path = Path(file)

        def imported(_):
            self.reload(self.current)
            self.notice.configure(text='候选已导入，未自动选入。请按类别核对；「待确认」列出变化项。')

        def review(diff):
            signature, summary, lines = diff
            if _confirm(self.root, '导入候选', summary, lines):
                self.background('导入候选', lambda: edition.import_reviewed(self.w, path, signature), imported)

        self.background('核对导入差异', lambda: edition.candidate_diff(self.w, path), review)

    def priority(self, selected):
        self.w.prioritize(self.current, selected)
        self.reload(self.current)
        self.notice.configure(text='已调整当前图片的手动优先级，不改变选择或自动重点规则。')

    def generate(self):
        revision = self.w.generate()
        self.revision.configure(values=(revision, *self.revision['values']))
        self.revision.set(revision)
        self.notice.configure(text=f'已生成 {revision}，尚未启用。核对后请显式启用所选包。')

    def activate(self):
        revision = self.revision.get().strip()
        if not revision:
            raise ValueError('请选择或输入已生成的版次。')
        if messagebox.askokcancel('启用所选包', f'切换到版次 {revision}？原版链接将失效。', parent=self.root):
            self.w.activate(revision)
            self.notice.configure(text=f'已启用 {revision}')

    def suspend(self):
        if messagebox.askokcancel('停供', '立即停止提供当前阅读包？不会删除文件、改变素材选择或切换到其他版。', parent=self.root):
            self.w.suspend()
            self.notice.configure(text='已停供。需要供读时请重新选择并启用。')

    def reconcile(self):
        if _confirm(self.root, '核对中断撤下', '核对以下中断操作及对象，继续完成变更？不会恢复旧授权或启用旧包。',
                    self.w.pending_summary()):
            self.w.reconcile()
            self.reload(self.current)
            self.notice.configure(text='已核对未完成变更。请重新检查预览、生成并显式启用。')

    def close(self):
        if not self.busy:
            self.root.quit()


def run(root, workspace):
    def report(kind, error, traceback):
        messagebox.showerror('操作未完成', str(error) or kind.__name__, parent=root.grab_current() or root)

    root.report_callback_exception = report
    try:
        _Desktop(root, workspace)
        root.mainloop()
    except Exception as exc:
        report(type(exc), exc, exc.__traceback__)
        raise
