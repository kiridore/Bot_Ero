"""ON-04：所有消息、玩法回执和 Git 对象均由本测试合成。"""
import json
import subprocess
from datetime import datetime

import pytest

from scripts.prepare_yearbook import CN
from scripts.yearbook.bot_book import build, command_matcher, scan_history
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.edition_context import BookContext


START = int(datetime(2026, 1, 1, tzinfo=CN).timestamp() * 1000)
FIRST, SECOND, BOT = '860011', '860022', '860033'


def row(i, uid, text, *, gap=False, reply='', at=False, ms=None):
    parts = [dict(type='text', text=text)]
    if at:
        parts.append(dict(type='at', uin=BOT))
    if reply:
        parts.insert(0, dict(type='reply', id=reply))
    return dict(id=f'message-{i}', sender=uid, bot=uid == BOT, break_before=gap,
                ms=ms if ms is not None else START + i * 1000, parts=parts)


def verified(**kw):
    return dict(group='our-group', verified=True, evidence='合成核验材料', **kw)


def version(second):
    return verified(from_ms=START + (5000 if second else 0), version='2' if second else '1', functions=[
        dict(category='日常', name='抽奖', aliases=['/抽奖', '/抽卡' if second else '/旧抽']),
        dict(category='日常', name='一键抽奖', aliases=['/一键抽奖']),
        dict(category='管理', name='更新', aliases=['/更新']),
        dict(category='跑团', name='掷骰', aliases=['.r']),
        dict(category='跑团', name='暂停', aliases=['/跑团 记录 暂停']),
        dict(category='跑团', name='名单', aliases=['/跑团'])])


def sample():
    rows = [row(0, FIRST, '/旧抽'), row(1, FIRST, '/一键抽奖 仅参数'), row(2, BOT, '抽取 8 次'),
            row(3, SECOND, '小埃同学'), row(4, BOT, '我在！'), row(5, SECOND, '/抽卡'),
            row(6, FIRST, '/旧抽'), row(7, SECOND, '谢谢', reply='message-4', at=True),
            row(8, SECOND, '/更新'), row(9, BOT, '我在！')]
    receipt = verified(id='proof', anchor='message-1', uid=FIRST, kind='抽奖', success=True,
                       year=2026, ms=START + 2000, count=8, anchor_digest=fingerprint(rows[1]))
    wrong = [dict(receipt, id=str(i), **change) for i, change in enumerate([
        dict(group='other'), dict(verified=False), dict(success=False), dict(year=2025),
        dict(uid=SECOND), dict(ms=START + 10000), dict(ms=START), dict(count=True), dict(anchor='unavailable')])]
    source = dict(versions=[version(False), version(True)], results=[receipt, *wrong],
                  pulls=[dict(receipt, uid=SECOND, anchor='message-8', anchor_digest=fingerprint(rows[8]),
                              ms=START + 9000, commits=12)],
                  replies=[verified(id='call', kind='fixed', text='我在！', from_ms=START),
                           verified(id='draw', kind='template', text='抽取 {} 次', from_ms=START,
                                    until_ms=START + 5000, retired=True)],
                  stories=[dict(id='story', anchor='message-4', title='意外的应答', text='故事正文')],
                  features=[dict(id='rename', domain='机器人', name='抽奖', change='更名', ms=START + 5000,
                                 intro='新写法', verified=True, evidence='版本对比', version='2')], letter='岁末编辑信')
    return BookContext(rows=rows, sources={'bot': source, 'group': 'our-group'},
                       identities={uid: dict(nickname='同名') for uid in (FIRST, SECOND, BOT)},
                       clips={'message-4': 'a' * 32})


def block(page, key):
    return next(b for b in page['blocks'] if b['key'] == key)


def text(page):
    return json.dumps(page, ensure_ascii=False)


def approve(ctx):
    ctx.approved['excerpt'] = set(ctx.candidates)
    ctx.signatures = {k: fingerprint(v) for k, v in ctx.candidates.items()}
    ctx.candidates.clear()


