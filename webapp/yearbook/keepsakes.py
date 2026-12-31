"""同一版次下的纪念品目录、本人名片合成与受控下载。"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from core.yearbook_format import ASSET, EXPORT, TEMPLATES
from webapp.yearbook.access import Reader, open_edition
from webapp.yearbook.chapters import _check_query, _edition, _personal, equipped_titles
from webapp.yearbook.edition_models import Revision
from webapp.yearbook.release import Release

router = APIRouter(prefix='/api/yearbook/2026')
_Stat = Literal['messages', 'days', 'characters', 'stickers']


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class _Layers(_Model):
    background: Revision
    portrait: Revision
    titles: dict[str, Revision]
    fields: dict[_Stat, Revision]
    blank: Revision
    title_y: int = Field(ge=0, le=1984)
    fields_y: int = Field(ge=0, le=1922)


class _File(_Model):
    key: Revision
    label: str
    mime: Literal['image/png', 'image/gif']


class _Work(_Model):
    key: Revision
    label: str
    mime: Literal['image/png', 'application/pdf', 'text/html']
    kind: Literal['poster', 'page', 'report', 'certificate', 'card', 'collection']
    chapter: str
    options: dict[str, _Layers] = Field(default_factory=dict)
    labels: dict[_Stat, str] = Field(default_factory=dict)


class SouvenirField(_Model):
    key: _Stat
    label: str


class Souvenir(_Model):
    kind: Literal['poster', 'page', 'report', 'certificate', 'card', 'collection']
    chapter: str
    label: str
    mime: Literal['image/png', 'application/pdf', 'text/html']
    export_url: str = Field(pattern=f'^{EXPORT}{ASSET.pattern}$')
    templates: list[str] = Field(default_factory=list)
    titles: list[str] = Field(default_factory=list)
    fields: list[SouvenirField] = Field(default_factory=list)


class Souvenirs(_Model):
    revision: Revision
    notice: str
    items: list[Souvenir]


_WORKS = TypeAdapter(list[_Work])
_IMAGES = TypeAdapter(list[_File])


def _works(book: Release):
    # 清单内的 exports 也包含私有素材。只能从公共/本人目录正向解析，绝不按猜到的键取文件。
    for owner in ('public', book.person):
        for work in _WORKS.validate_python(book.json(f'souvenirs/{owner}.json')):
            # 兼容旧签包；逐页图既不列入目录，也不参与直链解析。
            if work.kind == 'page':
                continue
            if owner == 'public':
                valid = work.kind == 'poster' and work.chapter in ('A01', 'A07', 'A08', 'C01', 'C03')
            else:
                valid = (work.kind == 'certificate' and work.chapter == 'A11' or
                         work.kind in ('report', 'card') and work.chapter == 'B14')
            if not valid or work.mime != ('application/pdf' if work.kind == 'report' else 'image/png'):
                raise ValueError('作品类型与范围不符')
            if work.kind == 'card':
                personal = _personal(book)
                summary = [item for block in personal.pages[-1].blocks if block.key == 'summary' for item in block.items]
                if (set(work.options) != set(TEMPLATES) or work.labels != {i.key: i.label for i in summary}
                        or any(not v.titles or v.fields.keys() != work.labels.keys() for v in work.options.values())):
                    raise ValueError('名片与个人报告不符')
                if personal.titles:  # 旧版只有年鉴自拟称号，不能当作社区佩戴字模。
                    for option in work.options.values():
                        if set(option.titles) != set(personal.titles):
                            raise ValueError('名片与个人报告不符')
                        option.titles.clear()
                order = [item.key for item in summary]
                work.labels = dict(sorted(work.labels.items(), key=lambda pair: order.index(pair[0])))
            elif work.options or work.labels or f'exports/{work.key}' not in book.info.files:
                raise ValueError('静态文件索引不符')
            yield work


@router.get('/souvenirs', operation_id='yearbookSouvenirs', response_model=Souvenirs)
def souvenirs(request: Request, reader: Reader, revision: Revision | None = None):
    from webapp.yearbook.collection import available

    _check_query(request)
    with open_edition(reader, revision) as book:
        edition = _edition(book)
        works = list(_works(book))
        notice, books = available(book)
        works.extend(_Work(kind='collection', chapter='T07', **entry) for entry in books)
        items = []
        for work in works:
            item = Souvenir(kind=work.kind, chapter=work.chapter, label=work.label, mime=work.mime,
                            export_url=EXPORT+work.key)
            if work.kind == 'card':
                item.label = '个人年度总结图'
                item.templates = list(TEMPLATES)
                item.titles = equipped_titles(reader)
                item.fields = [SouvenirField(key=k, label=v) for k, v in work.labels.items()]
            items.append(item)
        return Souvenirs(revision=edition.revision, notice='\n'.join(filter(None, (edition.notice, notice))), items=items)


def _card(book, work, template, titles, fields):
    layers = work.options.get(template)
    enabled = fields.split(',') if fields else []
    if (not layers or fields is None or len(enabled) != len(set(enabled))
            or not set(enabled) <= layers.fields.keys()):
        raise HTTPException(422, '名片选项无效')

    def layer(key, size):
        with Image.open(BytesIO(book._file('exports/'+key)), formats=['PNG']) as image:
            if image.size != size or getattr(image, 'is_animated', False):
                raise ValueError('名片图层尺寸不符')
            return image.convert('RGBA')

    card = layer(layers.background, (1440, 2124))
    card.alpha_composite(layer(layers.portrait, card.size))
    masks = []
    for title in titles:
        if title in layers.titles:
            mask = layer(layers.titles[title], (640, 140)).getchannel('A')
        elif title == '2026' and layers.titles:
            # R1 制包早于彩蛋；空表是旧版自拟称号，不能补社区字图。
            with Image.open(Path(__file__).with_name('title-2026.png'), formats=['PNG']) as glyph:
                mask = glyph.getchannel('A')
        else:
            continue
        masks.append(mask.crop(mask.getbbox()))
    if masks:
        night = template == TEMPLATES[2]
        width = sum(m.width for m in masks) + 50 * (len(masks) - 1)
        strip = Image.new('L', (width, max(m.height for m in masks)))
        x = 0
        for mask in masks:
            strip.paste(mask, (x, (strip.height - mask.height) // 2))
            x += mask.width + 50
        strip.thumbnail((907, 78) if night else (1200, 90), Image.Resampling.LANCZOS)
        color = ('#f6dfaa', '#254b40', '#ffda9f')[TEMPLATES.index(template)]
        ink = Image.new('RGBA', strip.size, color)
        ink.putalpha(strip)
        card.alpha_composite(ink, (417 if night else (1440 - strip.width) // 2,
                                   layers.title_y + (140 - strip.height) // 2))
    if enabled:
        # 排序和布局只取制作版，不依赖请求顺序。
        slots = [layers.fields[key] for key in work.labels if key in enabled]
        for i, key in enumerate(slots):
            x = 120 + (2*i+1)*600//len(slots) - 150
            card.alpha_composite(layer(key, (300, 202)), (x, layers.fields_y))
    else:
        card.alpha_composite(layer(layers.blank, (1200, 202)), (120, layers.fields_y))
    result = BytesIO()
    card.save(result, 'PNG', compress_level=3)
    return result.getvalue()


def _stream(book, raw):
    try:
        for start in range(0, len(raw), 128 * 1024):
            book.verify()
            yield raw[start:start+128*1024]
    except (HTTPException, OSError, ValueError):
        # 响应头已发；由接收端按长度和摘要丢弃不完整文件。
        return


def _attachment(book, raw, mime):
    if mime == 'application/pdf':
        if not raw.startswith(b'%PDF-') or not raw.rstrip().endswith(b'%%EOF'):
            raise ValueError('收藏版损坏')
        ext = 'pdf'
    else:
        ext = {'image/png': 'png', 'image/gif': 'gif'}[mime]
        with Image.open(BytesIO(raw), formats=[ext.upper()]) as image:
            image.verify()
    return StreamingResponse(_stream(book, raw), media_type=mime, headers={
        'Content-Length': str(len(raw)), 'Content-Disposition': f'attachment; filename="yearbook-2026.{ext}"',
        'X-Content-Type-Options': 'nosniff', 'X-Yearbook-Revision': book.info.revision,
        'X-Content-SHA256': sha256(raw).hexdigest(),
    })


@router.get('/exports/{asset}', include_in_schema=False)
def export(asset: str, request: Request, reader: Reader, revision: Revision | None = None,
           template: str | None = None, fields: str | None = None):
    if not ASSET.fullmatch(asset):
        raise HTTPException(404, '内容不可用')
    _check_query(request, 'template', 'fields')
    with open_edition(reader, revision) as book:
        work = next((w for w in _works(book) if w.key == asset), None)
        if work and work.kind == 'card':
            return _attachment(book, _card(book, work, template, equipped_titles(reader), fields), work.mime)
        if work is None:
            images = _IMAGES.validate_python(book.json('images.json'))
            work = next((w for w in images if w.key == asset), None)
        if template is not None or fields is not None:
            if not work:
                raise HTTPException(404, '内容不可用')
            raise HTTPException(422, '参数无效')
        if work:
            return _attachment(book, book._file('exports/'+asset), work.mime)
        from webapp.yearbook.collection import download
        result = download(book, asset)
        if result is None:
            raise HTTPException(404, '内容不可用')
        return result
