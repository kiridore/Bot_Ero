"""离线浏览器验收：py -3.13 test/browser/paper.py layout|core|motion|christmas [--screenshots 目录]。"""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Page, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / 'webapp/static'
SHARED = ROOT / 'core/web/static'
ORIGIN = 'https://paper.test'
NAV = json.loads((ROOT / 'webapp/timeline/entries.json').read_text(encoding='utf-8'))

# 路由 → 真实 HTML、必须由页面渲染出来的内容（不以 body、加载提示或错误页为准）。
PAGES = {
    '/': ('timeline', '.tl-nav-sublink', '.tl-item .tl-title'),
    '/forum': ('forum', '#tagNav a:nth-child(7)', '.forum-title'),
    '/forum/1': ('forum_detail', '#postBody p', '.forum-comment-body'),
    '/forum/new': ('forum_new', '#editor .richtext-toolbar'),
    '/forum/tags': ('forum_tags', '.forum-title'),
    '/gallery': ('index', '.card-placeholder', '#authArea .user-chip'),
    '/profile': ('profile', '.heatmap-cell', '.title-card'),
    '/profile/checkin': ('checkin', '.checkin-drop'),
    '/profile/schedule': ('schedule', '.cal-cell', '.alarm-item'),
    '/profile/shop': ('shop', '.shop-item'),
    '/profile/settings': ('settings', '#charPublicToggle', '.settings-title-row'),
    '/guestbook': ('guestbook', '.guestbook-content'),
    '/trpg': ('trpg', '#trpgMain article'),
    '/trpg/coc': ('trpg_coc', '#char_name', '#skillName'),
    '/trpg/char/10001/1': ('char_view', '#charViewMain .trpg-table'),
    '/trpg/levelup/1': ('trpg_levelup', '#submitLevelUp'),
    '/trpg/records': ('trpg_records', '.trpg-party-member', '#recordList .trpg-badge'),
    '/trpg/records/88/20261216': ('trpg_record', '.trpg-text'),
    '/activities': ('activities', '#activeActivities .member-chip', '#archiveActivities .activity-link'),
    '/activities/9': ('activities_detail', '.xmas-poster img', '.work-img', '#shareBtn'),
    '/activities/10/manage': ('activities_manage', '#mDesc .richtext-toolbar', '#actionRow button'),
    '/activities/new': ('activities_new', '#description .richtext-toolbar'),
    '/live': ('live', '#liveVideo', '#livePlayBtn', '.viewer-tag'),
    '/tools': ('tools', '.tools-card', '.tl-nav-sublink'),
    '/weekly/2026-12-14': ('weekly', '.weekly-headline-body', '.weekly-quote'),
    '/login': ('login', '#loginKey', '#loginSubmit'),
    '/donate': ('donate', '.donate-card img'),
}

ME = dict(user_id='10001', display_name='山间小雨', avatar_url='/static/favicon.png')
WHEN = '2026-12-16 13:25:08'
THUMB = '/thumb/10001/1.svg'
BLUR = '/thumb/10002/3.svg?blur=1'
CHECKINS = [dict(**ME, id=i, checkin_date=WHEN, thumbnail_url=f'/thumb/10001/{i}.svg',
                 image_url=f'/media/10001/{i}.svg') for i in (1, 2)]
GALLERY = CHECKINS + [
    dict(id=3, user_id='10002', display_name='林风', checkin_date=WHEN, thumbnail_url=BLUR, image_url=BLUR),
    dict(id=4, user_id='10003', display_name='白露', checkin_date=WHEN, thumbnail_url='', image_url=''),
]
MEDIA = {item[k] for item in GALLERY for k in ('thumbnail_url', 'image_url') if item[k]}
TAGS = ['站务', '讨论', '绘画', '读书会', '生活随笔', '跑团记录']
AUTHOR = dict(author_user_id=ME['user_id'], author_name=ME['display_name'], author_avatar=ME['avatar_url'], created_at=WHEN)
POSTS = [dict(**AUTHOR, id=i, title=title, type=kind, tags=TAGS[:2], view_count=102) for i, (kind, title) in enumerate([
    ('announce', '本周六的冬日读书会，欢迎大家来报名'), ('post', '山路尽头的旧书店'), ('poll', '下一期读什么？')], 1)]
STREAKS = dict(current_daily=17, longest_daily=128, current_weekly=9, longest_weekly=42)
TITLE = dict(id=1, name='风雨无阻', description='连续打卡一周', rarity='稀有', unlocked=True, progress=1)
TODAY = date.today()
ALARM = dict(id=1, fire_at=f'{TODAY} 19:00:00', time='19:00', is_private=True, is_mine=True,
             creator_name=ME['display_name'], content='参加读书会')
