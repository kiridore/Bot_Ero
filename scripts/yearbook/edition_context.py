"""年度核算的本机中间态。证据与原始身份不属于浏览器输出。"""
import re
from dataclasses import dataclass, field

from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.release import display
from scripts.yearbook.review import CATEGORIES, PURPOSES, quote_ids


def candidate_token(category, key):
    return "annual-" + fingerprint([category, key])[:32]


def has_source(category, evidence):
    return (category == "bot" and isinstance(evidence, dict)
            and evidence.get("source") in ("history", "editor")
            and isinstance(evidence.get("digest"), str)
            and re.fullmatch("[0-9a-f]{64}", evidence["digest"]) is not None)


@dataclass
class BookContext:
    rows: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    identities: dict = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    avatars: dict[str, str] = field(default_factory=dict)
    clips: dict[str, str] = field(default_factory=dict)
    other_clips: dict[str, list[str]] = field(default_factory=dict)
    media: dict[str, str] = field(default_factory=dict)
    downloads: dict[str, str] = field(default_factory=dict)
    thumbs: dict[str, str] = field(default_factory=dict)
    animated: set[str] = field(default_factory=set)
    game_images: dict[str, bytes] = field(default_factory=dict)
    game_avatars: dict[str, bytes] = field(default_factory=dict)
    game_clips: dict[str, str] = field(default_factory=dict)
    offline_images: dict[str, bytes] = field(default_factory=dict)
    offline_clips: list[dict] = field(default_factory=list)
    image_groups: dict[str, str] = field(default_factory=dict)
    word_groups: dict[str, str] = field(default_factory=dict)
    approved: dict[str, set[str]] = field(default_factory=dict)
    signatures: dict[str, str] = field(default_factory=dict)
    decided: set[str] = field(default_factory=set)
    denied: set[str] = field(default_factory=set)
    selected_lines: dict[str, tuple[str, str]] = field(default_factory=dict)
    hidden_quotes: set[str] = field(default_factory=set)
    originals: dict[tuple, str] = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    candidates: dict[str, dict] = field(default_factory=dict)
    chapters: dict[str, dict] = field(default_factory=dict)
    people: dict[str, dict] = field(default_factory=dict)
    entries: dict[str, dict] = field(default_factory=dict)
    museum: list[dict] = field(default_factory=list)

    def __post_init__(self):
        for uid, who in self.identities.items():
            if uid not in self.names:
                self.names[uid] = display(who["nickname"], self.identities)
        for purpose in PURPOSES:
            self.approved.setdefault(purpose, set())

    def allowed(self, item_id: str, purpose: str = "excerpt") -> bool:
        return item_id in self.approved[purpose]

    def offer_bookend(self, row, first, last, *, selected_only=False):
        mid, text = row["id"], row["parts"][0]["text"]
        return self.offer("fun", "personal:bookend:" + mid, "个人年初与年末 · 代表发言", text, [mid],
                          original=text, selected_only=selected_only,
                          evidence=dict(quote_ids=[mid], sender=row["sender"], ms=row["ms"], first=first, last=last))

    def offer(self, category, key, title, text, anchors=(), deps=(), *, purpose="excerpt", evidence=None,
              original: str | None = None, selected_only=False) -> bool:
        """按稳定编号保留排除决定；展示还要求此次核算与工作台审阅时的证据一致。"""
        if category not in CATEGORIES[3:] or purpose not in PURPOSES:
            raise ValueError("无效的年度素材分类或用途")
        anchors = list(dict.fromkeys(anchors))
        deps = sorted(set(deps))
        if not (anchors or deps or has_source(category, evidence)) or not title or not text:
            raise ValueError("年度素材缺少核对依据")
        token = candidate_token(category, key)
        item_id = category + ":" + token
        row = dict(category=category, id=token, title=title, text=text,
                   anchors=anchors, deps=deps, basis=evidence)
        if selected_only and not (self.allowed(item_id, purpose) and self.signatures.get(item_id) == fingerprint(row)):
            return False
        if isinstance(evidence, dict) and (quotes := quote_ids(row)):
            row["basis"] = dict(evidence, quote_ids=quotes)
            if not self.hidden_quotes.isdisjoint(quotes):
                return False
            if original and purpose == "excerpt" and not deps:
                # 相同原文和全部来源才可跨栏目复用，不以同字同名替代。
                line = (evidence["sender"], original.strip())
                if (item_id not in self.decided and all(self.selected_lines.get(mid) == line for mid in quotes)
                        and (item_id not in self.signatures or self.signatures[item_id] == fingerprint(row))):
                    return True
                first = self.originals.setdefault((line, tuple(quotes)), item_id)
                if first != item_id and item_id not in self.decided:
                    return self.allowed(first) and self.signatures.get(first) == fingerprint(self.candidates[first])
        if self.candidates.setdefault(item_id, row) != row:
            raise ValueError("同一候选编号存在不同依据：" + item_id)
        return self.allowed(item_id, purpose) and self.signatures.get(item_id) == fingerprint(row)
