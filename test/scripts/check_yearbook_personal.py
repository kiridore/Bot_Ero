"""ON-01/02/04/05/10：正式版按当前会话取数；只使用隔离合成包。"""

import tempfile
from unittest.mock import patch

from check_yearbook_access import AUTHOR, OTHER, READER, get, read
from yearbook_online_fixture import HIGH, IMAGE, SINGLE, equip_titles, setup

API = "/api/yearbook/2026"


def check(fixture):
    from core.yearbook_format import PAGES, REPORT, STORED, TEMPLATES
    from webapp.yearbook import collection

    def fetch(path: str, uid: str | None = AUTHOR, status: int = 200):
        response = get(fixture.http, API + path, status, uid)
        assert not any(person in response.text for person in fixture.people.values())
        if status == 200:
            assert response.json()["revision"] == fixture.version
        return response.json()

    assert fetch("/edition") == read(fixture.folder / "book.json")
    with patch.object(collection, "publication", return_value=("收藏版已修订", None)) as publication:
        edition = fetch("/edition")
        assert tuple(edition["chapters"]) == PAGES
        assert edition["notice"] == read(fixture.folder / "book.json")["notice"] + "\n收藏版已修订"
        for key in STORED:
            assert fetch("/chapters/" + key)["key"] == key
        publication.assert_called_once()
    assert fetch("/chapters/A01", READER) == fetch("/chapters/A01", OTHER)
    for path in ("/edition", "/chapters/C02", "/entries/" + "a" * 32, "/museum", "/me"):
        fetch(path, None, 401)
        assert AUTHOR not in fetch(path + "?user_id=" + AUTHOR, OTHER, 422)["detail"]
    for path in ("/chapters/A09", "/chapters/T05", "/chapters/B15", "/chapters/..%5Cbook",
                 "/entries/" + "a" * 32, "/entries/..%5Cbook", "/entries/" + fixture.people[AUTHOR]):
        fetch(path, status=404)
    print("ok: 共同目录、修订通知、白名单、匿名拒绝与禁止指定账号")

    reports = {}
    for uid in (AUTHOR, OTHER, READER, SINGLE, IMAGE, HIGH):
        report = reports[uid] = fetch("/me", uid)
        assert tuple(report["templates"]) == TEMPLATES and report["titles"] == []
        impression = fetch("/chapters/B13", uid)
        assert impression == report["pages"][REPORT.index("B13")]
        assert all(block["key"] != "titles" for block in impression["blocks"])
        assert tuple(page["key"] for page in report["pages"]) == REPORT
        assert all(page["revision"] == fixture.version for page in report["pages"])
        assert fetch("/chapters/B02", uid) == report["pages"][1]
    assert reports[AUTHOR]["nickname"] == reports[OTHER]["nickname"]
    assert reports[AUTHOR]["pages"][1] != reports[OTHER]["pages"][1]
    assert fetch("/me", AUTHOR) == reports[AUTHOR]
    guest = reports[READER]
    assert not guest["nickname"] and not guest["avatar"]
    assert all("群体视角" in page["lead"] for page in guest["pages"])
    assert {SINGLE, IMAGE}.isdisjoint(read(fixture.root / "gate.json")["authors"])
    private_avatar = reports[IMAGE]["avatar"]
    get(fixture.http, private_avatar, 200, IMAGE)
    get(fixture.http, private_avatar, 404, AUTHOR)
    equip_titles(READER, 10)
    equip_titles(AUTHOR, 55, 1, 43)
    assert fetch("/me", AUTHOR) == dict(reports[AUTHOR], titles=["板油", "幸运星", "光之战士"])
    assert fetch("/me", OTHER) == reports[OTHER]
    assert fetch("/me", READER) == dict(guest, titles=["猫"])
    equip_titles(AUTHOR)
    assert fetch("/me", AUTHOR) == reports[AUTHOR]
    print("ok: B13 无称号选择，佩戴随会话与槽位变化，卸下后不展示已解锁称号")

    def summary(uid):
        return {item["key"]: int(item["value"]) for item in reports[uid]["pages"][-1]["blocks"][0]["items"]}

    assert summary(SINGLE)["messages"] == 1 and summary(IMAGE)["characters"] == 0
    assert summary(IMAGE)["stickers"] == 2 and summary(HIGH)["messages"] > 10000
    assert sum(summary(uid)["messages"] for uid in reports if uid != READER) == sum(
        day["messages"] for day in fetch("/stats?page_size=100")["items"])
    print("ok: 同名切号、无发言、未入回放的单条/纯图、高活跃十四主题与总量守恒")

    common = fetch("/chapters/C02", READER)
    usage = f"usage/{fixture.people[SINGLE]}.json"
    fixture.replace(usage, dict(key="C02", title="仅本人", blocks=[dict(key="mine", items=[dict(label="我的指令")])]))
    mine = fetch("/chapters/C02", SINGLE)
    assert mine["blocks"][:-1] == common["blocks"] and mine["blocks"][-1]["items"][0]["label"] == "我的指令"
    assert fetch("/chapters/C02", AUTHOR) == fetch("/chapters/C02", READER) == common
    fixture.replace(usage, dict(key="B11", title="错误分片"))
    fetch("/chapters/C02", SINGLE, 503)
    fixture.replace(usage, {})
    print("ok: C02 只拼接本人使用记录，空补充不占位，错章拒读")

    word = fetch("/chapters/A07")["blocks"][0]["items"][0]
    assert fetch("/entries/" + word["entry"])["key"] == "T04"
    museum = fetch("/museum")
    assert museum["page"] == 1 and museum["page_size"] == 24 and museum["total"] == 2
    first, second = museum["items"]
    assert fetch("/entries/" + first["entry"])["key"] == "T05"
    assert fetch("/museum?hall=月度精选&q=晚")["items"] == [second]
    assert not fetch("/museum?hall=月度")["items"]
    # 四个排序分别有不同的第一名；同分保持原序，筛选后再分页。
    exhibits = [dict(first, label=f"藏品{i}", values=[2 if i == j else 1 for j in range(4)]) for i in range(51)]
    fixture.replace("museum.json", exhibits)
    for i, sort in enumerate(("uses", "people", "days", "span")):
        top = fetch(f"/museum?sort={sort}&page_size=50")
        assert top["total"] == 51 and len(top["items"]) == 50 and top["items"][0] == exhibits[i]
        assert fetch(f"/museum?sort={sort}&page_size=50&page=2")["items"] == exhibits[-1:]
    assert fetch("/museum?q=品1&page_size=10&page=2")["items"] == [exhibits[19]]
    assert not fetch("/museum?page=4")["items"]
    for query in ("page=0", "page=1&page=2", "page_size=0", "page_size=51", "sort=private", "limit=1"):
        fetch("/museum?" + query, status=422)
    for bad in (dict(values=[1]), dict(values=[1, 2, 3, None]), dict(image="https://example.invalid/private"),
                dict(value=3), dict(clip="private"), dict(account=AUTHOR)):
        fixture.replace("museum.json", [dict(first, **bad)])
        fetch("/museum", status=503)
    print("ok: 词条与藏品详情、四种稳定排序、筛选、末页、越界与非法正文拒读")

    path = f"people/{fixture.people[AUTHOR]}.json"
    body = read(fixture.folder / path)
    fixture.replace("people/guest.json", body)
    fetch("/me", READER, 503)
    fetch("/chapters/B01", READER, 503)
    for invalid in (dict(body, revision=fixture.version), dict(body, pages=body["pages"][1:]),
                    dict(body, pages=body["pages"][::-1]), dict(body, avatar="//example.invalid/private"),
                    dict(body, user_id=AUTHOR)):
        fixture.replace(path, invalid)
        fetch("/me", status=503)
        fetch("/chapters/B01", status=503)
    assert fetch("/me", OTHER) == reports[OTHER]
    old = fixture.version
    fixture.apply("b")
    fetch("/me?revision=" + old, status=409)
    fetch("/entries/" + word["entry"], status=404)
    get(fixture.http, private_avatar, 404, IMAGE)
    assert fetch("/me?revision=" + fixture.version, HIGH) != reports[HIGH]

    current = read(fixture.folder / "book.json")
    assert current["chapters"][:2] == ["00", "02"] and "01" not in current["chapters"]
    fetch("/chapters/01", status=404)
    legacy = ["00", "01", *current["chapters"][1:]]
    fixture.replace("book.json", dict(current, chapters=legacy))
    fetch("/edition", status=503)
    fixture.replace("book.json", current)
    picture = fetch("/me", IMAGE)["avatar"]
    members = [dict(key="members", items=[dict(label="示例头像", image=picture)])]
    fixture.replace("chapters/01.json", dict(key="01", title="旧序章", blocks=members))
    fetch("/edition", status=503)
    fixture.replace("book.json", dict(current, chapters=legacy))
    assert fetch("/edition") == current
    get(fixture.http, picture, 404, READER)
    fixture.replace("chapters/00.json", dict(key="00", title="封面", blocks=members))
    assert fetch("/chapters/00")["blocks"] == []
    get(fixture.http, picture, 404, READER)
    get(fixture.http, picture, 200, IMAGE)
    fixture.replace("chapters/E01.json", dict(key="E01", title="尾声", blocks=members))
    get(fixture.http, picture, 200, READER)
    fetch("/chapters/01", status=404)
    assert fetch("/chapters/02")["key"] == "02"
    for invalid in (legacy + ["01"], legacy + ["03"], legacy[:-1]):
        fixture.replace("book.json", dict(current, chapters=invalid))
        fetch("/edition", status=503)
    print("ok: 新旧版封面直达目录，旧序章和封面不开放图片，尾声保留图片")
    fixture.apply("suspend")
    fetch("/me", status=404)
    print("ok: 本人分片拒绝越权字段、错序/缺页和外链；切版后旧版次与旧详情失效，停供不可读")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="yearbook-personal-") as work:
        fixture = setup(work)
        with patch("core.onebot_client.fetch_group_members", side_effect=AssertionError) as fetch_members, \
                patch("core.onebot_client._call_onebot", side_effect=AssertionError) as call:
            check(fixture)
            fetch_members.assert_not_called()
            call.assert_not_called()
        print("ok: 群籍与 OneBot 调用均为零")