ATTRS = '力量 敏捷 体质 智力 感知 魅力'.split()
SCORES = dict(str_score=15, dex_score=12, con_score=14, int_score=10, wis_score=12, cha_score=8)
CHAR = dict(**ME, **SCORES, id=1, char_name='艾琳', race='人类', class_name='战士', level=3, xp=2800,
            can_level_up=True, hp=27, current_hp=22, ac=15, prof_bonus=2, initiative=1, passive_perception=11,
            hit_dice='3d10', scores=SCORES, skill_mods={'运动': 4}, save_mods=dict.fromkeys(ATTRS, 1))
PLAYER = dict(**ME, nickname=ME['display_name'], char_id=1, char_name=CHAR['char_name'], role='pl')
RECORD = dict(group_id='88', group_name='山谷疑云', start_dir='20261216', start=WHEN, state='recording',
              player_count=1, message_count=1, rules_name='DND 5E', my_role=PLAYER)
MEMBER = dict(user_id=ME['user_id'], nickname=ME['display_name'], seq=1, status='pending')
ACT = dict(id=10, title='冬日绘画接龙', type='relay', status='open', created_at=WHEN, created_by=ME['user_id'],
           description='一起画下冬天的街道。', hours_per_user=48, members=[MEMBER], done_count=0, member_count=1)
ARCHIVE = dict(ACT, id=9, title='星芒节之夜', status='finished', finished_at=WHEN, done_count=1,
               members=[dict(MEMBER, status='done', content='冬夜', images=[THUMB])])
WEEK = dict(week_key='2026-12-14', issue=12, start='2026-12-14', end='2026-12-21', total_messages=1132, total_chars=23010)

EDITION = dict(revision='a' * 32, chapters=['00'])
API = {
    'auth/me': ME, 'nav': NAV,
    'timeline': dict(events=[dict(id='event1', seq=1, actor=ME, received_at=WHEN, title='完成了今日打卡',
                                  data=dict(images=[item['thumbnail_url'] for item in CHECKINS]))]),
    'timeline/poll': dict(count=0),
    'users': dict(users=[ME]), 'checkins': dict(total=len(GALLERY), items=GALLERY, has_more=False),
    'forum/tags': dict(tags=[dict(name=t, created_at=WHEN, post_count=12) for t in TAGS]),
    'forum/posts': dict(items=POSTS),
    'forum/posts/1': dict(POSTS[0], body_json=json.dumps(dict(type='doc', content=[dict(
        type='paragraph', content=[dict(type='text', text='周六下午三点，图书馆见。')])]))),
    'forum/posts/1/comments': dict(total=1, items=[dict(**AUTHOR, id=5, body_text='期待再见！')]),
    'me/profile': dict(**ME, points=321, streaks=STREAKS, year=TODAY.year, titles=[TITLE], titles_unlocked=1,
                       titles_total=10, heatmap=[dict(date=str(date(TODAY.year, 1, 1) + timedelta(days=i)),
                                                     level=i % 5, count=i % 5) for i in range(365)]),
    'me/checkins': dict(page=1, items=CHECKINS, has_more=False), 'me/day': dict(items=CHECKINS),
    'me/redeem/history': dict(items=[dict(code='TEST-ONLY-CODE', description='积分 +10', used_at=WHEN)]),
    'me/checkin/status': dict(streaks=STREAKS, week_start=WEEK['start'], week_end=WEEK['end'], week_image_count=25,
                              max_images=9, max_bytes=10485760),
    'me/calendar': dict(days={str(TODAY): [ALARM]}), 'me/alarms': dict(items=[ALARM]),
    'me/shop': dict(points=321, refresh_hint='每周一更新', items=[dict(id='01', cost=100, description='打卡补签卡',
                                                                 stock_label='3', affordable=True, can_buy=True)]),
    'me/titles/settings': dict(equipped=[], max_equipped=3, unlocked=[TITLE]),
    'me/settings': dict(privacy=dict(char_public=True, checkin_display_private='text', checkin_display_group='show')),
    'guestbook': dict(items=[dict(id=1, content='愿每一页都有好消息。', created_at=WHEN, like_count=8)]),
    'trpg/rules': dict(races={'人类': {}}, classes={'战士': dict(hp_die=10)}, attributes=ATTRS,
                       skills={'运动': '力量'}, xp_thresholds=[0, 300, 900, 2700]),
    'me/characters': dict(current_id=1, characters=[CHAR, dict(**ME, id=2, char_name='夏洛', rules='coc7th',
                        occupation='记者', age=28, hp=11, mp=12, san=60, mov=8)]),
    'me/characters/1': CHAR, 'characters/10001/1': CHAR,
    'trpg/coc/options': dict(occupations=[dict(name='记者')], skill_base={'侦查': 25, '聆听': 20, '信誉评级': 0}),
    'trpg/parties': dict(parties=[dict(group_id='99', group_name='雾都', rules_name='DND 5E', dm_name='林风',
                                      members=[PLAYER], member_count=1, prepared_count=0)]),
    'trpg/records': dict(records=[RECORD, dict(RECORD, start_dir='20261215', state='ended', end=WHEN)]),
    'trpg/records/88/20261216': dict(RECORD, total=1, participants=[dict(PLAYER, sheet_start=CHAR)],
                                    messages=[dict(PLAYER, time=1797427508, segments=[dict(type='text', text='我们出发了。')])]),
    'activities': dict(items=[ACT, ARCHIVE]), 'me/activities': dict(items=[dict(ACT, my_status='pending')]),
    'activities/9': ARCHIVE, 'activities/9/me': dict(can_submit=False),
    'activities/10': ACT, 'activities/10/announce': dict(announce='欢迎参加冬日接龙。'),
    'live/status': dict(online=True), 'live/heartbeat': dict(ok=True),
    'live/viewers': dict(viewers=[dict(name=ME['display_name'], member=True)]),
    'tools/tags': dict(tags=[dict(name='阅读', count=1)]),
    'tools': dict(items=[dict(id=1, title='在线书架', tags=['阅读'], url=ORIGIN, domain='paper.test',
                             description='共享书单', created_by=ME['user_id'], created_by_name=ME['display_name'],
                             created_by_avatar=ME['avatar_url'])]),
    'weekly': dict(items=[WEEK]),
    'weekly/2026-12-14': dict(period=WEEK, headline=dict(title='冬日来信', body='本周大家分享了不少好书。'),
                              checkin=dict(total=42, users=12, daily_avg=6, remedy=2), lottery=dict(total_draws=8, per_user=2),
                              voices=dict(quotes=[dict(name='林风', text='明天一起读书吧。', at=WHEN)])),
    'donate/images': dict(images=['sample.svg']),
}