def test_effective_menu_only_and_no_user_arguments():
    ctx = sample()
    match = command_matcher(ctx)
    assert match('/旧抽', START - 1) is None
    assert match('/旧抽', START + 4999) == ('日常', '抽奖', '/旧抽')
    assert match('/旧抽', START + 5000) is None
    assert match('／抽卡  机密', START + 5000) == ('日常', '抽奖', '/抽卡')
    assert match('/抽卡消费', START + 5000) is None
    assert match('.r1d20', START) == ('跑团', '掷骰', '.r')
    assert match('/跑团 记录 暂停', START) == ('跑团', '暂停', '/跑团 记录 暂停')
    assert match('小埃同学', START) is None
    ctx.sources['bot']['versions'][1]['until_ms'] = START + 6000
    assert command_matcher(ctx)('/抽卡', START + 6000) is None
    ctx.sources['group'] = 'elsewhere'
    assert command_matcher(ctx)('/抽卡', START + 5000) is None
    assert command_matcher(BookContext())('/抽卡', START) is None


def test_menu_sender_count_is_not_success_or_verified_usage(tmp_path):
    repo = tmp_path / 'main'
    repository(repo, [(0, {'plugins/menu.py': 'text("/抽奖 或 /抽卡 说明\\n/菜单 查看\\n.r [表达式]")'})])
    rows = [row(0, FIRST, '／抽卡 仅参数'), row(1, FIRST, '/菜单'), row(2, SECOND, '.r1d20'),
            row(3, BOT, '/菜单'), row(4, 'third', '/菜单以外'), row(5, 'fourth', '我说 /抽卡'),
            row(6, 'fifth', '小埃同学'), row(7, 'sixth', '/不认识')]
    ctx = BookContext(rows=rows)
    build(ctx)
    assert '指令用户' not in text(ctx.chapters['C01'])
    ctx.sources = {'bot': {'history': scan_history(repo, START+7000)}}
    build(ctx)
    summary = block(ctx.chapters['C01'], 'summary')['items']
    item, = [i for i in summary if i['label'] == '发过菜单指令的群友']
    assert item['value'] == '2 人' and '不代表执行成功' in item['note']
    assert '2 位' in ctx.chapters['C02']['lead'] and '历史菜单' in ctx.chapters['C02']['lead']
    assert not ctx.facts['bot_counts'] and '仅参数' not in text(ctx.chapters)
    assert not any(b['key'] == 'mine' for b in ctx.facts['bot_usage'][FIRST]['blocks'])
    ctx = BookContext(rows=[row(0, FIRST, '/菜单以外'), row(1, SECOND, '今天 /抽卡'),
                            row(2, BOT, '/菜单')], sources=ctx.sources, stats={'cutoff_ms': START+7000})
    build(ctx)
    assert '指令用户' not in text(ctx.chapters['C01']) and '发过菜单指令' not in text(ctx.chapters['C01'])


def test_shared_usage_results_receipts_and_private_projections():
    ctx = sample()
    build(ctx)
    assert set(ctx.chapters) == {'C01', 'C02', 'C03', 'C04', 'C05'}
    assert ctx.facts['bot_pending'] == ['message-6']
    assert ctx.facts['bot_counts'] == {FIRST: {'抽奖': 1, '一键抽奖': 1}, SECOND: {'抽奖': 1, '更新': 1}}
    assert '30.00%' in text(ctx.chapters['C01'])
    assert '可核实的指令用户' in text(ctx.chapters['C01']) and '发过菜单指令的群友' not in text(ctx.chapters['C01'])
    assert '说过话不等于全程在线' in ctx.chapters['C01']['note']
    work = ctx.chapters['C02']
    assert '4 条指令' in work['lead']
    assert '发了不一定成功，一键多抽也只算一条' in work['note']
    assert not block(ctx.facts['bot_usage'][FIRST], 'mine')['note']
    ranks = {tuple(r['tags']): r for r in block(work, 'ranks')['items']}
    assert ranks['日常', '抽奖']['values'][:5] == [1, 2, 1, 2, None]
    assert ranks['日常', '抽奖', '/旧抽']['value'] == '1 次'
    assert ranks['日常', '抽奖', '/抽卡']['value'] == '1 次'
    assert block(work, 'results')['items'] == [{'label': '抽奖', 'value': '8 抽'}]
    assert dict((i['label'], i['value']) for i in block(work, 'contact')['items']) == {
        '呼唤我': '1 条', '提及我': '1 条', '直接回复我': '1 条', '我的固定回应': '2 条', '我的模板回应': '1 条'}
    assert block(ctx.chapters['C03'], 'deploy')['items'][-1]['value'] == '1 次'
    assert '8 抽' in text(ctx.people[FIRST]['B11']) and '8 抽' not in text(ctx.people[SECOND])
    assert '呼唤小埃' in text(ctx.people[SECOND]['B11'])
    assert '群体视角' in ctx.people['']['B11']['lead']
    assert block(ctx.people['']['B11'], 'group')['items'][0] == {'label': '抽奖', 'value': '2 次'}
    assert not ctx.facts['bot_usage']['']['blocks']
    assert '一键抽奖' not in text(ctx.facts['bot_usage'][SECOND])
    assert '更新' not in text(ctx.facts['bot_usage'][FIRST])
    assert 'mine' not in text(work)
    for forbidden in [FIRST, SECOND, BOT, 'message-', '仅参数', '我在！', '故事正文', '岁末编辑信', '新写法']:
        assert forbidden not in text(ctx.chapters)


