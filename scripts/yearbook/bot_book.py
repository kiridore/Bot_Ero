"""小埃的年度报告。离线读取已核验的群内证据；仓库快照不推断上线时间。"""
import ast
import re
import subprocess
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from scripts.prepare_yearbook import CN, local, require
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext
from scripts.yearbook.facts import _text_kind
from scripts.yearbook.release import display

_START = int(datetime(2026, 1, 1, tzinfo=CN).timestamp() * 1000)
_END = int(datetime(2027, 1, 1, tzinfo=CN).timestamp() * 1000)
_CALLS = {'小埃', '小埃同学'}
_REQUEST_NOTE = '只算当时能识别的指令。发了不一定成功，一键多抽也只算一条。'


def _stamp(ms):
    return local(ms).strftime('%Y年%m月%d日 %H:%M:%S')


def _safe(ctx, text):
    try:
        return display(text, ctx.identities)
    except ValueError:
        return ''


def _verified(ctx, item):
    return (item.get('verified') is True and item.get('evidence') and ctx.sources.get('group')
            and item.get('group') == ctx.sources['group'])


def _normalize(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def command_matcher(ctx: BookContext):
    """返回按群内生效时刻匹配的函数；仅返回菜单指令头，绝不把用户参数带出。"""
    versions = []
    for version in ctx.sources.get('bot', {}).get('versions', []):
        if not _verified(ctx, version) or not version.get('version'):
            continue
        rules = {}
        for fn in version['functions']:
            category, name = fn['category'], fn['name']
            require(_safe(ctx, category) and _safe(ctx, name), '无法展示指令分类或功能名')
            for alias in fn['aliases']:
                key = _normalize(alias)
                require(key and key not in _CALLS and _safe(ctx, alias) and key not in rules,
                        '指令写法重复或不可展示')
                rules[key] = category, name, alias
        width = max((len(k.split()) for k in rules), default=1)
        versions.append((version['from_ms'], version.get('until_ms', _END), rules, width))
    versions.sort(key=lambda v: v[0])
    starts = [v[0] for v in versions]
    require(len(set(starts)) == len(starts), '同一时刻的生效版本不唯一')

    def match(text, ms):
        i = bisect_right(starts, ms) - 1
        if i < 0 or ms >= versions[i][1]:
            return None
        _, _, rules, width = versions[i]
        body = _normalize(text)
        # 长指令优先于带参数的短指令；只为明确的紧凑写法放开分隔符。
        words = body.split(' ', width)[:width]
        for length in range(len(words), 0, -1):
            key = ' '.join(words[:length])
            if key in rules:
                return rules[key]
        compact = re.fullmatch(r'(\.rh?)\d*d\d+.*|(下注)\d{4}', body)
        return rules.get(compact[1] or compact[2]) if compact else None

    return match


def _menu_heads(source, ctx, cutoff):
    # 代码快照只能证明菜单写法。存在当期群内规则时，不用其他版本补全它。
    if any(_verified(ctx, v) and v.get('version') and v.get('functions')
           and v['from_ms'] <= cutoff and v.get('until_ms', _END) > ctx.stats.get('start_ms', _START)
           for v in source.get('versions', ())):
        return set()
    heads = set()
    for snapshot in source.get('history', {}).get('main', {}).get('menus', ()):
        if snapshot['ms'] > cutoff:
            continue
        for line in snapshot['menu'].splitlines():
            parts = _normalize(line).split()
            while parts and re.fullmatch(r'[/.]\w+', parts[0]):
                heads.add(parts[0])
                if len(parts) < 3 or parts[1] != '或':
                    break
                parts = parts[2:]
    return heads


def _item(label, value='', **extra):
    return dict(label=label, value=str(value), **extra)


def _block(key, title, items, note=''):
    return dict(key=key, title=title, items=items, note=note)


def _chapter(key, title, lead, blocks, note=''):
    return dict(key=key, title=title, lead=lead, blocks=blocks, note=note)


def _text(row):
    # 非文字段能作为参数（如打卡图），但不能把它两边的文字拼成新指令。
    return ''.join(p['text'] if p['type'] == 'text' else ' ' for p in row['parts']).strip()


def _period(ctx):
    first = ctx.stats.get('start_ms', ctx.rows[0]['ms'] if ctx.rows else _START)
    last = ctx.stats.get('cutoff_ms', ctx.rows[-1]['ms'] if ctx.rows else first)
    day = local(first).date()
    return [day + timedelta(days=i) for i in range((local(last).date() - day).days + 1)], last


def _receipt_counts(ctx, source, senders, cutoff):
    results, pulls = defaultdict(Counter), set()
    seen = set()
    for kind in ('results', 'pulls'):
        for row in source.get(kind, []):
            if not (_verified(ctx, row) and row.get('success') is True and row.get('id')
                    and row.get('year') == 2026 and _START <= row['ms'] <= cutoff < _END):
                continue
            uid = row.get('uid')
            anchor = senders.get(uid, {}).get(row.get('anchor'))
            if not anchor or anchor['ms'] > row['ms'] or row.get('anchor_digest') != fingerprint(anchor):
                continue
            if kind == 'pulls':
                pulls.add(row['id'])
                continue
            label = row.get('kind')
            if label in ('打卡', '抽奖', '称号') and type(row.get('count')) is int and row['count'] > 0:
                require(row['id'] not in seen, '同一份玩法回执不能重复计数')
                seen.add(row['id'])
                results[uid][label] += row['count']
    return results, len(pulls)


def _outcomes(counts):
    units = {'打卡': '次', '抽奖': '抽', '称号': '次解锁'}
    return _block('results', '有回执的玩法成果',
                  [_item(kind, f'{n} {units[kind]}') for kind, n in counts.items()],
                  '只算今年在这个群里确认成功的次数，不算往年。每天早上八点起算。')


def _rank(counts):
    # 同分保持消息全序的首次出现次序；展示名次不以该次序破同分。
    place = previous = 0
    for i, (key, n) in enumerate(counts.most_common(), 1):
        if n != previous:
            place, previous = i, n
        yield place, key, n


def _personal(ctx, people, counts, results, first, overall):
    usage = {}
    for uid in [*people, '']:
        own = counts.get(uid, Counter())
        detail = [_item(name, f'{n} 次', values=[n]) for name, n in own.most_common()]
        usage[uid] = _chapter('C02', '你的使用记录', '', [
            _block('mine', '你发过的指令', detail)] if own else [])
        blocks = []
        note = '没查到你发的指令，不代表你没用过。'
        if uid in first:
            r, action = first[uid]
            blocks.append(_block('first', '今年能查到的第一次互动', [
                _item(action, _stamp(r['ms']), clip=ctx.clips.get(r['id'], ''))]))
        if own:
            lead = f'你给我发过 {own.total()} 条指令，试过 {len(own)} 种功能。'
            note = _REQUEST_NOTE
            blocks.append(_block('often', '你发指令最多的功能 · 前五名（含并列）', [
                _item(name, f'{n} 次') for place, name, n in _rank(own) if place <= 5]))
        elif uid in first or uid in results:
            lead = '这是咱俩在群里留下的记录。'
        elif overall:
            lead = '群体视角 · 大家最常找我做什么？'
            blocks.append(_block('group', '功能前五名（含并列）', [
                _item(name, f'{n} 次') for place, name, n in _rank(overall) if place <= 5],
                '按指令发送次数排，发了不一定成功。'))
        else:
            lead = '群体视角 · 这份记录里，我没法确认大家发过哪些指令。'
        if uid in results:
            blocks.append(_outcomes(results[uid]))
        ctx.people.setdefault(uid, {})['B11'] = _chapter('B11', '你和小埃', lead, blocks, note)
    ctx.facts.update(bot_usage=usage, bot_counts={uid: dict(n) for uid, n in counts.items()})


def _work(requests, days, chat_days, chat_hours):
    branches = defaultdict(list)
    hours, daily, months, chat_months = Counter(), Counter(), Counter(), Counter()
    for day, count in chat_days.items():
        chat_months[day.month] += count
    left = begin = 0
    peaks, stretches = [], []
    best = duration = 0
    for i, (r, path, when) in enumerate(requests):
        hours[when.hour] += 1
        daily[when.date()] += 1
        months[when.month] += 1
        for level in (1, 2, 3):
            branches[path[:level]].append((r, when))
        if i and r['ms'] - requests[i-1][0]['ms'] > 300_000:
            begin = i
        while r['ms'] - requests[left][0]['ms'] >= 600_000:
            left += 1
        size = i - left + 1
        if size >= best:
            if size > best:
                peaks.clear()
            best = size
            peaks.append(requests[left][0]['ms'])
        span = r['ms'] - requests[begin][0]['ms']
        if i > begin and span >= duration:
            if span > duration:
                stretches.clear()
            duration = span
            stretches.append((requests[begin][0]['ms'], r['ms']))
    if not requests:
        return []
    covered = sorted({day.month for day in days})
    ranks = []
    for level in (1, 2, 3):
        sizes = Counter({key: len(rows) for key, rows in branches.items() if len(key) == level})
        for place, path, n in _rank(sizes):
            rows = branches[path]
            used = {r['sender'] for r, _ in rows}
            dates = Counter(t.date() for _, t in rows)
            trend = Counter(t.month for _, t in rows)
            peak = max(dates.values())
            labels = '、'.join(d.strftime('%m月%d日') for d, x in dates.items() if x == peak)
            ranks.append(_item(path[-1], f'{n} 次', tags=list(path),
                               values=[place, len(used), len(dates)] + [trend[m] if m in covered else None for m in range(1, 13)],
                               note=f'年内首见 {_stamp(rows[0][0]["ms"])} · 末见 {_stamp(rows[-1][0]["ms"])}\n单日最高 {peak} 次 · {labels}'))
    windows = [_item('最忙的十分钟', f'{best} 次', note='、'.join(_stamp(ms) for ms in dict.fromkeys(peaks)))]
    if stretches:
        windows.append(_item('最长连续接单', f'{duration / 1000:g} 秒',
                             note='\n'.join(f'{_stamp(a)} 至 {_stamp(b)}' for a, b in dict.fromkeys(stretches))))
    return [
        _block('ranks', '大家常发哪些指令', ranks, '分类、功能和指令各按全年发送次数排名，次数相同就并列。每月按北京时间统计。'),
        _block('busy', '我最忙的时候', windows, '从列出的时刻起算，刚好满十分钟的那条不算。两条指令相隔不超过五分钟，就算连续接单。'),
        _block('months', '按月', [_item(f'{m}月', values=[months[m], chat_months[m]]) for m in covered]),
        _block('days', '按日', [_item(str(d), values=[daily[d], chat_days[d]]) for d in days]),
        _block('hours', '按小时', [_item(f'{h:02}时', values=[hours[h], chat_hours[h]]) for h in range(24)])]


# 仓库只通过显式调用扫描。读取提交对象，不检出旧工作树，也不执行旧代码。
_LANG = {'.py': 'Python', '.dart': 'Dart', '.js': 'JS', '.ts': 'TS', '.html': 'HTML', '.css': 'CSS',
         '.java': 'Java', '.kt': 'Kotlin', '.swift': 'Swift', '.cpp': 'C++', '.h': 'C/C++', '.c': 'C',
         '.sh': 'Shell', '.sql': 'SQL', '.rs': 'Rust'}
_SKIP = {'vendor', 'node_modules', 'dist', 'build', '.dart_tool', 'generated', 'generated_api',
         'openapi', 'pods', 'third_party', 'ephemeral', '.venv', 'venv', 'dependencies'}
_MENUS = ('plugins/menu/bot_menu_text.py', 'plugins/bot_menu_text.py', 'plugins/menu.py')


def _section(path, app):
    p = PurePosixPath(path.lower())
    if (set(p.parts) & _SKIP or (not app and p.parts[0] == 'app')
            or p.name.endswith(('.g.dart', '.freezed.dart', '.gen.dart', '.min.js', '.min.css'))
            or p.name.startswith(('generated_', 'generatedplugin'))):
        return None
    if p.suffix in ('.md', '.rst', '.txt') and p.name != 'requirements.txt':
        return '文档'
    if p.suffix not in _LANG:
        return None
    if set(p.parts) & {'test', 'tests', 'integration_test'} or p.name.endswith(('_test.dart', '.test.js')):
        return '测试'
    if app:
        return 'App'
    return '网站' if p.parts[0] == 'webapp' or p.parts[:2] == ('core', 'web') else '机器人'


def _git(repository, *args, data=None):
    return subprocess.run(['git', '--no-pager', '--no-lazy-fetch', '-C', str(repository), *args],
                          input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout


def _blobs(repo, objects):
    if not objects:
        return
    raw = _git(repo, 'cat-file', '--batch', data=('\n'.join(objects) + '\n').encode())
    pos = 0
    for key in objects:
        end = raw.index(b'\n', pos)
        header = raw[pos:end].split()
        pos = end + 1
        if header[-1] == b'missing':
            continue
        size = int(header[-1])
        if header[1] == b'blob':
            yield key, raw[pos:pos+size]
        pos += size + 1


def _scale(repo, commit, app):
    files = defaultdict(list)
    sections, modules, languages = Counter(), Counter(), Counter()
    for row in _git(repo, 'ls-tree', '-rz', commit).split(b'\0'):
        if not row:
            continue
        metadata, path = row.split(b'\t', 1)
        mode, kind, oid = metadata.split()
        name = path.decode('utf8', 'replace')
        if kind == b'blob' and mode.startswith(b'100') and _section(name, app):
            files[oid.decode()].append(name)
    for oid, raw in _blobs(repo, files):
        if b'\0' in raw[:8000]:
            continue
        lines = raw.count(b'\n') + int(bool(raw) and not raw.endswith(b'\n'))
        for path in files[oid]:
            name = PurePosixPath(path)
            area = _section(path, app)
            sections[area] += lines
            if area not in ('测试', '文档'):
                languages[_LANG[name.suffix.lower()]] += lines
                modules[name.parts[0] if len(name.parts) > 1 else '根目录'] += lines
    return dict(lines=dict(sections), languages=dict(languages), modules=dict(modules))


def _menu_text(raw):
    # 只接受可复原的文字常量。未知插值不猜，昵称标注为变量而不是当时的真实昵称。
    try:
        tree = ast.parse(raw.decode('utf-8-sig'))
    except (SyntaxError, UnicodeError):
        return ''
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'BOT_MENU_TEXT' for t in node.targets):
            value = node.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'text' and node.args:
            value = node.args[0]
        else:
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return value.value.strip()
        if isinstance(value, ast.JoinedStr):
            parts = []
            for v in value.values:
                if isinstance(v, ast.Constant):
                    parts.append(v.value)
                elif isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name) and v.value.id == 'NICKNAME':
                    parts.append('〔昵称〕')
                else:
                    return ''
            return ''.join(parts).strip()
    return ''