# 只替换站外 Tiptap 依赖，编辑器容器、工具栏仍由共享 richtext.js 创建。
EDITOR = '''export default {};
export class Editor {
  constructor({element, content}) {
    this.node = document.createElement('div');
    this.node.className = 'ProseMirror';
    this.node.innerHTML = RichText.render(content);
    element.append(this.node);
    this.setEditable(true);
  }
  setEditable(enabled) { this.node.contentEditable = enabled; }
}'''


def image(route: Route):
    color = '#507362' if '1.svg' in route.request.url else '#ac674c'
    route.fulfill(content_type='image/svg+xml', body=f'''<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">
      <rect width="800" height="600" fill="#e2dac3"/><circle cx="530" cy="160" r="90" fill="#c48e53"/>
      <path fill="{color}" d="M0 400L280 150L620 500L800 300V600H0Z"/></svg>''')


failures = set()


def check(ok, message):
    if not ok and message not in failures:
        failures.add(message)
        print('FAIL:', message, flush=True)


def respond(route: Route):
    url = urlsplit(route.request.url)
    path = url.path
    if url.hostname == 'esm.sh' and path.startswith('/@tiptap/'):
        return route.fulfill(body=EDITOR, content_type='text/javascript', headers={'Access-Control-Allow-Origin': ORIGIN})
    if url.hostname == 'paper.test':
        if path in PAGES:
            return route.fulfill(path=STATIC / (PAGES[path][0] + '.html'))
        if path == '/api/yearbook/2026/edition':
            return route.fulfill(json=EDITION, headers={'X-Yearbook-Entry': '1'})
        if path.startswith('/api/') and path[5:] in API:
            return route.fulfill(json=API[path[5:]])
        if route.request.url.removeprefix(ORIGIN) in MEDIA or path == '/donate/media/sample.svg':
            return image(route)
        if path in ('/favicon.ico', '/api/tools/icon'):
            return route.fulfill(path=STATIC / 'favicon.png')
        for prefix, root in (('/static/', STATIC), ('/shared/', SHARED)):
            if path.startswith(prefix):
                file = (root / path[len(prefix):]).resolve()
                if file.is_relative_to(root) and file.is_file():
                    return route.fulfill(path=file)
    check(False, f'未匹配请求 {route.request.url}')
    route.abort()