def test_templates_stories_and_editorial_require_current_approval():
    ctx = sample()
    build(ctx)
    approve(ctx)
    build(ctx)
    assert block(ctx.chapters['C02'], 'classics')['items'][0]['clip'] == 'a' * 32
    stories = ctx.chapters['C05']
    assert '故事正文' in text(stories) and '岁末编辑信' in text(stories)
    assert '模板回应 · 已退役' in text(stories) and '被回复 1 次' in text(stories)
    assert '新写法' in text(ctx.chapters['C04']) and '2 次 · 2 人' in text(ctx.chapters['C04'])
    ctx.sources['bot']['letter'] = '改过的信'
    ctx.sources['bot']['features'][0]['evidence'] = '替换依据'
    ctx.sources['bot']['stories'][0]['anchor'] = 'absent'
    ctx.candidates.clear()
    build(ctx)
    assert '改过的信' not in text(ctx.chapters) and '新写法' not in text(ctx.chapters)
    assert '故事正文' not in text(ctx.chapters)


def test_template_slots_and_overlapping_evidence_never_double_count():
    ctx = sample()
    ctx.rows.append(row(10, BOT, '得到 3 点，消耗 2 点'))
    ctx.rows.append(row(11, BOT, '得到  点，消耗 2 点'))
    ctx.sources['bot']['replies'].append(verified(id='cost', kind='template', text='得到 {} 点，消耗 {} 点', from_ms=START))
    build(ctx)
    assert block(ctx.chapters['C02'], 'contact')['items'][-1]['value'] == '2 条'
    ctx.sources['bot']['replies'].append(verified(id='overlap', kind='fixed', text='得到 3 点，消耗 2 点', from_ms=START))
    ctx.candidates.clear()
    build(ctx)
    assert block(ctx.chapters['C02'], 'contact')['items'][-1]['value'] == '1 条'


def test_busy_half_open_windows_ignore_internal_markers():
    ctx = sample()
    ctx.rows = [row(0, FIRST, '/抽奖'), row(300, SECOND, '/抽奖'), row(600, SECOND, '/抽奖'),
                row(601, BOT, '中断', gap=True), row(602, SECOND, '/抽奖')]
    build(ctx)
    busy = block(ctx.chapters['C02'], 'busy')['items']
    assert busy[0]['value'] == '3 次' and '00:00:00' not in busy[0]['note'] and '00:05:00' in busy[0]['note']
    assert busy[1]['value'] == '602 秒'
    assert '缺口' not in block(ctx.chapters['C02'], 'busy')['note']
    assert block(ctx.chapters['C02'], 'hours')['items'][0]['values'] == [4, 4]


def test_command_does_not_bridge_removed_image_or_use_a_later_version():
    ctx = sample()
    ctx.rows = [row(1, FIRST, '/抽'), row(2, FIRST, '/抽卡'), row(3, SECOND, '/抽奖')]
    ctx.rows[0]['parts'].extend([dict(type='image', key='x'), dict(type='text', text='奖')])
    ctx.rows[2]['parts'].append(dict(type='image', key='x'))
    build(ctx)
    assert ctx.facts['bot_counts'] == {SECOND: {'抽奖': 1}}
    assert '群体视角' in ctx.people[FIRST]['B11']['lead']