def _scan(repo, cutoff, app):
    require((Path(repo) / '.git').exists(), '请指定独立仓库根目录')
    require(_git(repo, 'rev-parse', '--is-shallow-repository').strip() == b'false', '浅克隆不能核算完整历史')
    log = _git(repo, 'log', '--first-parent', '--format=%ct %H %P', 'HEAD').decode().splitlines()
    timeline = []
    for line in log:
        stamp, oid, *parents = line.split()
        ms = int(stamp) * 1000
        if ms <= cutoff:
            timeline.append((ms, oid, len(parents)))
            if ms < _START:
                break
    if not timeline:
        return {}
    timeline.reverse()
    base = timeline[0][1] if timeline[0][0] < _START else ''
    head = timeline[-1][1]
    changes, daily = defaultdict(Counter), Counter()
    monthly = defaultdict(lambda: defaultdict(Counter))
    revisions = {oid: local(ms).date().isoformat() for ms, oid, parents in timeline if ms >= _START and parents <= 1}
    span = f'{base}..{head}' if base else head
    log = _git(repo, 'log', '--first-parent', '--no-merges', '--no-renames', '--no-ext-diff', '--no-textconv',
               '--numstat', '-z', '--format=@%H', span, '--')
    paths = ('pubspec.yaml',) if app else ('core/config.py', *_MENUS)
    relevant = {base} if base else set()
    changed = _git(repo, 'log', '--first-parent', '--format=%H', span, '--', *paths)
    relevant.update(changed.decode().splitlines())
    day = None
    counted = False
    for row in log.split(b'\0'):
        if row.startswith(b'@'):
            day = revisions.get(row[1:].decode())
            counted = False
        elif row and day:
            added, deleted, path = row.lstrip(b'\n').split(b'\t', 2)
            area = _section(path.decode('utf8', 'replace'), app)
            if not area or added == b'-':
                continue
            if not counted:
                daily[day] += 1
                counted = True
            for counts in (changes[area], monthly[day[:7]][area]):
                counts.update(added=int(added), deleted=int(deleted))
    keys = [f'{oid}:{path}' for _, oid, _ in timeline if oid in relevant for path in paths]
    blobs = dict(_blobs(repo, keys))
    versions, menus = [], []
    previous = last_menu = ''
    for ms, oid, _ in timeline:
        if oid not in relevant:
            continue
        config = blobs.get(f'{oid}:{paths[0]}', b'').decode('utf8', 'replace')
        pattern = r'(?m)^version:\s*["\']?([\w.+-]+)' if app else r'(?m)^BOTERO_VERSION\s*=\s*["\']([\w.+-]+)'
        found = re.search(pattern, config)
        version = found[1] if found else ''
        if version and version != previous and ms >= _START:
            versions.append(dict(ms=ms, commit=oid, version=version))
        previous = version
        if not app:
            menu = next((_menu_text(blobs[f'{oid}:{p}']) for p in _MENUS if f'{oid}:{p}' in blobs), '')
            if menu and menu != last_menu:
                menus.append(dict(ms=ms, commit=oid, version=version, menu=menu))
            last_menu = menu
    return dict(base=base, head=head, first=_scale(repo, base, app) if base else {}, last=_scale(repo, head, app),
                first_ms=timeline[0][0], head_ms=timeline[-1][0], cutoff_ms=cutoff,
                changes=dict(changes), months={m: dict(v) for m, v in monthly.items()}, days=dict(daily),
                versions=versions, menus=menus)


