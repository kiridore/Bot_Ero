"""单人年度挑战。未答只给当步随机键；完成回执不落盘。"""
import base64
import json
import secrets
from collections import Counter
from contextlib import closing
from io import BytesIO
from itertools import zip_longest
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from core.database_manager import DbManager
from core.yearbook_format import ChallengeKind, MEDIA, SCORE_HEIGHT, SCORE_NAMES, SCORE_SHEET, SCORE_TITLES
from webapp.yearbook.access import Reader, edition_transaction, open_edition

router = APIRouter(prefix='/api/yearbook/2026')
_Key = Annotated[str, Field(pattern='^[a-f0-9]{32}$')]
_Asset = Annotated[str, Field(pattern='^([a-f0-9]{32})?$')]
_Kind = ChallengeKind
_Mode = Literal['fixed', 'random']
_Difficulty = Literal['normal', 'hard']
_Size = Literal[5, 10, 20]
_RANDOM = secrets.SystemRandom()


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class ChallengeStart(_Strict):
    revision: _Key
    kind: _Kind
    mode: _Mode
    size: _Size
    difficulty: _Difficulty


class ChallengeDiscard(_Strict):
    revision: _Key
    game: _Key


class ChallengeAnswer(ChallengeDiscard):
    step: int = Field(ge=0, le=19)
    choice: _Key


class ChallengeChoice(_Strict):
    key: _Key
    text: str
    image: str


class ChallengeTurn(ChallengeStart):
    game: _Key
    step: int
    category: _Kind
    prompt: str
    image: str
    choices: list[ChallengeChoice]


class ChallengeReview(_Strict):
    category: _Kind
    prompt: str
    correct: bool
    chosen: str
    answer: str
    reveal: str
    trend: list[int]
    clip: _Asset
    image_png_base64: str
    chosen_png_base64: str
    answer_png_base64: str


class ChallengeCount(_Strict):
    kind: _Kind
    count: int


class ChallengeCurrent(_Strict):
    revision: _Key
    available: list[ChallengeCount]
    current: ChallengeTurn | None
    reviews: list[ChallengeReview]


class ChallengeResult(_Strict):
    revision: _Key
    current: ChallengeTurn | None
    review: ChallengeReview
    review_clips: list[_Asset]
    title: str
    score_png_base64: str


class ChallengeDiscarded(_Strict):
    revision: _Key


class _Option(_Strict):
    text: str
    image: _Asset


class _Question(_Strict):
    kind: _Kind
    variant: str
    prompt: str = Field(min_length=1)
    image: _Asset
    choices: list[_Option] = Field(min_length=4, max_length=12)
    correct: int = Field(ge=0)
    reveal: str = Field(min_length=1)
    full: _Asset
    trend: list[Annotated[int, Field(ge=0)]]
    clip: _Asset
    also_in: list[_Key] = Field(default_factory=list)


_BANK = TypeAdapter(list[_Question])
_VARIANTS = {
    'D01': {'speaker'}, 'D02': {'text', 'image'}, 'D03': {'month'},
    'D04': {'crop', 'first', 'most', 'champion', 'range'}, 'D05': {'personal', 'total'},
}


def _bank(book, personal):
    name = book.person if personal else 'public'
    bank = _BANK.validate_python(book.json(f'questions/{name}.json'))
    if name == 'guest' and bank:
        raise ValueError('无个人依据')
    seen = set()
    for q in bank:
        n = len(q.choices)
        labels = [c.text.strip().casefold() for c in q.choices if c.text.strip()]
        images = [c.image for c in q.choices if c.image]
        identity = q.prompt, q.image
        has_text = q.variant not in ('image', 'champion', 'crop')
        has_images = q.variant in ('speaker', 'image', 'first', 'most', 'champion', 'crop')
        if (q.variant not in _VARIANTS.get(q.kind, ()) or (q.kind == 'D05') != personal
                or identity in seen or q.correct >= n or (q.clip and q.clip not in book.info.clips)
                or any(key not in book.info.clips for key in q.also_in)
                or len(set(labels)) != len(labels) or len(labels) != (n if has_text else 0)
                or len(set(images)) != len(images) or len(images) != (n if has_images else 0) or q.image in images
                or (q.kind not in ('D03', 'D05') and n != 4)
                or (q.kind == 'D03' and (labels != [f'{i} 月' for i in range(1, 13)]
                                        or len(q.trend) != 12 or q.trend.count(max(q.trend)) != 1
                                        or q.trend[q.correct] != max(q.trend)))
                or bool(q.image) != (q.variant in ('crop', 'first', 'most', 'range'))
                or bool(q.full) != (q.variant == 'crop') or (q.full and q.full in [q.image, *images])
                or any('questions/media/' + a not in book.info.files for a in [q.full, q.image, *images] if a)):
            raise ValueError('无效题库')
        seen.add(identity)
    return bank