def new_page(browser, theme='', reduce=False) -> Page:
    page = browser.new_page(viewport=dict(width=390, height=844), offline=True, service_workers='block',
                            reduced_motion='reduce' if reduce else 'no-preference', locale='zh-CN')
    page.set_default_timeout(4000)
    page.route('**/*', respond)
    page.on('pageerror', lambda e: check(False, f'{page.url}: {e.stack or e}'))
    page.on('console', lambda m: check(m.type != 'error', f'{page.url}: {m.text}'))
    page.add_init_script(f'''
        localStorage.setItem('botero_theme', {json.dumps(theme)});
        if (location.pathname === '/login') {{
          localStorage.removeItem('botero_gallery_session');
          document.cookie = 'botero_key=;Max-Age=0;path=/';
        }} else localStorage.setItem('botero_gallery_session', JSON.stringify({json.dumps(dict(ME, token='offline'))}));
    ''')
    return page


def ready(page, path):
    for selector in PAGES[path][1:]:
        page.locator(selector).first.wait_for()
    check(page.url == ORIGIN + path, f'{path} 跳转到 {page.url}')
    page.evaluate('document.fonts.ready')
    invalid = page.evaluate(r'''document.body.innerText.split('\n').filter(s => /undefined|NaN|加载失败/.test(s))''')
    check(not invalid, f'{path} 渲染异常 {invalid}')


def visit(page, path):
    page.goto(ORIGIN + path)
    ready(page, path)


def snapshot(page, directory, label):
    if directory:
        page.screenshot(path=directory / f'{label}.png', full_page=True, animations='disabled')


def layout(browser, shots):
    assert len(PAGES) == 27 and {v[0] for v in PAGES.values()} == {f.stem for f in STATIC.glob('*.html')}
    for theme in ('', 'dark', 'mono'):
        page = new_page(browser, theme, reduce=True)
        for path, (name, *_) in PAGES.items():
            page.set_viewport_size(dict(width=390, height=844))
            visit(page, path)
            actual, paper = page.evaluate('''() => [document.documentElement.dataset.theme || '',
                getComputedStyle(document.documentElement).getPropertyValue('--paper').trim()]''')
            r, g, b = bytes.fromhex(paper.removeprefix('#'))
            palette = {'': r > g > b > 200, 'dark': max(r, g, b) < 100, 'mono': min(r, g, b) > 200 and abs(r-b) < 8}
            check(actual == theme and palette[theme], f'{name} 预期主题 {theme or "paper"}，实际 {actual} {paper}')
            for width in (390, 320, 768, 1440):
                page.set_viewport_size(dict(width=width, height=844))
                size = page.evaluate('''async () => {
                    await new Promise(requestAnimationFrame);
                    return document.documentElement.scrollWidth;
                }''')
                label = f'{name}-{width}-{theme or "paper"}'
                check(size <= width, f'{label} 整页宽度 {size}px')
                snapshot(page, shots, label)
        page.close()
        print(f'layout: {theme or "paper"} 27 pages × 4 widths', flush=True)


