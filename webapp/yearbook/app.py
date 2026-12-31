"""年度验收入口。普通启动仍导出两条 JSON 契约，不打开私有目录。"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse

from core.web.auth_deps import get_current_user_id
from webapp.yearbook.access import open_release
from webapp.yearbook.models import YearbookReplay, YearbookStats
from webapp.yearbook.release import read_file

router = APIRouter()


def _reader(request: Request, user_id: Annotated[str, Depends(get_current_user_id)]):
    if not getattr(request.app.state, "yearbook_preview", False):
        raise HTTPException(404, "页面不存在")
    return user_id


Reader = Annotated[str, Depends(_reader)]


@router.get("/yearbook/2026", include_in_schema=False)
def reader_page(reader: Reader):
    with open_release(reader):
        return HTMLResponse(read_file(Path(__file__).with_name("reader.html")))


@router.get("/api/yearbook/2026/stats", operation_id="yearbookStats", response_model=YearbookStats)
def stats(reader: Reader, page: int = Query(1, ge=1), page_size: int = Query(31, ge=1, le=100)):
    with open_release(reader) as release:
        return release.stats(page, page_size)


@router.get("/api/yearbook/2026/replays/{clip}", operation_id="yearbookReplay", response_model=YearbookReplay)
def replay(clip: str, reader: Reader):
    with open_release(reader) as release:
        return release.replay(clip)


@router.get("/api/yearbook/2026/media/{asset}", include_in_schema=False)
def media(asset: str, reader: Reader):
    with open_release(reader) as release:
        data, mime = release.media(asset)
        return Response(data, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})
