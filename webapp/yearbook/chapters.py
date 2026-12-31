"""按需读取共同章节和本人的分片，不向浏览器暴露身份映射。"""

from typing import Literal, cast

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import TypeAdapter

from core import config
from core.database_manager import DbManager
from core.title_defs import TITLE_DEFS
from core.yearbook_format import ASSET, LEGACY_PROLOGUE, REPORT, STORED
from webapp.yearbook.access import Reader, open_edition
from webapp.yearbook.edition_models import (
    Chapter, ChapterContent, Edition, Item, MuseumPage, Personal, PersonalContent, Revision,
)
from webapp.yearbook.release import Release

router = APIRouter(prefix="/api/yearbook/2026")
_ITEMS = TypeAdapter(list[Item])
_Sort = Literal["uses", "people", "days", "span"]


def _check_query(request: Request, *allowed: str):
    params = request.query_params
    if params.keys() - {"revision", *allowed} or len(params.multi_items()) != len(params):
        raise HTTPException(422, "参数无效")


def _edition(book: Release) -> Edition:
    data = book.json("book.json")
    # 旧包须同时有序章文件和唯一的 01；其余目录仍按现行契约全量校验。
    if LEGACY_PROLOGUE in book.info.files:
        if not isinstance(data, dict) or not isinstance(data.get("chapters"), list):
            raise ValueError("年度目录无效")
        data["chapters"].remove("01")
    result = Edition.model_validate(data)
    if result.revision != book.info.revision or result.cutoff_ms != book.info.cutoff_ms:
        raise ValueError("年度目录与清单不符")
    return result


def equipped_titles(reader: str) -> list[str]:
    db = DbManager()
    ids = db.titles.equipped_all(reader)[:3]
    return [TITLE_DEFS[tid]["name"] for tid in ids if tid in TITLE_DEFS]


def _personal(book: Release) -> PersonalContent:
    profile = PersonalContent.model_validate(book.personal())
    if book.person == "guest" and (profile.nickname or profile.avatar):
        raise ValueError("群体补充不得附带个人身份")
    return profile


@router.get("/edition", operation_id="yearbookEdition", response_model=Edition)
def edition(request: Request, response: Response, reader: Reader, revision: Revision | None = None):
    _check_query(request)
    with open_edition(reader, revision) as book:
        from webapp.yearbook.collection import publication

        result = _edition(book)
        notice, _ = publication(book)
        result.notice = "\n".join(filter(None, (result.notice, notice)))
    show_entry = config.YEARBOOK_DIRECT_ALLOWED if book.gate.direct else request.app.state.yearbook_preview
    if show_entry:
        response.headers["X-Yearbook-Entry"] = "1"
    return result


@router.get("/chapters/{chapter}", operation_id="yearbookChapter", response_model=Chapter)
def chapter_detail(chapter: str, request: Request, reader: Reader, revision: Revision | None = None):
    _check_query(request)
    with open_edition(reader, revision) as book:
        if chapter not in _edition(book).chapters:
            raise HTTPException(404, "内容不可用")
        if chapter in REPORT:
            page = _personal(book).pages[REPORT.index(chapter)]
        elif chapter in STORED:
            page = ChapterContent.model_validate(book.json(f"chapters/{chapter}.json"))
        else:
            raise HTTPException(404, "内容不可用")
        if page.key != chapter:
            raise ValueError("章节不符")
        if chapter in ("00", "02"):
            page.blocks.clear()
        if chapter == "C02":
            usage = book.json(f"usage/{book.person}.json")
            if usage != {}:
                supplement = ChapterContent.model_validate(usage)
                if supplement.key != chapter:
                    raise ValueError("本人使用记录不符")
                page.blocks.extend(supplement.blocks)
        return page.with_revision(book.info.revision)


@router.get("/entries/{entry}", operation_id="yearbookEntry", response_model=Chapter)
def entry_detail(entry: str, request: Request, reader: Reader, revision: Revision | None = None):
    _check_query(request)
    with open_edition(reader, revision) as book:
        if not ASSET.fullmatch(entry):
            raise HTTPException(404, "内容不可用")
        page = ChapterContent.model_validate(book.json(f"entries/{entry}.json"))
        if page.key not in ("T04", "T05"):
            raise ValueError("详情类型无效")
        return page.with_revision(book.info.revision)


@router.get("/museum", operation_id="yearbookMuseum", response_model=MuseumPage)
def museum(request: Request, reader: Reader, revision: Revision | None = None,
           page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=50),
           hall: str = "", sort: _Sort = "uses", q: str = ""):
    _check_query(request, "page", "page_size", "hall", "sort", "q")
    with open_edition(reader, revision) as book:
        items = _ITEMS.validate_python(book.json("museum.json"), strict=True)
        if any(len(item.values) < 4 or any(type(n) is not int or n < 0 for n in item.values[:4]) for item in items):
            raise ValueError("馆藏统计无效")
        matches = [item for item in items if (not hall or hall in item.tags) and q in item.label]
        index = {"uses": 0, "people": 1, "days": 2, "span": 3}[sort]
        matches.sort(key=lambda item: cast(int, item.values[index]), reverse=True)
        start = (page - 1) * page_size
        return MuseumPage(revision=book.info.revision, items=matches[start:start + page_size],
                          total=len(matches), page=page, page_size=page_size)


@router.get("/me", operation_id="yearbookMe", response_model=Personal)
def me(request: Request, reader: Reader, revision: Revision | None = None):
    _check_query(request)
    with open_edition(reader, revision) as book:
        profile = _personal(book)
        profile.titles = equipped_titles(reader)
        return profile.with_revision(book.info.revision)