def christmas(browser, shots):
    title = '2026 板油星芒节之夜'
    path = ORIGIN + '/activities/9'
    api = ORIGIN + '/api/activities/9'
    poster = '/static/img/activity9_christmas.jpg'
    member = dict(MEMBER, images=[], next_user_id='10002')
    partner = dict(member, user_id='10002', nickname='林风', seq=2, next_user_id=ME['user_id'])
    act = dict(ACT, id=9, title=title, type='match', status='running', members=[member, partner],
               created_by='10002', signup_deadline='2026-12-20 22:00:00', deadline='2026-12-24 20:00:00')
    me = dict(member=member, can_submit=True)
    for theme in ('', 'dark', 'mono'):
        page = new_page(browser, theme, reduce=True)
        page.route(api, lambda r: r.fulfill(json=act))
        page.route(api + '/me', lambda r: r.fulfill(json=me))
        page.goto(path)
        heading = page.locator('.xmas-letter h1')
        assert heading.inner_text() == title
        assert page.locator('.member-me .member-next').inner_text() == '下家：林风'
        assert not page.locator('.works-head a').count() and page.locator('#submitBtn').is_visible()
        assert page.locator('.info-table td:first-child').all_inner_texts() == [
            '类型', '发起时间', '报名结束', '截止时间', '当前状态', '参加人员']
        assert act['description'] not in page.locator('main').inner_text()
        for width in (390, 320, 560, 561, 760, 761, 768, 1440):
            height = 900 if width == 1440 else 844
            page.set_viewport_size(dict(width=width, height=height))
            page.wait_for_function("""() => {
                const img = document.querySelector('.xmas-cover img');
                return img.currentSrc.endsWith(innerWidth <= 560 ? 'snow-phone.webp' : 'snow-wide.webp')
                    && img.complete && img.naturalWidth > 0;
            }""")
            label = f'christmas-{theme or "paper"}-{width}'
            if width in (390, 1440):
                y = page.locator('.works-head h2').first.bounding_box()['y']
                print(f'{label}: y={y:.1f}')
                assert y <= (550 if width == 390 else 650)
                for item in (heading, page.get_by_text(act['deadline']), page.locator('.status-badge')):
                    box = item.bounding_box()
                    assert 0 <= box['y'] < box['y'] + box['height'] <= height
                snapshot(page, shots, label)
            for value in (title, title + ' · 一起拆开来自远方的圣诞礼物', 'snow' * 22):
                heading.evaluate('(el, text) => el.textContent = text', value)
                # 手机树顶在画面高度 37.4% 处；横幅在宽度 76.6% 以右。
                assert heading.evaluate("""el => {
                    const h = el.getBoundingClientRect(), i = document.querySelector('.xmas-cover img').getBoundingClientRect();
                    return document.documentElement.scrollWidth <= innerWidth && el.scrollWidth <= el.clientWidth + 1
                        && el.scrollHeight <= el.clientHeight + 1 && (innerWidth <= 560
                            ? h.bottom <= i.top + i.height * .374 : h.right <= i.left + i.width * .766);
                }"""), (label, value)
            heading.evaluate('(el, text) => el.textContent = text', title)
        link = page.locator('.xmas-poster')
        link.hover()
        assert not page.locator('.xmas-letter').evaluate('el => el.getAnimations({subtree:true}).length')
        assert link.get_attribute('href') == poster and link.get_attribute('target') == '_blank'
        assert link.get_attribute('rel') == 'noopener'
        link.focus()
        assert link.evaluate('el => el === document.activeElement')
        if not theme:
            page.context.route(ORIGIN + poster, respond)
            with page.expect_popup() as opened:
                page.keyboard.press('Enter')
            original = opened.value
            original.wait_for_load_state()
            assert original.url == ORIGIN + poster and original.locator('img').evaluate('i => i.naturalWidth > 0')
            original.close()
            assert page.url == path
        page.close()

    page = new_page(browser)
    images = []
    page.on('request', lambda r: images.append(r.url) if '/static/img/' in r.url else None)
    page.route(ORIGIN + '/activities/10', lambda r: r.fulfill(path=STATIC / 'activities_detail.html'))
    page.route(ORIGIN + '/api/activities/10/me', lambda r: r.fulfill(json=me))
    page.goto(ORIGIN + '/activities/10')
    assert page.locator('.info-table strong').inner_text() == ACT['title']
    assert page.get_by_text('详情', exact=True).is_visible() and page.get_by_text(act['description']).is_visible()
    assert not page.locator('.xmas-letter').count() and not images

    # 用后端重新返回的状态驱动重绘，不替换页面的渲染函数或事件处理器。
    act.update(status='open', created_by=ME['user_id'], members=[partner])
    me.update(member=None, can_submit=False)
    page.route(api, lambda r: r.fulfill(json=act))
    page.route(api + '/me', lambda r: r.fulfill(json=me))

    def join(route):
        assert route.request.method == 'POST'
        act['members'].append(member)
        me.update(member=member, block_reason='not_started')
        route.fulfill(json={'ok': True})

    page.route(api + '/join', join)
    page.goto(path)
    assert page.locator('.status-badge').inner_text() == '报名中'
    assert page.locator('a[href="/activities/9/manage"]').is_visible()
    page.locator('#joinBtn').click()
    page.get_by_text('活动未开始，开始后才能提交').wait_for()
    assert not page.locator('#joinBtn').count()
    assert page.locator('.xmas-letter').count() == page.locator('.xmas-poster').count() == 1
    act.update(status='running', type='relay', members=[dict(member, received_at=WHEN)])
    me.update(can_submit=True)
    page.reload()
    page.locator('#turnCountdown').wait_for()
    assert page.locator('.works-head a').is_visible() and page.get_by_text('2 天').is_visible()
    assert page.locator('.status-badge').inner_text() == '进行中'
    page.route(api + '/submit', lambda r: r.fulfill(json={'ok': True}))
    page.locator('#myContent').fill('铃铛')
    with page.expect_request(api + '/submit') as posted:
        page.locator('#submitBtn').click()
    assert posted.value.method == 'POST' and '铃铛' in posted.value.post_data
    page.locator('#myContent:placeholder-shown').wait_for()
    act.update(ARCHIVE)
    me.update(member=None, can_submit=False)
    visit(page, '/activities/9')
    assert page.locator('.status-badge').inner_text() == '已结束'
    assert not page.locator('.works-head a, #submitBtn, #joinBtn').count()
    with page.expect_download() as download:
        page.locator('#shareBtn').click()
    assert download.value.suggested_filename == 'activity-9.png'
    assert int.from_bytes(download.value.path().read_bytes()[16:20], 'big') == 720
    act.update(status='cancelled', title=title)
    page.route('**/snow-*.webp', lambda r: r.fulfill(body=b'bad', content_type='image/webp'))
    page.reload()
    assert page.locator('.status-badge').inner_text() == '已取消'
    assert not page.locator('#joinBtn, #submitBtn, #shareBtn, .works-head a, .work-block').count()
    page.wait_for_function("document.querySelector('.xmas-cover img').complete")
    assert page.locator('.xmas-cover img').evaluate('i => !i.naturalWidth')
    assert page.locator('.xmas-cover h1').inner_text() == title and page.locator('.info-table').is_visible()
    snapshot(page, shots, 'christmas-no-image')
    page.close()