def _select(bank, start):
    kinds = ['D01', 'D02', 'D03', 'D04'] if start.kind == 'D00' else [start.kind]
    groups = [[i for i, q in enumerate(bank) if q.kind == kind] for kind in kinds]
    if start.mode == 'random':
        for group in groups:
            _RANDOM.shuffle(group)
    keys = [i for group in zip_longest(*groups) for i in group if i is not None]
    if not all(groups) or len(keys) < start.size:
        raise HTTPException(422, '当前题量不足')
    # 先轮取确定题量。若本局其他题会用到局部题的全图，局部题必须先于那次曝光。
    keys = keys[:start.size]
    crops = {bank[i].full: i for i in keys if bank[i].full}
    ordered = []
    for i in keys:
        q = bank[i]
        for asset in [q.image, *(c.image for c in q.choices)]:
            if asset in crops and crops[asset] not in ordered:
                ordered.append(crops[asset])
        if i not in ordered:
            ordered.append(i)
    return ordered


def _token():
    return secrets.token_hex(16)


def _next(q, difficulty):
    choices = list(range(len(q.choices)))
    if q.kind == 'D03' and difficulty == 'normal':
        # 每季同序月份为一组，避免反复开局求选项交集就能确定答案。
        choices = [m for m in choices if m % 3 == q.correct % 3]
    _RANDOM.shuffle(choices)
    media = {a: _token() for a in [q.image, *(q.choices[i].image for i in choices)] if a}
    return dict(options={_token(): i for i in choices}, media=media)


def _turn(state, q):
    def url(asset):
        return MEDIA + state['media'][asset] if asset else ''
    choices = [ChallengeChoice(key=k, text=q.choices[i].text, image=url(q.choices[i].image))
               for k, i in state['options'].items()]
    return ChallengeTurn(**state['start'], game=state['game'], step=len(state['answers']),
                         category=q.kind, prompt=q.prompt, image=url(q.image), choices=choices)


def _load(conn, book, reader):
    row = conn.execute('SELECT game, mode, question_keys, answers, step FROM yearbook_progress '
                       'WHERE year=? AND user_id=? AND revision=?', (2026, reader, book.info.revision)).fetchone()
    if not row:
        return None
    game, mode, keys, answers, step = row
    state = json.loads(mode)
    if state['serial'] != book.gate.serial:
        return None
    state.update(game=game, keys=json.loads(keys), answers=json.loads(answers))
    if step != len(state['answers']) or not 0 <= step < len(state['keys']) == state['start']['size']:
        raise ValueError('进度不一致')
    return state


def _save(conn, reader, state):
    mode = {k: state[k] for k in ('start', 'serial', 'options', 'media')}
    conn.execute('INSERT OR REPLACE INTO yearbook_progress '
                 '(year,user_id,revision,game,mode,question_keys,answers,step) VALUES (?,?,?,?,?,?,?,?)',
                 (2026, reader, state['start']['revision'], state['game'], json.dumps(mode),
                  json.dumps(state['keys']), json.dumps(state['answers']), len(state['answers'])))


def _delete(conn, reader, game):
    conn.execute('DELETE FROM yearbook_progress WHERE year=? AND user_id=? AND game=?', (2026, reader, game))


def _conflict():
    return HTTPException(409, '进度已变更，请重新读取')


def _png(book, asset):
    data = book._file('questions/media/' + asset)
    with Image.open(BytesIO(data)) as image:
        if (len(data) > 32000 or image.format != 'PNG' or max(image.size) > 160 or getattr(image, 'is_animated', False) or image.info):
            raise ValueError('题图未净化')
        image.verify()
    return data


def game_media(book, reader, asset):
    db = DbManager()
    with closing(db.conn) as conn:
        state = _load(conn, book, reader)
    if state:
        for key, alias in state['media'].items():
            if alias == asset:
                bank = _bank(book, state['start']['kind'] == 'D05')
                q = bank[state['keys'][len(state['answers'])]]
                if key in [q.image, *(c.image for c in q.choices)]:
                    return _png(book, key), 'image/png'
    return None


def _review(book, questions: list[_Question], answers: list[int], index: int):
    def png(key):
        return base64.b64encode(_png(book, key)).decode('ascii') if key else ''
    q, choice = questions[index], answers[index]
    picked, right = q.choices[choice], q.choices[q.correct]
    # 同一片段可能直接揭晓另一题；续局时也按本局当前未答范围重新判断。
    clip = '' if any(other.clip == q.clip or q.clip in other.also_in for other in questions[len(answers):]) else q.clip
    return ChallengeReview(category=q.kind, prompt=q.prompt, correct=choice == q.correct,
        chosen=picked.text, answer=right.text, reveal=q.reveal, trend=q.trend, clip=clip,
        image_png_base64=png(q.full or q.image), chosen_png_base64=png(picked.image) if picked != right else '',
        answer_png_base64=png(right.image))


def _sheet(book):
    with Image.open(BytesIO(book._file(SCORE_SHEET)), formats=('PNG',)) as sheet:
        if sheet.size != (1080, SCORE_HEIGHT) or sheet.mode != 'RGB':
            raise ValueError('成绩单底图不符合本版规格')
        return sheet.copy()