def scan_history(repository, cutoff_ms: int, app_repository=None) -> dict:
    """只读指定仓库 HEAD 第一父链；未提供独立客户端仓库则不产生 App 结论。"""
    require(_START <= cutoff_ms < _END, '统计截止时间不属于本届年报')
    history = {'main': _scan(repository, cutoff_ms, False)}
    if app_repository is not None:
        require(Path(repository).resolve() != Path(app_repository).resolve(), '客户端不能复用主仓库')
        history['app'] = _scan(app_repository, cutoff_ms, True)
    return history


def _editorial(ctx, key, title, text, basis, *, source='history'):
    return (_safe(ctx, title) and _safe(ctx, text) and
            ctx.offer('bot', key, title, text, evidence=dict(source=source, digest=fingerprint(basis),
                                                            version=basis.get('version', ''))))


def _history_period(data, cutoff):
    require(data.get('cutoff_ms') == cutoff, '请按同一批截止时间用 scripts/yearbook_history.py 重新生成补充依据')
    first_ms, head_ms = data.get('first_ms'), data.get('head_ms')
    require(type(first_ms) is int and type(head_ms) is int and first_ms <= head_ms <= cutoff,
            '仓库快照时间缺失或异常，请用 scripts/yearbook_history.py 重新生成补充依据')
    start_ms = max(_START, first_ms)
    start, end = local(start_ms), local(head_ms)
    if head_ms < _START:
        return start.date(), end.date(), f'最后一份主线快照在北京时间 {_stamp(head_ms)}，未覆盖本年。'
    note = f'主线记录：{_stamp(start_ms)} 至 {_stamp(head_ms)}（北京时间）。'
    # Git 提交时间精确到秒，月末最后一秒也在统计内。
    partial = set()
    if (start - timedelta(seconds=1)).month == start.month:
        partial.add(start.month)
    if (end + timedelta(seconds=1)).month == end.month:
        partial.add(end.month)
    if partial:
        note += '、'.join(f'{m} 月' for m in sorted(partial)) + '未满整月。'
    return start.date(), end.date(), note