def settle(page):
    page.evaluate('''async () => {
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
        await Promise.allSettled(document.getAnimations()
            .filter(a => isFinite(a.effect.getComputedTiming().endTime)).map(a => a.finished));
    }''')


def yearbook_banner(browser, shots):
    for theme in ('', 'dark', 'mono'):
        page = new_page(browser, theme, reduce=True)
        page.clock.install()
        visit(page, '/')
        banner = page.locator('#tlYearbookBanner')
        link = banner.get_by_role('link', name='年度总结', exact=True)
        link.wait_for()
        assert banner.inner_text() == '🎉小埃年度总结出炉啦~来看看吧~'
        assert link.evaluate("a => getComputedStyle(a).textDecorationLine") == 'underline'
        for width, height in ((1440, 900), (390, 844), (320, 640)):
            page.set_viewport_size(dict(width=width, height=height))
            rect = banner.bounding_box()
            head = page.locator('.tl-head').bounding_box()
            assert rect['x'] == head['x'] and rect['width'] == head['width']
            assert head['y'] + head['height'] <= rect['y']
            assert rect['y'] + rect['height'] <= page.locator('.tl-item').first.bounding_box()['y']
            assert page.evaluate('document.documentElement.scrollWidth') <= width
            snapshot(page, shots, f'banner-{width}-{theme or "paper"}')
        page.set_viewport_size(dict(width=390, height=844))
        page.route('**/api/timeline/poll*', lambda route: route.fulfill(json={'count': 1}))
        page.clock.fast_forward(31_000)
        pill = page.locator('#tlNewEvents')
        pill.wait_for()
        bar, button = banner.bounding_box(), pill.bounding_box()
        y = page.locator('.tl-item').first.bounding_box()['y']
        assert bar['y'] + bar['height'] <= button['y']
        assert button['y'] + button['height'] <= y <= 720, y
        snapshot(page, shots, f'banner-poll-{theme or "paper"}')
        banner.click(position=dict(x=6, y=10))
        assert page.url == ORIGIN + '/'
        link.focus()
        page.keyboard.press('Shift+Tab')
        page.keyboard.press('Tab')
        assert link.evaluate("a => a.matches(':focus-visible') && getComputedStyle(a).outlineStyle !== 'none'")
        page.route(ORIGIN + '/yearbook/2026', lambda route: route.fulfill(body='ok'))
        link.press('Enter')
        page.wait_for_url(ORIGIN + '/yearbook/2026')
        page.route('**/api/yearbook/2026/edition', lambda route: route.fulfill(json=EDITION))
        visit(page, '/')
        assert banner.is_hidden() and banner.bounding_box() is None
        page.close()


