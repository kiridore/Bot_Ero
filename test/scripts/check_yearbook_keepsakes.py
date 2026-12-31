"""ON-08：同一份合成成品从制作到目录、跨人、撤版与下载中断。"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from secrets import token_hex
import tempfile
from urllib.parse import urlencode

from PIL import Image, ImageChops

from check_yearbook_access import AUTHOR, OTHER, READER, get, read
from yearbook_online_fixture import HIGH, IMAGE, SINGLE, equip_titles, setup

API = '/api/yearbook/2026'
SHELF = API+'/souvenirs'
EXPORT = API+'/exports/'


def install(f):
    from scripts.yearbook import keepsakes
    from test.test_yearbook_keepsakes import sample

    ctx = sample()
    person = f.people[AUTHOR]
    profile = read(f.folder / f'people/{person}.json')
    profile.update(nickname=ctx.names['owner'], pages=list(ctx.people['owner'].values()))
    files = {f'people/{person}.json': profile}
    owners = {'*': 'public', 'owner': person, '': 'guest', **{u: f.people[u] for u in (HIGH, IMAGE, SINGLE)}}
    for uid in ('', HIGH, IMAGE, SINGLE):
        data = read(f.folder / f'people/{owners[uid]}.json')
        ctx.people[uid] = {p['key']: p for p in data['pages']}
        if uid:
            ctx.names[uid] = data['nickname']
            ctx.avatars[uid] = data['avatar']
    ctx.avatars['owner'] = profile['avatar']
    def put(raw):
        key = token_hex(16)
        files['exports/'+key] = raw
        return key

    def media(url):
        if url == '净化图':
            url = profile['avatar']
        assert url and url in ctx.avatars.values()
        return (f.folder / 'media' / url.split('/')[-1]).read_bytes()

    raw = media('净化图')
    single = put(raw)
    files['images.json'] = [dict(key=single, label='表情包', mime='image/png')]
    works = keepsakes.build(ctx, put, media)
    for key, owner in owners.items():
        files[f'souvenirs/{owner}.json'] = works[key]
    f.replace_many(files)
    return works, single, raw


def check_yearbook_title(f, card, works):
    catalog = f'souvenirs/{f.people[AUTHOR]}.json'
    layers = works[0]['options']
    paths = {name: card['export_url']+'?'+urlencode(dict(template=name, fields='')) for name in layers}

    def render(*ids):
        equip_titles(AUTHOR, *ids)
        return {name: get(f.http, path).content for name, path in paths.items()}

    blank = render()
    old = deepcopy(works)
    for option in old[0]['options'].values():
        option['titles'].pop('2026', None)  # 制作时三个模板共用一份字图表。
    for edition in (works, old):
        f.replace(catalog, edition)
        single = render(506)
        first, last = render(506, 55), render(55, 506)
        for name in layers:
            with Image.open(BytesIO(blank[name])) as a, Image.open(BytesIO(single[name])) as b:
                delta = ImageChops.difference(a.convert('RGB'), b.convert('RGB')).getbbox()
            y = layers[name]['title_y']
            assert delta and y <= delta[1] < delta[3] <= y+140, (name, edition is old, delta)
            assert first[name] != last[name]
        assert render() == blank

    # 用另一张合法字模区分“包内图优先”与“无条件使用备用图”。
    for option in old[0]['options'].values():
        option['titles']['2026'] = option['titles']['板油']
    f.replace(catalog, old)
    assert render(506) == render(55)
    # 已有条目若指向尺寸不符的图层，仍须核验失败。
    name = next(iter(layers))
    option = old[0]['options'][name]
    option['titles']['2026'] = option['portrait']
    f.replace(catalog, old)
    equip_titles(AUTHOR, 506)
    get(f.http, paths[name], 503)
    equip_titles(AUTHOR)
    f.replace(catalog, works)


def check(f):
    from core.title_defs import TITLE_DEFS
    from webapp.yearbook import keepsakes
    from webapp.yearbook.access import open_edition

    http = f.http
    works, single, raw = install(f)
    get(http, SHELF, 401, None)
    get(http, SHELF+'?user_id='+OTHER, 422)
    directory = get(http, SHELF).json()
    assert directory['revision'] == f.version and directory['notice'] == get(http, API+'/edition').json()['notice']
    items = directory['items']
    assert len(items) == 9 and len([i for i in items if i['kind'] == 'poster']) == 6
    assert {i['kind'] for i in items} == {'card', 'poster', 'report', 'certificate'}
    # 旧版按真实签包流程把单页插在名片与 PDF 之间，目录和其余下载都应不受影响。
    legacy = token_hex(16)
    f.replace('exports/'+legacy, raw)
    card_work, *rest = works['owner']
    f.replace(f'souvenirs/{f.people[AUTHOR]}.json', [dict(card_work, label='个人年度名片'),
              dict(key=legacy, kind='page', label='14 · 个人年度名片', chapter='B14', mime='image/png'), *rest])
    assert get(http, SHELF).json() == directory
    for uid in (AUTHOR, OTHER, READER):
        get(http, EXPORT+legacy, 404, uid)
    assert {i['kind'] for i in get(http, SHELF, 200, OTHER).json()['items']} == {'poster'}
    assert not any(i['kind'] == 'certificate' for i in get(http, SHELF, 200, READER).json()['items'])
    assert 'score_png_base64' not in str(directory) and 'options' not in str(directory)
    assert get(http, EXPORT+single, 200, OTHER).content == raw
    get(http, EXPORT+single+'?title=x', 422)
    get(http, EXPORT+single, 401, None)
    get(http, EXPORT+token_hex(16), 404)
    for item in items:
        if item['kind'] == 'card':
            continue
        url = item['export_url']
        response = get(http, url)
        assert response.headers['Content-Type'] == item['mime']
        assert response.headers['X-Content-SHA256'] == sha256(response.content).hexdigest()
        assert int(response.headers['Content-Length']) == len(response.content)
        assert response.headers['X-Yearbook-Revision'] == f.version
        assert 'attachment' in response.headers['Content-Disposition']
        assert response.content == (f.folder / 'exports' / url.split('/')[-1]).read_bytes()
        if item['kind'] != 'poster':
            get(http, url, 404, OTHER)
            get(http, url, 404, READER)
    card, = [i for i in items if i['kind'] == 'card']
    assert card['chapter'] == 'B14' and card['label'] == '个人年度总结图'
    url = card['export_url']
    get(http, url, 401, None)
    get(http, url, 422)
    get(http, url, 404, OTHER)
    get(http, url, 404, READER)
    layer_sets = works['owner'][0]['options']
    assert set(layer_sets) == set(card['templates'])
    assert card['titles'] == []
    titles = layer_sets[card['templates'][0]]['titles']
    assert set(titles) == {item['name'] for item in TITLE_DEFS.values()}
    assert len(set(titles.values())) == len(titles) == len(TITLE_DEFS)
    for owner in ('owner', '', HIGH, IMAGE, SINGLE):
        assert all(layer['titles'] == titles for layer in works[owner][0]['options'].values())
    listing = json.dumps(directory)
    assert all(key not in listing for key in titles.values())
    for title in ('板油', '幸运星', '光之战士', '2026'):
        get(http, EXPORT+titles[title], 404)
        get(http, EXPORT+titles[title], 404, READER)
    for layer in layer_sets.values():
        for key in [layer['portrait'], layer['blank'], layer['background'], *layer['fields'].values()]:
            assert key not in listing
            get(http, EXPORT+key, 404)
    fields = ','.join(i['key'] for i in card['fields'])
    args = dict(template=card['templates'][0], fields=fields)
    for option in [dict(template='../x'), dict(title='未获得'), dict(title=''), dict(fields='x'), dict(fields='days,days'),
                   dict(fields='days,'), dict(days=1), dict(user_id=OTHER)]:
        get(http, url+'?'+urlencode({**args, **option}), 422)
    for key, value in args.items():
        get(http, url+'?'+urlencode({key: value}), 422)
    get(http, url+'?'+urlencode(args)+'&fields=', 422)
    all_cards, previous = set(), {}
    for ids, expected in [((), []), ((55,), ['板油']), ((55, 1, 43), ['板油', '幸运星', '光之战士'])]:
        equip_titles(AUTHOR, *ids)
        current = next(i for i in get(http, SHELF).json()['items'] if i['kind'] == 'card')
        assert current == dict(card, titles=expected)
        assert get(http, API+'/me').json()['titles'] == expected
        assert get(http, API+'/me', 200, OTHER).json()['titles'] == []
        for name in card['templates']:
            views = []
            for selected in (fields, 'days', ''):
                path = url+'?'+urlencode(dict(template=name, fields=selected))
                raw = get(http, path).content
                if selected == fields:
                    saved = get(http, path)
                    assert saved.content == raw and saved.headers['X-Content-SHA256'] == sha256(raw).hexdigest()
                with Image.open(BytesIO(raw)) as img:
                    assert img.format == 'PNG' and img.size == (1440, 2124) and not img.info
                    views.append(img.convert('RGB'))
                all_cards.add(sha256(raw).hexdigest())
            if name in previous:
                delta = ImageChops.difference(previous[name], views[0]).getbbox()
                y = layer_sets[name]['title_y']
                assert delta and delta[1] >= y and delta[3] <= y+140
            previous[name] = views[0]
            delta = ImageChops.difference(views[0], views[-1]).getbbox()
            y = layer_sets[name]['fields_y']
            assert delta and delta[1] >= y and delta[3] <= y+202
            if name == '万家灯火':
                assert delta[3]+40 < 1107  # 整条灯串最低 y 坐标也在全部统计墨迹下方。
    assert len(all_cards) == 27
    # 仅交换后两个槽，防止成图只用首个称号或自行排序。
    equip_titles(AUTHOR, 55, 43, 1)
    assert get(http, API+'/me').json()['titles'] == ['板油', '光之战士', '幸运星']
    with Image.open(BytesIO(get(http, url+'?'+urlencode(args)).content)) as reordered:
        delta = ImageChops.difference(previous[args['template']], reordered.convert('RGB')).getbbox()
        y = layer_sets[args['template']]['title_y']
        assert delta and delta[1] >= y and delta[3] <= y+140
    path = url+'?'+urlencode(args)
    get(http, url+'?'+urlencode(dict(args, title='板油')), 422)
    get(http, url+'?'+urlencode(dict(args, title='2026')), 422)
    get(http, path, 404, READER)
    guest = next(i for i in get(http, SHELF, 200, READER).json()['items'] if i['kind'] == 'card')
    assert not guest['fields'] and guest['titles'] == []
    guest_args = dict(template=guest['templates'][2], fields='')
    guest_path = guest['export_url']+'?'+urlencode(guest_args)
    guest_png = get(http, guest_path, 200, READER).content
    get(http, guest['export_url']+'?'+urlencode(dict(guest_args, fields='messages')), 422, READER)
    equip_titles(AUTHOR)
    assert get(http, SHELF).json() == directory
    assert get(http, guest_path, 200, READER).content == guest_png
    check_yearbook_title(f, card, works['owner'])
    for uid in (HIGH, SINGLE, IMAGE, READER):
        own = get(http, SHELF, 200, uid).json()['items']
        assert [i['kind'] for i in own if i['chapter'].startswith('B')] == ['card', 'report']
        assert not any(i['kind'] == 'certificate' for i in own)
        report = next(i for i in own if i['kind'] == 'report')
        assert b'/Count 14' in get(http, report['export_url'], 200, uid).content
        get(http, report['export_url'], 404, AUTHOR)
        card = next(i for i in own if i['kind'] == 'card')
        assert card['titles'] == []
        query = dict(template=card['templates'][2], fields=fields if uid != READER else '')
        address = card['export_url']+'?'+urlencode(query)
        get(http, address, 200, uid)
        get(http, address, 404, AUTHOR)
    # 断流：已发首块后即使很快恢复同一版，也不延续同一个响应。
    with open_edition(AUTHOR) as book:
        stream = keepsakes._stream(book, b'x'*(1024*1024))
        assert len(next(stream)) < 1024*1024
    f.apply('suspend')
    assert not list(stream)
    get(http, path, 404)
    f.apply('restore')
    get(http, path)
    (f.folder / 'exports' / single).write_bytes(b'broken')
    get(http, EXPORT+single, 404)
    f.apply('b')
    get(http, SHELF+'?revision='+directory['revision'], 409)
    get(http, path, 404)
    for item in items:
        get(http, item['export_url'], 404)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        check(setup(temp))
    print('ON-08: keepsakes passed')