def test_no_history_no_inferred_commands_or_raw_mixed_messages():
    ctx = BookContext(rows=[row(1, FIRST, '/抽卡'), row(2, BOT, '私密前段')])
    ctx.rows[1]['parts'].extend([dict(type='image', key='x'), dict(type='text', text='私密后段')])
    build(ctx)
    assert not ctx.facts['bot_counts'] and not ctx.chapters['C03']['blocks']
    assert not ctx.chapters['C04']['blocks'] and '私密' not in text(ctx.candidates)
    page = ctx.people[FIRST]['B11']
    assert page['lead'] == '群体视角 · 这份记录里，我没法确认大家发过哪些指令。'
    assert not page['blocks'] and not ctx.facts['bot_usage'][FIRST]['blocks']
    for chapter in (page, ctx.chapters['C02']):
        assert '没用过' in chapter['note'] and '不代表' in chapter['note']
        assert '一键多抽' not in text(chapter)
    empty = BookContext()
    build(empty)
    assert set(empty.people) == {''} and 'B11' in empty.people['']


def repository(root, commits):
    """在 pytest 隔离目录建立合成对象库，不检出或暂存任何文件。"""
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    stream = bytearray()
    for offset, files in commits:
        stream.extend(f'commit HEAD\ncommitter Test <test@example.invalid> {START // 1000 + offset} +0800\ndata 1\nx\n'.encode())
        for path, content in files.items():
            if path == 'app':
                stream.extend(b'M 160000 ' + b'f' * 40 + b' app\n')
            else:
                data = content.encode()
                stream.extend(f'M 100644 inline {path}\ndata {len(data)}\n'.encode() + data + b'\n')
        stream.extend(b'\n')
    subprocess.run(['git', '-C', str(root), 'fast-import', '--quiet'], input=stream, check=True)


@pytest.mark.parametrize('before_end', [0, 1])
def test_calendar_uses_each_repository_snapshot_not_chat_or_last_counted_commit(tmp_path, before_end):
    main, app = tmp_path / 'main', tmp_path / 'client'
    feb = 31 * 86400
    cutoff = START + (feb + 86400) * 1000
    repository(main, [(-1, {'a.py': 'old'}), (0, {'a.py': 'new'}), (feb - 1 - before_end, {'app': ''}),
                      (feb + 86401, {'a.py': 'late'})])
    repository(app, [(feb, {'lib/main.dart': 'first'}), (feb + 1, {'lib/x.g.dart': 'generated'})])
    history = scan_history(main, cutoff, app)
    ctx = BookContext(rows=[row(1, FIRST, '群聊', ms=cutoff)], stats=dict(start_ms=START + feb * 1000, cutoff_ms=cutoff),
                      sources={'bot': {'history': history}})
    build(ctx)
    blocks = ctx.chapters['C03']['blocks']
    main_days, app_days = [b['items'] for b in blocks if b['key'] == 'calendar']
    assert main_days[-1]['values'] == [None, 1]
    assert main_days[-2]['values'] == [None, 0]
    assert main_days[-3]['values'] == [0, None]  # 只有指针变化，快照有效但不计提交。
    assert main_days[0]['values'] == [1, None]
    assert app_days[-3]['values'] == [None, None]
    assert app_days[-2]['values'] == [1, 0]
    assert app_days[-1]['values'] == [None, 1]
    main_scale, app_scale = [b for b in blocks if b['key'] == 'scale']
    assert text(blocks).count('子模块指针') == text(blocks).count('语言和模块') == 1
    assert '2026年01月31日' in text(main_scale) and '2026年02月01日' in text(app_scale)
    assert '截至统计日' not in text(blocks) and '全年累计' not in text(blocks)
    main_commits, app_commits = [b for b in blocks if b['key'] == 'commits']
    assert ('未满整月' in text(main_commits)) == bool(before_end)
    assert '未满整月' in text(app_commits) and '02月01日 00:00:01' in text(app_commits)
    assert main_commits['items'][0]['value'] == '1 次 · 截至 01月31日'
    assert app_commits['items'][0]['value'] == '1 次 · 截至 02月01日'
    assert '02月01日 00:00:01' in text([b for b in blocks if b['key'] == 'calendar'][1])
    del history['main']['head_ms']
    with pytest.raises(ValueError, match='重新生成'):
        build(ctx)