def core(browser, shots):
    yearbook_banner(browser, shots)
    page = new_page(browser)
    assert len(NAV) == 12
    for run in range(3):
        visit(page, '/')
        page.locator('#tlYearbookBanner').wait_for()
        settle(page)
        names = page.locator('#tlNav .tl-nav-name:visible')
        assert names.all_text_contents() == [e['name'] for e in NAV]
        assert page.locator('.user-chip').first.inner_text().startswith(ME['display_name'])
        item = page.locator('.tl-item').first
        y = item.bounding_box()['y']
        print(f'core: timeline #{run+1} y={y:.1f}', flush=True)
        check(0 <= y <= 720 and page.evaluate('scrollY === 0') and item.evaluate('e => e.checkVisibility({checkOpacity:true})'),
              f'首页第 {run+1} 次首条不可见或超过 720px (y={y:.1f})')
    # 核对子操作的真实载荷，不读写系统剪贴板。
    page.evaluate('''Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async text => {window.copied = text;}}
    })''')
    for entry in NAV:
        if 'url' in entry:
            link = page.locator(f'#tlNav a[href="{entry["url"]}"]')
            assert entry['name'] in link.inner_text() and entry['desc'] in link.text_content()
        for action in entry.get('links', []):
            link = page.get_by_text(action['label'], exact=True)
            assert link.is_visible() and link.get_attribute('href') == action.get('url', '#')
            if 'copy' in action:
                link.click()
                assert page.evaluate('window.copied') == action['copy']
    snapshot(page, shots, 'timeline')

    page.locator('#tlNav a[href="/forum"]').click()
    ready(page, '/forum')
    settle(page)
    assert page.locator('#tagNav a:visible').count() == len(TAGS) + 1
    title = page.locator('.forum-title').first
    rect = title.bounding_box()
    print(f'core: forum y={rect["y"]:.1f}', flush=True)
    check(0 <= rect['y'] and rect['y'] + rect['height'] <= 844, f'首帖标题不在首屏 {rect}')
    assert title.inner_text() == POSTS[0]['title']
    assert page.locator('.forum-type:visible').all_text_contents() == ['公告', '长文', '投票']
    snapshot(page, shots, 'forum')
    title.click()
    ready(page, '/forum/1')
    assert page.locator('#postTitle').inner_text() == POSTS[0]['title']

    visit(page, '/gallery')
    page.wait_for_function('''() => [...document.querySelectorAll('.card img')].every(i => i.naturalWidth)''')
    settle(page)
    cards = page.locator('.day-masonry .card')
    xs = cards.evaluate_all('cards => cards.map(c => Math.round(c.getBoundingClientRect().left))')
    check(len(xs) == 4 and len(set(xs)) == 2, f'图库应为双列，实际 x={xs}')
    snapshot(page, shots, 'gallery')
    private = cards.filter(has=page.locator('.card-placeholder'))
    assert '白露' in private.inner_text() and '13:25:08' in private.inner_text()
    assert not private.locator('img,a,button').count()
    private.click()
    assert not page.locator('.lightbox').is_visible()
    page.locator(f'.card img[src="{BLUR}"]').click()
    page.locator('.lightbox:not(.is-loading) img').wait_for()
    assert page.locator('.lightbox img').get_attribute('src') == BLUR
    page.keyboard.press('Escape')
    page.locator('.lightbox').wait_for(state='hidden')

    for path in ('/profile', '/profile/checkin', '/profile/schedule', '/profile/shop', '/profile/settings'):
        visit(page, path)
        links = page.locator('.profile-nav a:visible')
        assert links.all_text_contents() == ['主页', '打卡', '日程', '商店', '设置']
        assert page.locator('.profile-nav a.active').get_attribute('href') == path
        wrapped = links.evaluate_all('''links => links.filter(a => {
            const r = document.createRange(); r.selectNodeContents(a);
            return new Set([...r.getClientRects()].map(b => Math.round(b.top))).size !== 1;
        }).map(a => a.textContent)''')
        check(not wrapped, f'{path} 导航拆行 {wrapped}')
        if path == '/profile':
            assert page.locator('.profile-stats strong:visible').all_text_contents() == ['17', '128', '9', '42']
            assert page.locator('.heatmap-cell').count() == 365
            snapshot(page, shots, 'profile')
            for tab, content in [('checkins', '.checkin-card'), ('redeem', '.redeem-history-row'), ('titles', '.title-card')]:
                page.locator(f'button[data-tab="{tab}"]').click()
                page.locator(content).first.wait_for()
                assert page.locator('.profile-tabs .active').get_attribute('data-tab') == tab

    visit(page, '/trpg')
    tabs = page.locator('.trpg-tab:visible')
    assert tabs.all_text_contents() == ['车卡', '跑团记录']
    assert page.locator('.trpg-tab[aria-current=page]').inner_text() == '车卡'
    current = page.locator('#trpgMain article').filter(has_text='艾琳')
    assert '当前' in current.inner_text() and 'HP 27' in current.inner_text()
    assert not current.get_by_role('button', name='设为当前').count()
    snapshot(page, shots, 'trpg')
    tabs.last.click()
    ready(page, '/trpg/records')
    assert page.locator('.trpg-tab[aria-current=page]').inner_text() == '跑团记录'
    assert page.locator('#recordList .trpg-badge:visible').all_text_contents() == ['录制中', '已结束']
    assert '艾琳' in page.locator('#recordList .trpg-row').first.inner_text()
    snapshot(page, shots, 'records')
    page.locator('#recordList .trpg-row').first.click()
    ready(page, '/trpg/records/88/20261216')
    assert page.locator('#recordState').inner_text() == '录制中'
    page.close()


# 保留原生动画。记录开播而不是事后查 running（短动效和已被移除的遮罩会漏掉）。
TRACE = '''
window.paperEffects = [];
const animate = Element.prototype.animate;
Element.prototype.animate = function(...args) {
    const animation = animate.apply(this, args);
    const effect = animation.effect;
    paperEffects.push({target:this, box:!!this.closest('.lightbox'), frames:effect.getKeyframes(),
                       ms:effect.getTiming().duration});
    return animation;
};
for (const event of ['animationstart', 'transitionrun']) {
    document.addEventListener(event, e => {
        if (e.target.closest('dialog, .lightbox') || e.animationName ||
            (e.target.matches('[data-reveal]') && e.propertyName === 'opacity')) {
            paperEffects.push({css:e.animationName || e.propertyName, tag:e.target.tagName, pseudo:e.pseudoElement});
        }
    }, true);
}
'''


