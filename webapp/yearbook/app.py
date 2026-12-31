"""浏览器阅读入口，回环可验收旧回放包，正式站只读整本包。"""
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse

from core.yearbook_format import ASSET
from webapp.yearbook import challenge, chapters, keepsakes, wall
from webapp.yearbook.access import Reader, open_release
from webapp.yearbook.models import YearbookReplay, YearbookStats
from webapp.yearbook.release import read_file

router = APIRouter()
for feature in (chapters, keepsakes, challenge, wall):
    router.include_router(feature.router)


@router.get("/yearbook/2026", include_in_schema=False)
def reader_page(request: Request, reader: Reader):
    with open_release(reader, preview=request.app.state.yearbook_preview) as book:
        page = "online.html" if book.info.format == 3 else "reader.html"
        return HTMLResponse(read_file(Path(__file__).with_name(page)))


@router.get("/api/yearbook/2026/stats", operation_id="yearbookStats", response_model=YearbookStats)
def stats(request: Request, reader: Reader, page: int = Query(1, ge=1), page_size: int = Query(31, ge=1, le=100)):
    with open_release(reader, preview=request.app.state.yearbook_preview) as book:
        return book.stats(page, page_size)


@router.get("/api/yearbook/2026/replays/{clip}", operation_id="yearbookReplay", response_model=YearbookReplay)
def replay(request: Request, clip: str, reader: Reader):
    with open_release(reader, preview=request.app.state.yearbook_preview) as book:
        return book.replay(clip)


@router.get("/api/yearbook/2026/media/{asset}", include_in_schema=False)
def media(request: Request, asset: str, reader: Reader):
    if not ASSET.fullmatch(asset):
        raise HTTPException(404, "内容不可用")
    with open_release(reader, preview=request.app.state.yearbook_preview) as book:
        if book.info.format == 3 and asset not in book.info.media:
            result = wall.wall_media(book, reader, asset) or challenge.game_media(book, reader, asset)
            if result is None:
                raise HTTPException(404, "内容不可用")
            data, mime = result
        else:
            data, mime = book.media(asset)
        return Response(data, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})