def _growth(ctx, source, days, chat_days, requests, pulls, cutoff):
    history = source.get('history', {})
    blocks, menus, cards = [], [], []
    code, periods = Counter(), []
    scale_note = '按仓库里已提交的文本行数统计，语言和模块只算程序代码。'
    commit_note = ('只算改过统计范围内文件的提交，依赖、构建产物和子模块指针不算。主线增删按文件路径统计，不算合并提交。'
                   '移动文件、合并分支都可能让累计增删之差与净变化不同。')
    for repo, name in [('main', '机器人和社区网站'), ('app', 'App')]:
        data = history.get(repo)
        if not data:
            continue
        start_day, end_day, coverage = _history_period(data, cutoff)
        if start_day <= end_day:
            periods.append(f'{name} {start_day.month} 月 {start_day.day} 日至 {end_day.month} 月 {end_day.day} 日')
            for area, change in data['changes'].items():
                if area in ('机器人', '网站', 'App'):
                    code.update(change)
        first = data['first'].get('lines', {})
        last = data['last']['lines']
        sizes = []
        for area in dict.fromkeys([*last, *first, *data['changes']]):
            change = data['changes'].get(area, {})
            n, m = first.get(area, 0), last.get(area, 0)
            note = ''
            if start_day <= end_day:
                start = f'年初 {n} 行 · 净变化 {m-n:+} 行' if data['base'] else '缺少上年末快照，不推算净变化'
                note = f'{start}\n期间累计新增 {change.get("added", 0)} 行、删除 {change.get("deleted", 0)} 行'
            sizes.append(_item(area, f'{end_day:%Y年%m月%d日}快照 · {m} 行', note=note))
        for field, label in [('languages', '语言'), ('modules', '模块')]:
            for key, count in data['last'][field].items():
                if _safe(ctx, key):
                    sizes.append(_item(label + ' · ' + key, f'{count} 行'))
        blocks.append(_block('scale', name + ' · 规模', sizes, scale_note + (coverage if start_day > end_day else '')))
        scale_note = ''
        if start_day <= end_day:
            until = f'截至 {end_day:%m月%d日}'
            commits = [_item('主线非合并提交', f'{sum(data["days"].values())} 次 · {until}'),
                       _item('版本记录变化', f'{len(data["versions"])} 次 · {until}')]
            for month, areas in sorted(data['months'].items()):
                detail = '\n'.join(f'{area} · 新增 {v["added"]} 行、删除 {v["deleted"]} 行' for area, v in areas.items())
                n = sum(count for day, count in data['days'].items() if day.startswith(month))
                commits.append(_item(month, f'{n} 次提交', note=detail))
            blocks.append(_block('commits', name + ' · 提交和版本', commits, coverage + commit_note))
            commit_note = ''
        calendar = []
        cur = local(_START).date()
        while cur <= days[-1]:
            count = data['days'].get(str(cur), 0) if start_day <= cur <= end_day else None
            calendar.append(_item(str(cur), values=[count, chat_days[cur] if cur >= days[0] else None]))
            cur += timedelta(days=1)
        blocks.append(_block('calendar', name + ' · 提交与群聊', calendar, coverage + '群友发言另按群聊记录统计。'))
        for item in data['menus']:
            label = _stamp(item['ms']) + (' · ' + item['version'] if item['version'] else '')
            text = re.sub(r'https?://[^\s）)]+', '〔链接略〕', item['menu'])
            # 菜单示例的日期紧跟小时，改用中文分隔以免和连续账号数字混淆。
            text = re.sub(r'\b(20\d\d)-(\d\d)-(\d\d) (?=\d\d:\d\d)', r'\1年\2月\3日 ', text)
            if _editorial(ctx, 'menu:' + item['commit'], '历史菜单 · ' + label, text, item):
                menus.append(_item(label, text))
    for feature in sorted(source.get('features', []), key=lambda f: f['ms']):
        if (feature.get('verified') is not True or not feature.get('evidence') or feature['ms'] > cutoff
                or feature['domain'] not in ('机器人', '网站', 'App')
                or feature['change'] not in ('新增', '更名', '重做', '退役', '记录')):
            continue
        name = feature['name']
        label = f'{feature["domain"]} · {feature["change"]} · {name}'
        text = f'{_stamp(feature["ms"])} · {feature.get("version") or "版本未记载"}\n{feature["intro"]}'
        uses = [r for r, path, _ in requests if path[1] == name and feature['domain'] == '机器人']
        if uses:
            text += f'\n年内首次收到指令 {_stamp(uses[0]["ms"])} · {len(uses)} 次 · {len({r["sender"] for r in uses})} 人'
        if _editorial(ctx, 'feature:' + feature['id'], label, text, feature):
            cards.append(_item(label, text))
    changes = sum(1 for _, path, _ in requests if path[2] == '/更新')
    if changes or pulls:
        update = [_item('发给我的更新指令', f'{changes} 次')]
        if pulls:
            update.append(_item('有回执的成功拉取', f'{pulls} 次'))
        blocks.append(_block('deploy', '群里的更新', update, '发了更新指令不一定成功，一次拉取也可能带来多次改动。'))
    lead = '这一年，我也在一点点变化。'
    if cards:
        lead = '我想从这件事讲起：' + cards[0]['label'] + '。'
    elif pulls:
        lead = f'这一年，我收到了 {pulls} 份成功更新的回执。'
    elif snapshots := sum(m['ms'] >= _START for m in history.get('main', {}).get('menus', [])):
        lead = f'这一年，我的指令菜单留下了 {snapshots} 份记录。'
    elif not blocks:
        lead = '这一年我有哪些变化，现有的记录还看不出来。'
    if periods:
        blocks.insert(0, _block('code', '程序代码的变化', [
            _item('新增', f'{code["added"]:,} 行'), _item('删除', f'{code["deleted"]:,} 行')],
            '；'.join(periods) + '。只算程序代码，不含测试和文档。'))
    ctx.chapters['C03'] = _chapter('C03', '成长历程', lead, blocks,
                                  '仓库里改了代码、换了版本号，不代表群里当天就能用上。' if history or cards else '')
    changes = []
    if menus:
        changes.append(_block('menus', '翻翻我的旧菜单', menus,
                              '日期取自仓库快照，不一定是群里开始用的日子。〔昵称〕是变量，示例日期改用年月日，外部链接略去。'))
    if cards:
        changes.append(_block('features', '我学过的本领', cards, '日期按历史记录写。今年第一次收到指令，不代表我那天才学会。'))
    ctx.chapters['C04'] = _chapter('C04', '功能变迁',
                                  '还记得我的菜单以前长什么样吗？' if menus else '这里没有可供翻阅的旧菜单。', changes)


