"""只用合成演练工作区；不连站点、不读取机器人配置或真实资料。"""
from contextlib import closing

import pytest

from scripts.yearbook import desktop_edition as editor, workspace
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