def preview(page, path, reduce, shots):
    name = PAGES[path][0]
    label = f'{name}-{"reduce" if reduce else "normal"}'
    # 卡住网络响应，确认接管时图片尚未完成，再放行真实 load 事件。
    pending = []
    page.route(ORIGIN + THUMB, lambda route: pending.append(route))
    visit(page, path)
    thumbs = page.locator('.card img' if path == '/gallery' else '.tl-images img')
    thumbs.first.scroll_into_view_if_needed()
    settle(page)
    assert pending and not thumbs.first.evaluate('i => i.complete'), label
    page.unroute(ORIGIN + THUMB)
    for route in pending:
        image(route)
    thumbs.first.evaluate('i => i.decode()')
    settle(page)
    if not reduce:
        fades = thumbs.first.evaluate('''img => paperEffects.filter(a => a.target === img && a.frames[0].opacity != null)
            .map(a => [+a.frames[0].opacity, +a.frames.at(-1).opacity, a.ms])''')
        check(len(fades) == 1 and fades[0][0] < fades[0][1] == 1 and 120 <= fades[0][2] <= 180,
              f'{label} 新图应淡入一次，实际 {fades}')
    thumbs.first.click()
    box = page.locator('.lightbox:visible:not(.is-loading) img')
    box.wait_for()
    settle(page)
    assert box.evaluate('i => i.naturalWidth && i.src.endsWith("/media/10001/1.svg")')
    snapshot(page, shots, label)
    page.keyboard.press('Escape')
    page.locator('.lightbox:visible').wait_for(state='hidden')
    settle(page)
    if reduce:
        effects = page.evaluate('paperEffects.map(a => a.css ? `${a.tag}${a.pseudo}: ${a.css}` : a.frames)')
        check(not effects, f'{label} reduce 下出现动画 {effects}')
        return
    zooms = page.evaluate('''() => paperEffects.filter(a => a.box && a.frames[0].transform).map(a => {
        const start = new DOMMatrix(a.frames[0].transform);
        const end = new DOMMatrix(a.frames.at(-1).transform);
        if (start.a < end.a && Math.hypot(start.e, start.f) > 1) return 'open';
        if (end.a < start.a && Math.hypot(end.e, end.f) > 1) return 'close';
        return a.frames;
    })''')
    check(zooms == ['open', 'close'], f'{label} 未从缩略图展开并收回 {zooms}')
    # 同一任务重开，不能用 Playwright 点击等待旧遮罩消失，否则测不到竞态。
    thumbs.first.click()
    box.wait_for()
    settle(page)
    thumbs.nth(1).evaluate('''img => {
        document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape'}));
        img.click();
    }''')
    page.wait_for_timeout(500)  # 跨过旧遮罩的 400ms 兜底清理
    assert box.count() == 1 and box.evaluate('i => i.naturalWidth && i.src.endsWith("/media/10001/2.svg")'), label
    assert page.url == ORIGIN + path
    page.keyboard.press('Escape')
    page.locator('.lightbox:visible').wait_for(state='hidden')


def motion(browser, shots):
    for reduce in (False, True):
        page = new_page(browser, reduce=reduce)
        page.add_init_script(TRACE)
        for path in ('/gallery', '/'):
            preview(page, path, reduce, shots)
        if reduce:
            visit(page, '/profile')
            page.locator('.heatmap-cell').first.click()
            page.locator('#dayDialog[open] img').first.wait_for()
            settle(page)
            page.keyboard.press('Escape')
            page.locator('#dayDialog').wait_for(state='hidden')
            settle(page)
            check(not page.evaluate('paperEffects.length'), '个人区 reduce 下弹窗、遮罩或进场有动画')
        page.close()
    page = new_page(browser)
    page.route('**/shared/motion.js*', lambda r: r.fulfill(body='', content_type='text/javascript'))
    for path, selector in (('/gallery', '.card'), ('/', '.tl-item')):
        visit(page, path)
        assert page.evaluate('typeof Motion === "undefined"')
        assert page.locator(selector).first.evaluate('e => e.checkVisibility({checkOpacity:true})'), path
    page.close()


if __name__ == '__main__':
    suites = {'layout': layout, 'core': core, 'motion': motion, 'christmas': christmas}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=suites)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        suites[args.suite](browser, args.screenshots)
        browser.close()
    if failures:
        raise SystemExit(f'{args.suite}: {len(failures)} failures')
    print(f'{args.suite}: PASS')