def test_only_pointer_snapshots_prove_zero_inside_their_own_range(tmp_path):
    repo = tmp_path / 'main'
    last = 31 * 86400 - 1
    repository(repo, [(86400, {'app': ''}), (last, {'app': ''})])
    ctx = BookContext(rows=[row(last, FIRST, '群聊')], sources={'bot': {'history': scan_history(repo, START + last * 1000)}})
    build(ctx)
    page = ctx.chapters['C03']
    days = block(page, 'calendar')['items']
    assert days[0]['values'] == [None, None] and days[1]['values'] == [0, None]
    assert days[-1]['values'] == [0, 1]
    assert '1 月未满整月' in block(page, 'commits')['note']  # 截止在月末最后一秒，但月初缺一天。


def test_only_prior_year_snapshot_does_not_prove_zero_activity(tmp_path):
    repo = tmp_path / 'main'
    repository(repo, [(-1, {'a.py': 'previous'})])
    ctx = BookContext(rows=[row(1, FIRST, '有群聊')], sources={'bot': {'history': scan_history(repo, START + 1000)}})
    build(ctx)
    page = ctx.chapters['C03']
    assert block(page, 'calendar')['items'][0]['values'] == [None, 1]
    assert '2025年12月31日' in text(block(page, 'scale')) and '未覆盖' in text(page)
    assert '0 次' not in text(page) and '净变化' not in text(page)
    assert all(b['key'] != 'code' for b in page['blocks'])


def test_independent_git_history_and_menu_evidence(tmp_path):
    main, app = tmp_path / 'main', tmp_path / 'client'
    repository(main, [(-1, {'plugins/menu.py': 'text("旧菜单 /旧抽")\n', 'core/config.py': 'BOTERO_VERSION="1"\n'}),
                      (0, {'plugins/menu.py': 'text("新菜单 /抽卡")\n', 'core/config.py': 'BOTERO_VERSION="2"\n',
                           'webapp/page.js': 'one\ntwo\n', 'webapp/vendor/no.js': 'vendored\n',
                           'test/test_page.py': 'test\n', 'README.md': '文档\n', 'binary.py': 'a\0b'}),
                      (1, {'app': ''}), (2, {'core/a.py': 'new\n'}), (10, {'core/late.py': 'late\n'})])
    repository(app, [(-1, {'lib/app.dart': 'before\n'}), (1, {'lib/app.dart': 'after\nnext\n',
                      'lib/x.g.dart': 'generated\n', 'lib/generated/ignore.dart': 'ignored\n',
                      'pubspec.yaml': 'version: 1.0.0+2\n'})])
    history = scan_history(main, START + 9000, app)
    assert history['main']['first']['lines'] == {'机器人': 2}
    assert history['main']['last']['lines'] == {'机器人': 3, '网站': 2, '测试': 1, '文档': 1}
    assert history['main']['days'] == {'2026-01-01': 2}
    assert history['main']['changes']['机器人'] == dict(added=3, deleted=2)
    assert history['main']['months']['2026-01']['网站'] == dict(added=2, deleted=0)
    assert history['app']['days'] == {'2026-01-01': 1}
    assert history['app']['last']['languages'] == {'Dart': 2}
    assert history['app']['versions'][0]['version'] == '1.0.0+2'
    assert len(history['main']['versions']) == 1 and len(history['main']['menus']) == 2
    assert 'app' not in scan_history(main, START + 9000)
    with pytest.raises(ValueError):
        scan_history(main, START + 9000, main)
    ctx = sample()
    ctx.sources['bot']['history'] = history
    build(ctx)
    assert '旧菜单 /旧抽' not in text(ctx.chapters)
    approve(ctx)
    build(ctx)
    assert [item['value'] for item in block(ctx.chapters['C04'], 'menus')['items']] == ['旧菜单 /旧抽', '新菜单 /抽卡']
    assert history['main']['head'] not in text(ctx.chapters)
    assert '不代表群里当天就能用上' in ctx.chapters['C03']['note']
    assert '不一定是群里开始用的日子' in block(ctx.chapters['C04'], 'menus')['note']
    assert 'Dart' in text(ctx.chapters['C03']) and 'Dart' not in ctx.chapters['C03']['lead']
    growth = ctx.chapters['C03']['blocks'][0]
    assert growth['key'] == 'code'
    assert [(i['label'], i['value']) for i in growth['items']] == [('新增', '7 行'), ('删除', '3 行')]
    assert 'App' in growth['note'] and '文档' in growth['note']
    ctx.sources['bot']['history']['app']['cutoff_ms'] += 1
    with pytest.raises(ValueError, match='同一批'):
        build(ctx)
