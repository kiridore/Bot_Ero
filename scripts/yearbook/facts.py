"""从同一批已清洗的 P0 索引流式复算私有统计和图片审核队列。"""
import hashlib
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from scripts.yearbook.media import verify_media


_HOUR = 3_600_000
_DAY = 24 * _HOUR
_NIGHT_START = (22 - 8) * _HOUR
_NIGHT_END = (24 + 11 - 8) * _HOUR
_EPOCH = date(1970, 1, 1)
# 2026 年指令写法快照，不加载插件或运行配置。疑似新写法保留消息量但不作语料。
_COMMANDS = frozenset("""
/菜单 /打卡 /档案 /本周打卡图 /all /补卡 /单日补卡 /撤回打卡 /周常 /抽奖 /抽卡 /一键抽奖
/抽卡消费 /仙人彩 /随机参考 /占卜 /跑团 /排名 /rank /商店 /订阅 /退订 /称号 /称号一览 /兑换码
/创建游戏 /开始 /加入 /离开 /退出 /状态 /放弃 /房间列表 /游戏记录 /活动 /提交 /本周板油 /闹钟
/群头衔 /全体成员 /撤回 /加精 /群精华 /精华 /删除精华 /超级补卡 /超级单日补卡 /发金币 /刷新商店
/数据备份 /系统状态 /更新 /插件 /功能包 /图库密钥 .r .rc .ra .hp .mp .san .sc .ti .rh .dm .ob
""".split())


def _text_kind(text: str) -> str:
    body = unicodedata.normalize("NFKC", text).strip().casefold()
    if not body:
        return ""
    if body.startswith(("/", ".", "。", "!", "#")):
        if body.split(maxsplit=1)[0] in _COMMANDS or re.match(r"^\.rh?\d*d\d+", body):
            return "commands"
        return "pending_commands"
    if re.fullmatch(r"下注\s*\d{4}|小埃同学", body):
        return "commands"
    return "language_messages"


def ordered_media(images, market, selected=()) -> list[str]:
    """计数表按首次出现顺序；跨类型同次数时可传全源顺序的 key→是否选中表。"""
    keys = dict.fromkeys(images) | dict.fromkeys(market)
    if isinstance(selected, dict):
        first = {key: i for i, key in enumerate(selected)}
        chosen = {key for key, flag in selected.items() if flag}
    else:
        first = {key: i for i, key in enumerate(keys)}
        chosen = set(selected)

    def rank(key):
        uses = images.get(key, 0) + market.get(key, 0)
        priority = uses >= 5 or market.get(key, 0) or key in chosen
        return not priority, -uses, first.get(key, len(first)), key

    return sorted(keys, key=rank)


def _lines(path, batch):
    with path.open("rb") as stream:
        for line in stream:
            batch.update(line)
            yield json.loads(line)


def _day(ms: int) -> int:
    return (ms + 8 * _HOUR) // _DAY


class _Coverage:
    def __init__(self, start, cutoff):
        if cutoff < start:
            raise ValueError("统计时间范围不合法")
        self.days = {}
        self.months = {}
        self.nights = {}
        for n in range(_day(start), _day(cutoff) + 1):
            day = _EPOCH + timedelta(days=n)
            midnight = n * _DAY - 8 * _HOUR
            partial = midnight < start or midnight + _DAY - 1 > cutoff
            self.days[n] = dict(day=day.isoformat(), partial=partial, has_gap=False)
            month = day.isoformat()[:7]
            if month not in self.months:
                self.months[month] = dict(partial=day.day != 1, has_gap=False)
            self.months[month]["partial"] |= partial
            if start <= n * _DAY + _NIGHT_START and n * _DAY + _NIGHT_END <= cutoff:
                self.nights[n] = [n * _DAY + _NIGHT_START, 0]
        end = _EPOCH + timedelta(days=_day(cutoff))
        if (end + timedelta(days=1)).day != 1:
            self.months[end.isoformat()[:7]]["partial"] = True

    def gap(self, left, right):
        for n in range(_day(left), _day(right) + 1):
            item = self.days[n]
            item["has_gap"] = True
            self.months[item["day"][:7]]["has_gap"] = True
        for n in range(_day(left) - 1, _day(right) + 1):
            if left <= n * _DAY + _NIGHT_END and right >= n * _DAY + _NIGHT_START:
                self.nights.pop(n, None)

    def observe_member(self, ms):
        n = (ms - _NIGHT_START) // _DAY
        if n in self.nights and ms <= n * _DAY + _NIGHT_END:
            prev, best = self.nights[n]
            self.nights[n] = [ms, max(best, ms - prev)]

    def quiet(self):
        values = {self.days[n]["day"]: max(best, n * _DAY + _NIGHT_END - prev)
                  for n, (prev, best) in self.nights.items()}
        result = dict(valid_nights=len(values), nights=values)
        if values:
            result.update(median_ms=statistics.median(values.values()),
                          mean_ms=statistics.mean(values.values()))
        return result