def _matches_template(text, literals):
    # 每个 {} 至少消费一个字符；按序查找固定段，避免把外部模板当成正则执行。
    if not (text.startswith(literals[0]) and text.endswith(literals[-1])):
        return False
    start, end = len(literals[0]), len(text) - len(literals[-1])
    for literal in literals[1:-1]:
        pos = text.find(literal, start + 1, end)
        if pos == -1:
            return False
        start = pos + len(literal)
    return start < end


def _replies(ctx, source, bots, replied, cutoff):
    rules = [r for r in source.get('replies', []) if _verified(ctx, r) and r.get('text')]
    fixed, templates = defaultdict(list), defaultdict(list)
    require(len({r['id'] for r in rules}) == len(rules), '回复规则编号重复')
    for rule in rules:
        if rule['kind'] == 'fixed':
            fixed[rule['text']].append(rule)
        elif rule['kind'] == 'template':
            literals = tuple(rule['text'].split('{}'))
            require(len(literals) > 1 and any(literals) and all(literals[1:-1]), '模板需有分隔可变段的固定文字')
            templates[literals].append(rule)
    by_text, by_rule = defaultdict(list), defaultdict(list)
    reply_counts = Counter()
    for row in bots:
        # 不从移除图片、表情或提及后拼接的多段文本提取原话。
        if sum(p['type'] == 'text' for p in row['parts']) != 1 or any(
                p['type'] not in ('text', 'reply') for p in row['parts']):
            continue
        text = _text(row)
        if not text:
            continue
        by_text[text].append(row)
        matches = list(fixed.get(text, ()))
        for literals, items in templates.items():
            if _matches_template(text, literals):
                matches.extend(items)
        matches = [r for r in matches if r['from_ms'] <= row['ms'] < r.get('until_ms', _END)]
        if len(matches) == 1:
            rule = matches[0]
            by_rule[rule['id']].append(row)
            reply_counts[rule['kind']] += 1
    blocks, classics = [], []
    for rule in rules:
        rows = by_rule.get(rule['id'])
        if not rows:
            continue
        label = '固定回应' if rule['kind'] == 'fixed' else '模板回应'
        if rule.get('retired') is True and rule.get('until_ms', _END) <= cutoff:
            label += ' · 已退役'
        note = f'{len(rows)} 次 · 被回复 {sum(replied[r["id"]] for r in rows)} 次'
        if _safe(ctx, rule['text']) and ctx.offer('bot', 'reply:' + rule['id'], label + ' · C02、C05',
                rule['text'] + '\n' + note, [rows[0]['id']],
                evidence=dict(rule, quote_ids=[r['id'] for r in rows] if rule['kind'] == 'fixed' else [])):
            classics.append(_item(label, rule['text'], note=note, clip=ctx.clips.get(rows[0]['id'], '')))
    if classics:
        blocks.append(_block('classics', '那些熟悉的回应', classics, '模板中的 {} 表示每次可能不同的内容。'))
    if by_text:
        counts = Counter({t: len(rows) for t, rows in by_text.items()})
        responses = Counter({t: sum(replied[r['id']] for r in rows) for t, rows in by_text.items()})
        longest, shortest = max(map(len, counts)), min(map(len, counts))
        blocks.append(_block('writing', '我写过的长句和短句', [
            _item('最长', f'{longest} 字'), _item('最短', f'{shortest} 字'),
            _item('说过不止一次的句子', f'{sum(n > 1 for n in counts.values())} 种'),
            _item('被直接回复', f'{responses.total()} 次')], '只看单段文字，去掉开头和结尾的空白，再按整句统计。'))
        # 候选不是榜单，按现场、长短和常见程度挑选；只有获准的原句能进成品。
        choices = dict.fromkeys([max(counts, key=len), min(counts, key=len),
                                 *(t for t, n in responses.most_common(20) if n),
                                 *(t for t, _ in counts.most_common(38))])
        selected = []
        for text in choices:
            if not _safe(ctx, text):
                continue
            row = by_text[text][0]
            note = f'{len(text)} 字 · 说过 {counts[text]} 次 · 被回复 {responses[text]} 次'
            if ctx.offer('bot', 'line:' + text, '幕后故事 · 原句', text + '\n' + note, [row['id']],
                         evidence=dict(quote_ids=[r['id'] for r in by_text[text]])):
                selected.append(_item('我说过', text, note=note, clip=ctx.clips.get(row['id'], '')))
        if selected:
            blocks.append(_block('lines', '我说过的那些话', selected))
    stories = []
    by_id = {r['id']: r for r in bots}
    for story in source.get('stories', []):
        row = by_id.get(story['anchor'])
        if not row or not _safe(ctx, story['title']) or not _safe(ctx, story['text']):
            continue
        if ctx.offer('bot', 'story:' + story['id'], story['title'], story['text'], [row['id']], evidence=story):
            stories.append(_item(story['title'], story['text'], clip=ctx.clips.get(row['id'], '')))
    if stories:
        blocks.append(_block('stories', '那些意料之外的回答', stories))
    letter = source.get('letter', '亲爱的板油：\n谢谢你们把我也写进这一年。新的一页，想和你们一起翻开。\n小埃')
    if _editorial(ctx, 'letter', '小埃给大家的信', letter, {'letter': letter}, source='editor'):
        blocks.append(_block('letter', '我给大家的信', [_item('写在岁末', letter)]))
    lead = '有些话，我不止说过一遍。' if any(len(rows) > 1 for rows in by_text.values()) else '最后，我想给大家写几句话。'
    return reply_counts, classics, _chapter('C05', '幕后故事', lead, blocks)


