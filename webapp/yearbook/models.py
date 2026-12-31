"""仅供读者的公开契约，不包含成员键、审核编号或文件信息。"""

from pydantic import BaseModel


class YearbookLink(BaseModel):
    id: str
    label: str


class YearbookDay(BaseModel):
    day: str
    partial: bool
    has_gap: bool
    messages: int
    speakers: int
    clips: list[YearbookLink]


class YearbookStats(BaseModel):
    revision: str
    cutoff_ms: int
    items: list[YearbookDay]
    total: int
    page: int
    page_size: int


class YearbookPart(BaseModel):
    kind: str
    text: str | None
    target: str | None
    thumb: str | None
    media: str | None
    animated: bool


class YearbookMessage(BaseModel):
    id: str
    ms: int
    nickname: str
    avatar: str | None
    is_me: bool
    break_before: bool
    parts: list[YearbookPart]


class YearbookReplay(BaseModel):
    revision: str
    id: str
    highlights: list[str]
    messages: list[YearbookMessage]
