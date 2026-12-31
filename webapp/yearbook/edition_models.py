"""年度正文契约。制作端只写内容，读者端按已核验的发布版补版次。"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.yearbook_format import ASSET, EXPORT, MEDIA, PAGES, REPORT, TEMPLATES

Revision = Annotated[str, Field(pattern=f"^{ASSET.pattern}$")]
_Link = Annotated[str, Field(pattern=f"^({ASSET.pattern})?$")]
_Picture = Annotated[str, Field(pattern=f"^({MEDIA}{ASSET.pattern})?$")]


class _Model(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Edition(_Model):
    revision: Revision
    name: str
    cutoff_ms: int = Field(ge=0)
    chapters: list[str]
    notice: str

    @field_validator("chapters")
    @classmethod
    def complete_edition(cls, keys: list[str]) -> list[str]:
        if len(keys) != len(PAGES) or set(keys) != set(PAGES):
            raise ValueError("年度目录无效")
        return keys


class Item(_Model):
    label: str
    key: str = ""
    value: str = ""
    note: str = ""
    values: list[int | float | None] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    image: _Picture = ""
    thumb: _Picture = ""
    clip: _Link = ""
    entry: _Link = ""
    export_url: str = Field(default="", pattern=f"^({EXPORT}{ASSET.pattern})?$")


class Block(_Model):
    key: str
    title: str = ""
    note: str = ""
    items: list[Item] = Field(default_factory=list)


class ChapterContent(_Model):
    key: str
    title: str
    lead: str = ""
    note: str = ""
    blocks: list[Block] = Field(default_factory=list)

    def with_revision(self, revision: str) -> "Chapter":
        return Chapter(revision=revision, **dict(self))


class Chapter(ChapterContent):
    revision: Revision


class MuseumPage(_Model):
    revision: Revision
    items: list[Item]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)


class _Profile(_Model):
    nickname: str
    avatar: _Picture
    titles: list[str]
    templates: list[str]

    @field_validator("templates")
    @classmethod
    def card_templates(cls, templates: list[str]) -> list[str]:
        if tuple(templates) != TEMPLATES:
            raise ValueError("名片模板无效")
        return templates


class PersonalContent(_Profile):
    pages: list[ChapterContent]

    @field_validator("pages")
    @classmethod
    def ordered_report(cls, pages: list[ChapterContent]) -> list[ChapterContent]:
        if tuple(page.key for page in pages) != REPORT:
            raise ValueError("个人主题无效")
        return pages

    def with_revision(self, revision: str) -> "Personal":
        return Personal(revision=revision, pages=[page.with_revision(revision) for page in self.pages],
                        **self.model_dump(exclude={"pages"}))


class Personal(_Profile):
    revision: Revision
    pages: list[Chapter]