class _Counts:
    def __init__(self):
        self.messages = 0
        self.speakers = set()
        self.elements = Counter()
        self.text = Counter()
        self.first_id = self.last_id = None

    def add(self, row, parts, text_kind):
        self.messages += 1
        self.speakers.add(row["sender"])
        self.elements.update(parts)
        if text_kind:
            self.text[text_kind] += 1
        self.first_id = self.first_id or row["id"]
        self.last_id = row["id"]

    def merge(self, other):
        self.messages += other.messages
        self.speakers.update(other.speakers)
        self.elements.update(other.elements)
        self.text.update(other.text)
        self.first_id = self.first_id or other.first_id
        self.last_id = other.last_id

    def result(self):
        return dict(messages=self.messages, speakers=len(self.speakers), elements=self.elements,
                    commands=self.text["commands"], pending_commands=self.text["pending_commands"],
                    language_messages=self.text["language_messages"], first_id=self.first_id,
                    last_id=self.last_id)


class _Scope:
    def __init__(self):
        self.days = defaultdict(_Counts)
        self.business_days = Counter()
        self.previous = None
        self.records = {}
        self.length = 0

    def record(self, name, value, first, last, **details):
        old = self.records.get(name)
        if old is None or value > old["value"]:
            self.records[name] = dict(value=value, first_id=first, last_id=last, ties=1, **details)
        elif value == old["value"]:
            old["ties"] += 1

    def finish_span(self):
        if self.previous is not None and self.length > 1:
            self.record("continuous_ms", self.previous[0] - self.begin_ms, self.begin_id,
                        self.previous[1], messages=self.length)

    def add(self, row, day, epoch, parts, text_kind, text_length):
        ms, key = row["ms"], row["id"]
        self.days[day].add(row, parts, text_kind)
        if text_kind == "commands":
            self.business_days[ms // _DAY] += 1  # 北京时间减 8 小时即 UTC 日期
        elif text_kind == "language_messages":
            self.record("longest_text", text_length, key, key)
        if self.previous and self.previous[2] == epoch:
            self.record("silence_ms", ms - self.previous[0], self.previous[1], key)
        if not self.previous or self.previous[2] != epoch or ms - self.previous[0] > 300_000:
            self.finish_span()
            self.begin_ms, self.begin_id, self.length = ms, key, 0
        self.length += 1
        self.previous = ms, key, epoch

    def result(self, coverage) -> dict:
        self.finish_span()
        total, months, days = _Counts(), defaultdict(_Counts), {}
        active = Counter(day[:7] for day in self.days)
        for day, counts in self.days.items():
            days[day] = counts.result()
            months[day[:7]].merge(counts)
            total.merge(counts)
        business_days, weeks = {}, Counter()
        for n, commands in self.business_days.items():
            day = _EPOCH + timedelta(days=n)
            business_days[day.isoformat()] = commands
            weeks[(day - timedelta(days=day.weekday())).isoformat()] += commands
        return dict(**total.result(), active_days=len(days), days=days,
                    months={month: {**counts.result(), **coverage.months[month], "active_days": active[month]}
                            for month, counts in months.items()}, records=self.records,
                    commands_by_business_day=business_days, commands_by_week=weeks)


def _day_records(items):
    records = {}
    for name, field in (("busiest", "messages"), ("quietest", "messages"), ("most_speakers", "speakers")):
        eligible = [item for item in items if name != "quietest" or not (item["partial"] or item["has_gap"])]
        if eligible:
            choose = min if name == "quietest" else max
            value = choose(item[field] for item in eligible)
            records[name] = {"value": value, "days": [item["day"] for item in eligible if item[field] == value]}
    return records


def _prioritize(run, audit, index, images, market, chosen):
    if set(index) != images.keys() | market.keys():
        raise ValueError("图片标识集合与消息不一致")
    for key, item in index.items():
        if item["uses"] != images[key] + market[key]:
            raise ValueError("图片发送次数与消息不一致")
        chosen[key] |= item["uses"] >= 5 or key in market
        item["priority"] = chosen[key]
    order = ordered_media(images, market, chosen)
    summary = verify_media(run, index, order)
    for kind, counts in summary.items():
        if "media" in audit and counts != audit["media"][kind]:
            raise ValueError("图片质量或来源汇总不符")
    with (run / "priority.jsonl").open("x", encoding="utf-8") as stream:
        for key in order:
            stream.write(json.dumps(index[key], ensure_ascii=False, separators=(",", ":")) + "\n")
    return summary


def build_facts(run: Path, *, selected=()) -> dict:
    """仅在本轮暂存目录生成两个新文件；selected 是纪录、回放或按需提升的图片 key。"""
    raw = (run / "audit.json").read_bytes()
    audit = json.loads(raw)
    batch = hashlib.sha256(raw)
    start, cutoff = (round(datetime.fromisoformat(audit[k]).timestamp() * 1000) for k in ("first", "last"))
    coverage = _Coverage(start, cutoff)
    index = {}
    for item in _lines(run / "media.jsonl", batch):
        if item["key"] in index:
            raise ValueError("重复图片标识")
        index[item["key"]] = item
    images, market, chosen, media_at = Counter(), Counter(), {}, defaultdict(list)
    selected = set(selected)
    members, bot, everyone, people = _Scope(), _Scope(), _Scope(), defaultdict(_Scope)
    previous = None
    epoch = 0
    for row in _lines(run / "messages.jsonl", batch):
        ms = row["ms"]
        if not start <= ms <= cutoff or previous is not None and ms < previous:
            raise ValueError("消息时间越界或倒序")
        # 首行 break_before 是批次起点；此后先在全序上累加，再向各主体投影。
        if previous is None:
            if ms > start:
                coverage.gap(start, ms)
        elif row["break_before"]:
            coverage.gap(previous, ms)
            epoch += 1
        previous = ms
        day = coverage.days[_day(ms)]["day"]
        parts, texts = [], []
        for part in row["parts"]:
            kind = part["type"]
            parts.append(kind)
            if kind == "text":
                texts.append(part["text"])
            if kind in ("image", "market_face"):
                key = part["key"]
                if key not in index or index[key]["type"] != kind:
                    raise ValueError("图片标识或类型与消息不一致")
                if key not in chosen:
                    if (index[key]["first_id"], index[key]["first_ms"]) != (row["id"], ms):
                        raise ValueError("图片首次出现位置不符")
                    chosen[key] = key in selected
                chosen[key] |= part.get("subtype") == "sticker"
                media_at[row["id"]].append(key)
                (images if kind == "image" else market)[key] += 1
        text = "".join(texts)
        status = _text_kind(text) if not row["bot"] else ""
        scopes = (everyone, bot) if row["bot"] else (everyone, members, people[row["sender"]])
        for scope in scopes:
            scope.add(row, day, epoch, parts, status, len(text))
        if not row["bot"]:
            coverage.observe_member(ms)
    if previous is None or previous < cutoff:
        coverage.gap(start if previous is None else previous, cutoff)
    group = members.result(coverage)
    stats: dict = dict(batch=batch.hexdigest(), rules="2026-p0-v1", start_ms=start, cutoff_ms=cutoff,
                       members=group, bot=bot.result(coverage), everyone=everyone.result(coverage),
                       people={sender: scope.result(coverage) for sender, scope in people.items()},
                       quiet=coverage.quiet(), months=coverage.months, items=[])
    if stats["everyone"]["messages"] != audit["kept"] or stats["bot"]["messages"] != audit["bot"]:
        raise ValueError("消息数与审计不符")
    for item in coverage.days.values():
        counts = group["days"].get(item["day"], {})
        stats["items"].append(dict(**item, messages=counts.get("messages", 0),
                                   speakers=counts.get("speakers", 0), clips=[]))
    stats["daily_mean"] = group["messages"] / len(stats["items"])
    stats["day_records"] = _day_records(stats["items"])
    anchors = list(group["records"].values())
    for record in stats["day_records"].values():
        anchors.extend(group["days"][day] for day in record["days"] if day in group["days"])
    for record in anchors:
        for anchor in (record["first_id"], record["last_id"]):
            for key in media_at.get(anchor, ()):
                chosen[key] = True
    stats["media"] = _prioritize(run, audit, index, images, market, chosen)
    with (run / "stats.json").open("x", encoding="utf-8") as stream:
        json.dump(stats, stream, ensure_ascii=False, separators=(",", ":"))
    return stats