def _score(questions, answers, sheet):
    totals = Counter(q.kind for q in questions)
    hits = Counter(q.kind for q, a in zip(questions, answers, strict=True) if a == q.correct)
    score, n = sum(hits.values()), len(answers)
    grade = 0 if score == n else 1 if score * 2 >= n else 2
    title = SCORE_TITLES[grade]
    paper = sheet.crop((0, 0, 1080, 1350))

    def strip(index, y, width):
        top = 1350 + 100*index
        paper.paste(sheet.crop((100, top, min(width, 980), top+100)), (100, y-50))

    def number(text, x, y, width):
        for i, char in enumerate(text):
            left = 98 * (10 if char == '/' else int(char))
            cell = sheet.crop((left, SCORE_HEIGHT-200, left+98, SCORE_HEIGHT))
            height = round(200 * width / 98)
            paper.paste(cell.resize((width, height), Image.Resampling.LANCZOS), (x+i*width, y-height//2))

    result = f'{score}/{n}'
    number(result, 540-len(result)*49, 338, 98)
    strip(grade, 1190, 1080)
    for i, kind in enumerate(totals):
        y = 790 + (2*i - len(totals) + 1) * 46
        strip(len(SCORE_TITLES) + tuple(SCORE_NAMES).index(kind), y, 540)
        detail = f'{hits[kind]}/{totals[kind]}'
        number(detail, 900-len(detail)*30, y, 30)
    out = BytesIO()
    paper.save(out, 'PNG')
    return title, base64.b64encode(out.getvalue()).decode('ascii')


@router.post('/challenges', operation_id='yearbookChallenge', response_model=ChallengeTurn)
def challenge(reader: Reader, data: ChallengeStart):
    if data.kind not in ('D00', 'D03') and data.difficulty != 'normal':
        raise HTTPException(422, '仅月份题有困难模式')
    with edition_transaction(reader, data.revision) as (book, conn):
        if _load(conn, book, reader):
            raise _conflict()
        bank = _bank(book, data.kind == 'D05')
        keys = _select(bank, data)
        question = bank[keys[0]]
        state = dict(start=data.model_dump(), serial=book.gate.serial, game=_token(), keys=keys,
                     answers=[], **_next(question, data.difficulty))
        _save(conn, reader, state)
        return _turn(state, question)


@router.get('/challenges/current', operation_id='yearbookCurrent', response_model=ChallengeCurrent)
def current(reader: Reader, request: Request, revision: _Key | None = None):
    if request.query_params.keys() - {'revision'} or len(request.query_params.multi_items()) > 1:
        raise HTTPException(422, '参数无效')
    with open_edition(reader, revision) as book:
        public, personal = _bank(book, False), _bank(book, True)
        counts = Counter(q.kind for q in public)
        counts['D00'] = len(public) if len(counts) == 4 else 0
        counts['D05'] = len(personal)
        available = [ChallengeCount(kind=k, count=counts[k]) for k in ('D00', *SCORE_NAMES)]
        db = DbManager()
        with closing(db.conn) as conn:
            state = _load(conn, book, reader)
        turn, reviews = None, []
        if state:
            bank = personal if state['start']['kind'] == 'D05' else public
            questions = [bank[i] for i in state['keys']]
            reviews = [_review(book, questions, state['answers'], i) for i in range(len(state['answers']))]
            turn = _turn(state, questions[len(reviews)])
        return ChallengeCurrent(revision=book.info.revision, available=available, current=turn, reviews=reviews)


@router.delete('/challenges/current', operation_id='yearbookDiscard', response_model=ChallengeDiscarded)
def discard(reader: Reader, data: ChallengeDiscard):
    with edition_transaction(reader, data.revision) as (book, conn):
        state = _load(conn, book, reader)
        if not state or state['game'] != data.game:
            raise _conflict()
        _delete(conn, reader, data.game)
        return ChallengeDiscarded(revision=data.revision)


@router.post('/challenges/answer', operation_id='yearbookAnswer', response_model=ChallengeResult)
def answer(reader: Reader, data: ChallengeAnswer):
    with edition_transaction(reader, data.revision) as (book, conn):
        state = _load(conn, book, reader)
        if not state or state['game'] != data.game or data.step != len(state['answers']):
            raise _conflict()
        if data.choice not in state['options']:
            raise HTTPException(422, '选项无效')
        start = state['start']
        bank = _bank(book, start['kind'] == 'D05')
        questions = [bank[i] for i in state['keys']]
        state['answers'].append(state['options'][data.choice])
        review = _review(book, questions, state['answers'], data.step)
        step = data.step + 1
        if step == len(questions):
            title, png = _score(questions, state['answers'], _sheet(book))
            _delete(conn, reader, data.game)
            return ChallengeResult(revision=data.revision, current=None, review=review,
                                   review_clips=[q.clip for q in questions], title=title, score_png_base64=png)
        state.update(_next(questions[step], start['difficulty']))
        _save(conn, reader, state)
        return ChallengeResult(revision=data.revision, current=_turn(state, questions[step]), review=review,
                               review_clips=[], title='', score_png_base64='')
