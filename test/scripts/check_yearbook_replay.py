"""AC-10：用隔离的 A/B 合成版本核对契约、裁剪、媒体和切版。"""

import tempfile
from unittest.mock import patch

from check_yearbook_access import CONDITIONS, PAGE, REPLAYS, STATS, auth, client, get, read, setup
from yearbook_fixture import AUTHOR, HOST, MEDIA, OTHER, PORT, READER, digest, write_json


def check(fixture):
    from webapp.__main__ import yearbook_preview_app
    from webapp.app import app
    from webapp.yearbook.release import Release

    schema = app.openapi()
    expected = {
        "GET /stats": ("Stats", "YearbookStats"),
        "GET /replays/{clip}": ("Replay", "YearbookReplay"),
        "GET /edition": ("Edition", "Edition"),
        "GET /chapters/{chapter}": ("Chapter", "Chapter"),
        "GET /entries/{entry}": ("Entry", "Chapter"),
        "GET /museum": ("Museum", "MuseumPage"),
        "GET /me": ("Me", "Personal"),
        "POST /challenges": ("Challenge", "ChallengeTurn"),
        "GET /challenges/current": ("Current", "ChallengeCurrent"),
        "DELETE /challenges/current": ("Discard", "ChallengeDiscarded"),
        "POST /challenges/answer": ("Answer", "ChallengeResult"),
        "GET /wall": ("Wall", "WallPage"),
        "PUT /wall/me": ("PutWall", "WallResult"),
        "DELETE /wall/me": ("DeleteWall", "WallResult"),
        "GET /souvenirs": ("Souvenirs", "Souvenirs"),
    }
    prefix = "/api/yearbook/2026"
    actual = {verb.upper() + " " + path.removeprefix(prefix): op
              for path, methods in schema["paths"].items() if "yearbook" in path
              for verb, op in methods.items()}
    assert actual.keys() == expected.keys(), actual.keys() ^ expected.keys()
    models = schema["components"]["schemas"]
    for route, (suffix, model) in expected.items():
        method = actual[route]
        assert method["operationId"] == "yearbook" + suffix, route
        assert method.get("security", schema["security"]) == [{"bearerAuth": []}], route
        result = method["responses"]["200"]["content"]["application/json"]["schema"]
        assert result["$ref"] == "#/components/schemas/" + model, (route, result)
        assert "revision" in models[model]["required"], route
        assert all(param["name"] != "limit" for param in method.get("parameters", [])), route
    for name, fields in {
        "Stats": "revision cutoff_ms items total page page_size", "Link": "id label",
        "Day": "day partial has_gap messages speakers clips", "Replay": "revision id highlights messages",
        "Message": "id ms nickname avatar is_me break_before parts", "Part": "kind text target thumb media animated",
    }.items():
        model = models["Yearbook" + name]
        assert set(model["properties"]) == set(model["required"]) == set(fields.split())
    for name, fields in {
        "Edition": "revision name cutoff_ms chapters notice",
        "Chapter": "revision key title lead note blocks", "Block": "key title note items",
        "Item": "label key value note values tags image thumb clip entry export_url",
        "MuseumPage": "revision items total page page_size",
        "Personal": "revision nickname avatar titles templates pages",
    }.items():
        assert set(models[name]["properties"]) == set(fields.split()), name
        assert models[name]["additionalProperties"] is False, name
    print("ok: 普通启动可导出且仅 15 个具名 JSON 操作，字段、授权、版次与操作名一致")

    http = client(yearbook_preview_app(HOST, PORT))
    assert "/yearbook/" not in http.get("/api/nav", headers=auth(AUTHOR)).text
    assert http.get("/static/yearbook/reader.html").status_code == 404
    assert http.get("/static/gate.json").status_code == 404
    shell = get(http, PAGE)
    assert shell.headers["content-type"].startswith("text/html") and "/static/yearbook.js" in shell.text
    for query in ("page=0", "page=-1", "page_size=0", "page_size=101", "page=private"):
        assert "private" not in get(http, STATS + "?" + query, 422).text
    page = get(http, STATS).json()
    last = get(http, STATS + "?page=2").json()
    days = page["items"] + last["items"]
    assert page["page"] == 1 and page["page_size"] == len(page["items"]) == 31
    assert last["page"] == 2 and len(days) == page["total"] == 59 and last["revision"] == page["revision"]
    assert sorted(days, key=lambda x: x["day"]) == days == get(http, STATS + "?page_size=100").json()["items"]
    assert days[-1]["day"] == "2026-12-29" and days[-1]["partial"] and not days[-1]["clips"]
    assert get(http, STATS + "?page=3").json()["items"] == []
    selected, = (day for day in days if day["clips"])
    assert selected["has_gap"] and selected["day"] == "2026-12-20"
    clip = selected["clips"][0]["id"]
    path = REPLAYS + clip
    detail = get(http, path).json()
    assert detail["id"] == clip and detail["revision"] == page["revision"]
    assert get(http, path + "?user_id=900004&before=9&after=500").json() == detail
    rows = detail["messages"]
    assert rows[0]["nickname"] == rows[1]["nickname"] and not rows[0]["is_me"] and rows[1]["is_me"]
    assert any(row["break_before"] for row in rows) and len(rows) == 9
    assert detail["highlights"] and set(detail["highlights"]) <= {row["id"] for row in rows}
    parts = [part for row in rows for part in row["parts"]]
    assert {part["kind"] for part in parts} == {"text", "face", "at", "reply", "image", "missing"}
    assert next(part for part in parts if part["kind"] == "reply")["target"] == rows[0]["id"]
    assert next(part for part in parts if part["kind"] == "missing") == dict(
        kind="missing", text=None, thumb=None, media=None, target=None, animated=False)
    gate = fixture.root / "gate.json"
    authors = read(gate)["authors"]
    assert READER not in authors and set(detail) == {"id", "revision", "messages", "highlights"}
    assert all(set(row) == set(models["YearbookMessage"]["required"]) for row in rows)
    for uid, mine in ((AUTHOR, {1, 3, 7}), (OTHER, {0, 2, 5, 8}), (READER, set()), (AUTHOR, {1, 3, 7})):
        assert get(http, STATS, 200, uid).json() == page
        replay = get(http, path, 200, uid)
        assert replay.json() == dict(detail, messages=[dict(row, is_me=i in mine) for i, row in enumerate(rows)])
        assert all(key not in replay.text for key in authors.values())
    print("ok: 页面与无导航、非法分页、末页和空页、同版切号只影响本人方向、引用与缺图")

    folder = fixture.root / "releases" / page["revision"]
    manifest = folder / "manifest.json"
    info = read(manifest)
    original = fixture.originals[0]
    asset = original.split("/")[-1]
    picture = folder / "media" / asset
    clip_file = folder / "clips" / (clip + ".json")
    urls = {row["avatar"] for row in rows} | {part[key] for part in parts for key in ("thumb", "media")}
    assert urls - {None} == {MEDIA + key for key in info["media"]}
    for key, mime in info["media"].items():
        result = get(http, MEDIA + key, **CONDITIONS)
        assert result.headers["content-type"] == mime and result.headers["x-content-type-options"] == "nosniff"
        assert result.content == (folder / "media" / key).read_bytes()
    assert any(p["animated"] and info["media"][p["media"].split("/")[-1]] == "image/gif" for p in parts)
    for bad in ("1" * 32, "not-a-file", "gate.json", "%2e%2e%2fgate.json", "..%5Cgate.json", "a%00b", clip + "/"):
        for prefix in (MEDIA, REPLAYS):
            get(http, prefix + bad, 404)
    data = picture.read_bytes()
    picture.write_bytes(data + b"unverified")
    get(http, original, 404, **CONDITIONS)
    picture.write_bytes(data)
    alias = fixture.root.parent / "alias"
    alias.hardlink_to(picture)
    get(http, original, 404)
    alias.unlink()
    get(http, original)
    print("ok: 头像、动图、缩略图、原图逐字节一致，路径别名、换字节和越界均拒绝")

    # 故意构造摘要正确但关联不完整的包，不能只验证文件是否存在。
    def refresh(file=None):
        if file:
            info["files"][file.relative_to(folder).as_posix()] = digest(file)
        write_json(manifest, info)
        write_json(gate, dict(read(gate), manifest_sha256=digest(manifest)))

    raw = read(clip_file)
    raw["highlights"].append("external")
    raw["messages"][0].update(is_me=True, account=AUTHOR, reason="private")
    raw["messages"][0]["parts"].extend([dict(kind="reply", target="external", text="private"), dict(kind="file")])
    write_json(clip_file, raw)
    refresh(clip_file)
    assert get(http, path).json() == detail
    info["media"][asset] = "image/gif"
    refresh()
    get(http, original, 404)
    info["media"][asset] = "image/png"
    info["clips"][clip].remove(asset)
    refresh()
    get(http, original, 404)
    get(http, path, 404)
    info["clips"][clip].append(asset)
    image = next(p for m in raw["messages"] for p in m["parts"] if p.get("media") == original)
    image["media"] = "https://example.invalid/image.png"
    write_json(clip_file, raw)
    refresh(clip_file)
    get(http, path, 404)
    image["media"] = image["thumb"]
    write_json(clip_file, raw)
    refresh(clip_file)
    get(http, original, 404)
    stats_file = folder / "stats.json"
    stats = read(stats_file)
    stats["items"] = []
    write_json(stats_file, stats)
    refresh(stats_file)
    assert get(http, STATS).json()["total"] == 0
    get(http, path, 404)
    get(http, image["thumb"], 404)
    print("ok: 不下发私有字段、外部引用、额外精彩点和未知种类，错误 MIME、孤立关联与外站地址不可读")

    previous = Release.stats

    def switch(self, number, size):
        result = previous(self, number, size)
        fixture.apply("b")
        return result

    with patch.object(Release, "stats", switch):
        get(http, STATS, 404)
    next_page = get(http, STATS + "?page=2").json()
    assert next_page["revision"] != page["revision"] and next_page["revision"] == read(gate)["active"]
    assert next_page["items"] != last["items"]
    get(http, path, 404)
    get(http, original, 404, **CONDITIONS)
    get(http, fixture.originals[1])
    print("ok: 请求中切版、分页换版、旧地址不可读，新版独立生效")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="yearbook-replay-") as work:
        fixture = setup(work)
        with patch("core.onebot_client.fetch_group_members", side_effect=AssertionError) as fetch:
            check(fixture)
            fetch.assert_not_called()