def build(ctx: BookContext):
    source = ctx.sources.get('bot', {})
    days, cutoff = _period(ctx)
    match = command_matcher(ctx)
    bots = [r for r in ctx.rows if r['bot']]
    bot_ids = {r['sender'] for r in bots}
    bot_messages = {r['id'] for r in bots}
    anchors = {item.get('anchor') for key in ('results', 'pulls') for item in source.get(key, [])}
    people, first = {}, {}
    counts, senders = defaultdict(Counter), defaultdict(dict)
    chat_days, chat_hours, overall, replied, interactions = Counter(), Counter(), Counter(), Counter(), Counter()
    requests, unknown = [], []
    heads = _menu_heads(source, ctx, cutoff)
    menu_senders = set()
    for row in ctx.rows:
        if row['bot']:
            continue
        uid, text = row['sender'], _text(row)
        people[uid] = None
        if row['id'] in anchors:
            senders[uid][row['id']] = row
        when = local(row['ms'])
        chat_days[when.date()] += 1
        chat_hours[when.hour] += 1
        path = match(text, row['ms'])
        if path:
            counts[uid][path[1]] += 1
            overall[path[1]] += 1
            requests.append((row, path, when))
            first.setdefault(uid, (row, path[1]))
        elif text in _CALLS:
            interactions['呼唤我'] += 1
            first.setdefault(uid, (row, '呼唤小埃'))
        elif _text_kind(text) in ('commands', 'pending_commands'):
            unknown.append(row['id'])
            if heads and uid not in menu_senders:
                head = _normalize(text).split(' ', 1)[0]
                dice = re.fullmatch(r'(\.rh?)\d*d\d+(?:[+-]\d+)*', head)
                if head in heads or (dice and dice[1] in heads):
                    menu_senders.add(uid)
        if any(p['type'] == 'at' and p['uin'] in bot_ids for p in row['parts']):
            interactions['提及我'] += 1
            first.setdefault(uid, (row, '提及小埃'))
        parents = {p['id'] for p in row['parts'] if p['type'] == 'reply' and p['id'] in bot_messages}
        if parents:
            replied.update(parents)
            interactions['直接回复我'] += 1
            first.setdefault(uid, (row, '回复小埃'))
    ctx.facts['bot_pending'] = unknown
    results, pulls = _receipt_counts(ctx, source, senders, cutoff)
    _personal(ctx, people, counts, results, first, overall)
    reply_counts, classics, stories = _replies(ctx, source, bots, replied, cutoff)
    total = len(bots)
    active = len({local(r['ms']).date() for r in bots})
    stats = [_item('我说过的话', f'{total} 条'), _item('我有发言的日子', f'{active} 天')]
    if counts:
        stats.append(_item('可核实的指令用户', f'{len(counts)} 人'))
    elif menu_senders:
        stats.append(_item('发过菜单指令的群友', f'{len(menu_senders)} 人',
                           note='按历史菜单里的指令开头匹配，同一个人只算一次。发过不代表执行成功。'))
    if ctx.rows:
        stats.extend([_item('占全群消息', f'{total / len(ctx.rows):.2%}'),
                      _item('日均发言', f'{total / len(days):.2f} 条')])
    if bots:
        for label, row in [('年内首条', bots[0]), ('截至统计日的最后一条', bots[-1])]:
            stats.append(_item(label, _stamp(row['ms']), clip=ctx.clips.get(row['id'], '')))
    ctx.chapters['C01'] = _chapter('C01', '小埃的自白', f'这一年，我有 {active} 天在群里说过话。'
                                   if active else '这段记录里没有我的发言。', [_block('summary', '我的这一年', stats)],
                                   f'截至 {_stamp(cutoff)}，日均按这段时间的 {len(days)} 天算，不满一天也算一天。说过话不等于全程在线。')
    blocks = _work(requests, days, chat_days, chat_hours)
    if results:
        combined = Counter()
        for counts_for_person in results.values():
            combined.update(counts_for_person)
        blocks.append(_outcomes(combined))
    other = [_item(name, f'{n} 条') for name, n in interactions.items()]
    if reply_counts:
        other.extend([_item('我的固定回应', f'{reply_counts["fixed"]} 条'),
                      _item('我的模板回应', f'{reply_counts["template"]} 条')])
    if other:
        blocks.append(_block('contact', '除了指令', other, '单独叫我的名字才算呼唤。同一条消息里，提到我、直接回复我各算一次。'))
    if classics:
        blocks.append(_block('classics', '我的经典回应', classics, '模板中的 {} 表示每次可能不同的内容。'))
    lead = (f'板油们给我发了 {len(requests)} 条指令，试过 {len(overall)} 种功能。' if requests
            else '按当时的版本，我没法确认大家发过哪些指令。')
    if menu_senders:
        lead = f'有 {len(menu_senders)} 位群友发过历史菜单里的指令。'
    ctx.chapters['C02'] = _chapter('C02', '工作报告', lead, blocks,
                                  '没法确认当时启用了哪些功能，也就算不出成功次数。' if menu_senders else
                                  (_REQUEST_NOTE if requests else '') + '查不到记录，不代表没用过。')
    _growth(ctx, source, days, chat_days, requests, pulls, cutoff)
    ctx.chapters['C05'] = stories
