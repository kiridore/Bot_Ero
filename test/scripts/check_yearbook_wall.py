"""ON-07：合成正式包实际走登录、同源写入、附件、SQLite 写锁和封存快照。"""
import base64
import tempfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from check_yearbook_access import AUTHOR, OTHER, READER, auth, get
from yearbook_online_fixture import NAMES, PUBLIC_HEADERS, PUBLIC_ORIGIN, setup

WALL = "/api/yearbook/2026/wall"
ME = WALL + "/me"


def encode(raw):
    return base64.b64encode(raw).decode("ascii")


def picture(fmt="PNG", *, animated=False, size=(18, 9)):
    out = BytesIO()
    image = Image.new("RGB", size, "teal")
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "not-for-publication")
    options: dict = dict(pnginfo=info) if fmt == "PNG" else {}
    if animated:
        options.update(save_all=True, append_images=[Image.new("RGB", size, "orange")])
    image.save(out, fmt, **options)
    return encode(out.getvalue())


def race(*actions):
    start = Barrier(len(actions))

    def run(action):
        start.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


def check(fixture):
    from core import config
    from core.db.yearbook import transaction
    from fastapi.testclient import TestClient
    from webapp.app import app
    from webapp.yearbook import wall
    from webapp.yearbook.release import Release

    http, root = fixture.http, fixture.root
    directory = root / "wall" / "2026"

    def page(uid=AUTHOR, query=""):
        return get(http, WALL + query, 200, uid).json()

    def request(method, uid, payload, status: int | None = 200):
        response = http.request(method, ME, headers={**auth(uid), **PUBLIC_HEADERS}, json=payload)
        if status is None:
            return response.status_code
        assert response.status_code == status, (status, response.status_code, response.text[:120])
        assert response.headers["Cache-Control"] == "private, no-store"
        if status != 200:
            assert set(response.json()) == {"detail"} and len(response.content) < 140
            return response.json()
        assert response.json()["revision"] == fixture.version
        return response.json()["mine"]

    def put(uid: str | None = AUTHOR, expected="", status: int | None = 200, **changes):
        payload = dict(revision=fixture.version, expected=expected, text="一路同行", image_action="keep")
        return request("PUT", uid, {**payload, **changes}, status)

    def delete(uid, version, status=200):
        return request("DELETE", uid, dict(revision=fixture.version, expected=version), status)

    get(http, WALL, 401, None)
    get(http, WALL + "?page_size=51", 422)
    get(http, WALL + "?page=0", 422)
    get(http, WALL + "?limit=1", 422)
    get(http, WALL + "?user_id=" + OTHER, 422)
    get(http, WALL + "?page=1&page=2", 422)
    get(http, WALL + "?revision=" + "0" * 32, 409)
    put(None, status=401)
    assert page()["signature"] == page(OTHER)["signature"] == NAMES[AUTHOR]
    fallback = page(READER)["signature"]
    assert fallback.startswith("年鉴读者·") and fallback != READER and page(READER)["signature"] == fallback
    assert page("900009")["signature"] != fallback
    assert page()["mine"] is None and not page()["sealed"]
    posted = put(text="代理后发表", offline_consent=False)
    assert page()["mine"] == posted and not posted["offline_consent"]
    delete(AUTHOR, posted["version"])
    assert page()["mine"] is None
    invalid_inputs: list[dict] = [
        {"text": "\r\n　 "}, {"text": "字" * 1001}, {"text": "a\x00b"}, {"text": 5},
        {"user_id": OTHER}, {"signature": "假名"}, {"offline_consent": 1}, {"images": [1, 2]},
        {"image_action": "replace"}, {"image_base64": picture()}, {"image_action": "url"},
    ]
    for invalid in invalid_inputs:
        put(status=422, **invalid)
    for bad in ("not base64", encode(b"<svg/>"), picture("GIF"), picture(animated=True), picture("WEBP", animated=True),
                [picture(), picture()]):
        put(status=422, image_action="replace", image_base64=bad)
    for fmt in ("JPEG", "PNG", "WEBP"):
        put(status=422, image_action="replace", image_base64=encode(base64.b64decode(picture(fmt)) * 2))
    put(status=413, image_action="replace", image_base64=encode(b"x" * (5 * 1024 * 1024 + 1)))
    put(status=413, image_action="replace", image_base64=picture(size=(4001, 4000)))
    headers = {**auth(AUTHOR), "Content-Type": "application/json"}
    assert http.put(ME, content=b'{"image_base64":"a","image_base64":"b"}', headers=headers).status_code == 422
    assert http.put(ME, content=b" " * (8 * 1024 * 1024 + 1), headers=headers).status_code == 413
    assert http.put(ME, json={}, headers={**headers, "Origin": "https://wrong.invalid"}).status_code == 403
    assert page()["total"] == 0 and not directory.exists()

    # 两个窗口都以为还没有发表；恰好 1,000 码点，换行先归一化。
    text = "🌿" * 998 + "\n末"
    create = lambda: put(status=None, text="　" + text.replace("\n", "\r\n") + "\r\n", image_action="replace",
                         image_base64=picture())
    assert sorted(race(create, create)) == [200, 409]
    mine = page()["mine"]
    assert mine["text"] == text and not mine["offline_consent"] and len(list(directory.iterdir())) == 1
    first = mine["image"]
    get(http, first, 401, None)
    data = get(http, first, 200, OTHER).content
    assert data != base64.b64decode(picture()) and b"not-for-publication" not in data
    assert Image.open(BytesIO(data)).format == "PNG"
    public = page(OTHER)
    assert public["mine"] is None and set(public["items"][0]) == {"text", "signature", "image", "is_me"}
    assert not public["items"][0]["is_me"] and public["items"][0]["signature"] == NAMES[AUTHOR]
    put(OTHER, mine["version"], 409)
    delete(OTHER, mine["version"], 409)
    put(revision="0" * 32, status=409)
    guest = put(READER, text="只在线可见", image_action="replace", image_base64=picture("JPEG"), offline_consent=True)
    assert guest["signature"] == fallback
    guest = put(READER, guest["version"], text=guest["text"], offline_consent=False)
    assert guest["image"] and not guest["offline_consent"]
    assert page(READER, "?page_size=1")["mine"] == guest
    assert page(query="?page=2&page_size=1")["items"][0]["text"] == guest["text"]
    assert sorted(race(*(lambda word=word: put(AUTHOR, mine["version"], None, text=word, offline_consent=True)
                         for word in ("甲", "乙")))) == [200, 409]
    current = page()["mine"]
    assert current["text"] in ("甲", "乙") and current["image"] == first
    assert page()["items"][0]["text"] == current["text"]
    delete(AUTHOR, mine["version"], 409)
    current = put(AUTHOR, current["version"], text="换图", image_action="replace", image_base64=picture("WEBP"))
    assert not current["offline_consent"] and current["image"] != first
    get(http, first, 404, OTHER)
    get(http, current["image"])
    removed = put(AUTHOR, current["version"], image_action="remove")
    assert not removed["image"]
    get(http, current["image"], 404)
    current = put(AUTHOR, removed["version"], image_action="replace", image_base64=picture())
    delete(AUTHOR, current["version"])
    get(http, current["image"], 404)
    assert page()["mine"] is None

    before = set(directory.iterdir())
    assert len(before) == 1  # 仅余另一位作者的在线图。
    with patch.object(Release, "verify", side_effect=[None, ValueError("commit veto")]):
        put(status=503, image_action="replace", image_base64=picture())
    assert set(directory.iterdir()) == before and page()["mine"] is None
    current = put(AUTHOR, text="明确授权的留言", offline_consent=True, image_action="replace", image_base64=picture())
    fixture.apply("b")
    get(http, current["image"], 404)
    current = page()["mine"]
    image = get(http, current["image"]).content
    with transaction() as conn:
        try:
            wall.snapshot(conn, 2026, root)
            raise AssertionError("封存前不应导出")
        except ValueError:
            pass
        key, unsigned = (conn.execute("SELECT image FROM yearbook_wall WHERE user_id=?", (uid,)).fetchone()[0]
                         for uid in (AUTHOR, READER))
    stored = wall._image_path(root, 2026, key)
    untouched = wall._image_path(root, 2026, unsigned)
    orphan = directory / ("wall-" + "a" * 32 + ".part")
    orphan.write_bytes(b"incomplete")
    unrelated = directory / ("b" * 32 + ".png")
    unrelated.touch()
    # 走真实应用嵌套路由生命周期；停供不探测目录，版次或 DB 异常不清理、不阻塞社区。
    fixture.apply("inactive")
    with patch.object(wall, "open_edition") as opened, TestClient(app):
        opened.assert_not_called()
    fixture.apply("b")
    with patch.object(config, "DB_PATH", root / "missing.db"), TestClient(app):
        assert orphan.exists() and not config.DB_PATH.exists()
    with patch.object(config, "DB_PATH", root / "empty.db"):
        config.DB_PATH.touch()
        with TestClient(app):
            assert orphan.exists() and not config.DB_PATH.stat().st_size
    alias = directory / ("wall-" + "c" * 32 + ".png")
    alias.hardlink_to(stored)
    with TestClient(app):
        assert orphan.exists() and alias.exists()
    alias.unlink()
    fixture.apply("fault")
    with TestClient(app):
        assert orphan.exists()
    fixture.apply("recover")
    with TestClient(app):
        assert set(directory.iterdir()) == {stored, untouched, unrelated}
    current = page()["mine"]
    stored.write_bytes(b"tampered")
    get(http, current["image"], 503)
    stored.write_bytes(image)
    # 故意破坏未同意图片，证明快照连该图片的字节都不会读取。
    untouched.write_bytes(b"not consented")

    def freeze():
        with transaction() as conn:
            return wall.seal(conn, 2026)

    revision, status = race(freeze, lambda: put(AUTHOR, current["version"], None, text="封存前修改", offline_consent=True))
    assert status in (200, 403)
    expected = "封存前修改" if status == 200 else current["text"]
    assert freeze() == revision and page()["sealed"]
    assert page()["mine"]["text"] == expected and page()["items"][0]["text"] == guest["text"]
    version = page()["mine"]["version"]
    put(OTHER, status=403)
    put(AUTHOR, version, 403)
    delete(AUTHOR, version, 403)
    with transaction() as conn:
        snap = wall.snapshot(conn, 2026, root)
        assert snap == dict(year=2026, revision=revision, items=[
            dict(signature=current["signature"], text=expected, image_base64=encode(image))])
        entry = conn.execute("SELECT entry FROM yearbook_wall WHERE user_id=?", (AUTHOR,)).fetchone()[0]
        try:
            wall.remove_entry(conn, 2026, entry, "0" * 32)
            raise AssertionError("过期撤下不得生效")
        except ValueError:
            pass
        assert wall.seal(conn, 2026) == revision
        wall.remove_entry(conn, 2026, entry, version)
    with transaction() as conn:
        revised = wall.snapshot(conn, 2026, root)
        assert not revised["items"] and revised["revision"] != revision
    get(http, current["image"], 404)
    with TestClient(app):
        assert not stored.exists() and untouched.exists()
    assert page()["sealed"] and page()["mine"] is None and page()["total"] == 1


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="yearbook-wall-") as work:
        check(setup(work, public_origin=PUBLIC_ORIGIN))
    print("ON-07: wall, private media, concurrency and consent snapshot passed")
