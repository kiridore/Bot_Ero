"""AC-08：合成包与共享认证；禁用群名单查询，不监听、不读取部署配置。"""

import json
import logging
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient

from _env import write_config
from yearbook_fixture import (AUTHOR, BOT, GROUP, HOST, OTHER, PORT, READER, SITE, Fixture, digest,
                              fail_first_original, write_json)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
PAGE = "/yearbook/2026"
STATS = "/api/yearbook/2026/stats"
REPLAYS = "/api/yearbook/2026/replays/"
READERS = (AUTHOR, OTHER, READER)
CONDITIONS = {"Range": "bytes=0-1", "If-None-Match": "*", "If-Modified-Since": "Wed, 01 Jan 2031 00:00:00 GMT"}


def setup(tmp, legacy=False):
    logging.getLogger("httpx").setLevel(logging.WARNING)
    root = Path(tmp).resolve() / "yearbook"
    options = dict(paths={"donate": str(root.parent / "donate")},
                   bot=dict(qq=BOT, default_group=900099, super_users=[int(OTHER)]))
    if not legacy:
        options["paths"]["yearbook"] = str(root)
        options["yearbook"] = {"group_id": GROUP}
    os.environ["BOTERO_CONFIG"] = write_config(tmp, **options)
    return Fixture(root)


def client(app, ip=HOST):
    # Starlette 0.41 TestClient 默认的合成来源是 testclient，不是回环。
    async def local(scope, receive, send):
        await app(dict(scope, client=(ip, 12345)), receive, send)
    return TestClient(local, base_url=SITE, follow_redirects=False)


def auth(uid):
    from core.auth import make_login_key
    return {"Authorization": "Bearer " + make_login_key(uid)} if uid else {}


def get(http, path, status=200, uid: str | None = AUTHOR, /, **headers):
    response = http.get(path, headers={**auth(uid), **headers})
    assert response.status_code == status, (path, status, response.status_code)
    assert response.headers["Cache-Control"] == "private, no-store"
    if status >= 400:
        assert set(response.json()) == {"detail"} and isinstance(response.json()["detail"], str)
        assert "location" not in response.headers and len(response.content) < 100
    return response


def read(path):
    return json.loads(path.read_bytes())


def check(fixture):
    from core import config
    from core.auth import make_login_key
    from webapp.__main__ import main, yearbook_preview_app
    from webapp.app import app
    from webapp.yearbook import access, release

    root = fixture.root
    gate = root / "gate.json"
    data = read(gate)
    folder = root / "releases" / data["active"]
    manifest = folder / "manifest.json"
    info = read(manifest)
    clip = next(iter(info["clips"]))
    original = fixture.originals[0]
    messages = read(folder / "clips" / (clip + ".json"))["messages"]
    thumb = next(p["thumb"] for m in messages for p in m["parts"] if p["media"] == original)
    paths = [PAGE, STATS, REPLAYS + clip, messages[0]["avatar"], thumb, original]
    http = client(app)

    def refuse(host=HOST, port=PORT):
        try:
            yearbook_preview_app(host, port)
        except ValueError:
            assert not app.state.yearbook_preview
        else:
            raise AssertionError("验收启动错误放行")

    assert not config.YEARBOOK_GROUP_ID and config.YEARBOOK_ROOT == config.YEARBOOK_INBOX / "live"
    refuse()
    for path in paths:
        get(http, path, 404)
    config.YEARBOOK_ROOT, config.YEARBOOK_GROUP_ID = root, GROUP
    with patch.object(access, "Release", side_effect=AssertionError("未授权的普通启动不能读包")):
        for path in paths:
            get(http, path, 404)
    for host in ("0.0.0.0", "::", "localhost", "127.0.0.2", "192.0.2.1"):
        refuse(host)
    refuse(port=0)
    for attr in ("IMAGE_ROOT", "DONATE_DIR", "ACTIVITY_ROOT", "FORUM_IMAGES_ROOT", "THUMB_CACHE_DIR"):
        with patch.object(config, attr, root.parent):
            refuse()
    with patch("webapp.yearbook.preview.STATIC_DIR", root / "releases"):
        refuse()
    old_gate = dict(data, owner=AUTHOR, members=data["authors"], revoked=[])
    del old_gate["authors"]
    for changes in ({"group_id": "900099"}, {"year": 2025}, {"min_review": 2}, {"pending": "x"},
                    {"active": "../other"}, {"manifest_sha256": "0" * 64}, {"owner": AUTHOR},
                    {"members": {}}, {"revoked": []}, {"authors": {AUTHOR: "x"}},
                    {"authors": {AUTHOR: "a" * 32, OTHER: "a" * 32}},
                    {"active": None, "manifest_sha256": None}, {"active": None, "manifest_sha256": None, "authors": {}}):
        write_json(gate, dict(data, **changes))
        refuse()
    write_json(gate, old_gate)
    refuse()
    gate.write_bytes(b"{")
    refuse()
    fixture.apply("a")
    gate.write_bytes(b'{"authors":{},' + gate.read_bytes()[1:])
    refuse()

    def legacy_manifest():
        write_json(manifest, dict(info, format=1))
        write_json(gate, dict(data, manifest_sha256=digest(manifest)))

    legacy_manifest()
    refuse()
    write_json(manifest, info)
    fixture.apply("a")
    with patch.object(sys, "argv", ["webapp", "--yearbook-preview", "--host", HOST]), patch("uvicorn.run") as run:
        main()
        run.assert_called_once_with(app, host=HOST, port=PORT, workers=1, proxy_headers=False, access_log=False)
    assert app.state.yearbook_preview
    get(client(app, "192.0.2.1"), PAGE, 403)
    for key, value in [("Host", "localhost:8765"), ("Host", "127.0.0.1:1"), ("Forwarded", "for=127.0.0.1"),
                       ("X-Forwarded-Host", "localhost"), ("X-Real-IP", HOST), ("Origin", "null"),
                       ("Referer", "http://127.0.0.1:8765.example/"), ("Sec-Fetch-Site", "cross-site")]:
        get(http, PAGE, 403, **{key: value})
    for path in ("/media/1/gate.json", "/donate/media/gate.json", "/api/tools/icon", "/api/timeline", "/"):
        get(http, path, 404)
    assert http.get("/login").status_code == http.get("/shared/auth.js").status_code == 200
    alias = root.parent / "auth.js"
    alias.hardlink_to(gate)
    with patch("webapp.yearbook.preview._SHARED", root.parent):
        get(http, "/shared/auth.js", 404)
    alias.unlink()
    assert get(http, PAGE, 302, None).headers["location"] == "/login?next=%2Fyearbook%2F2026"
    for path in paths[1:]:
        get(http, path, 401, None, **CONDITIONS)
    print("ok: 旧配置、默认关闭、启动校验、回环与入口边界、匿名 302/401")

    for uid in READERS:
        with patch("webapp.app.resolve_display_name", return_value="合成"), patch("webapp.app.resolve_avatar_url", return_value=""):
            login = http.post("/api/auth/login", json={"key": make_login_key(uid)})
        assert login.status_code == 200 and login.json()["user_id"] == uid
        bearer = [get(http, path, 200, uid, **CONDITIONS).content for path in paths]
        http.cookies.set("botero_key", login.json()["token"])
        for path, expected in zip(paths, bearer, strict=True):
            assert get(http, path, 200, None, Origin=SITE, Referer=SITE + PAGE).content == expected
        get(http, original, 401, None, Authorization="Bearer invalid")
        other = get(http, REPLAYS + clip, 200, OTHER).json()["messages"]
        assert other[0]["is_me"] and not other[1]["is_me"]
        http.cookies.clear()
        get(http, original, 401, None, **CONDITIONS)
    assert get(http, original, **CONDITIONS).content == (folder / "media" / original.split("/")[-1]).read_bytes()
    fault = client(fail_first_original(app, fixture.originals))
    get(fault, STATS)
    get(fault, REPLAYS + clip)
    get(fault, thumb)
    get(fault, original, 401, Cookie="botero_key=" + make_login_key(AUTHOR))
    get(fault, original)
    get(fault, original, 401, None)
    print("ok: 两位同名作者和无记录账号均可读，cookie 与 Bearer、退出、媒体条件与首次大图 401")

    for invalid in (old_gate, dict(data, pending="incomplete")):
        write_json(gate, invalid)
        for path in paths:
            get(http, path, 503, READER, **CONDITIONS)
    legacy_manifest()
    for path in paths:
        get(http, path, 503, READER, **CONDITIONS)
    write_json(manifest, info)
    fixture.apply("a")
    print("ok: 旧名单、未完成变更和摘要正确的旧格式清单均拒读")

    old_file = release.Release._file

    def blocked(self, name):
        result = old_file(self, name)
        if name.startswith("media/"):
            ready.set()
            assert resume.wait(10)
        return result

    for command, restore, status in (("suspend", "restore", 404), ("fault", "recover", 503), ("b", "a", 404)):
        ready, resume = Event(), Event()
        with patch.object(release.Release, "_file", blocked), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(get, http, original, status, READER, **CONDITIONS)
            try:
                assert ready.wait(10)
                fixture.apply(command)
            finally:
                resume.set()
            pending.result()
        for path in (paths[2:] if command == "b" else paths):
            get(http, path, status, READER, **CONDITIONS)
        fixture.apply(restore)
        for path in paths:
            get(http, path, 200, READER)
    print("ok: 已读到原图字节时停供、控制损坏、切版均不泄漏，恢复后可读")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="yearbook-access-") as work:
        fixture = setup(work, legacy=True)
        with patch("core.onebot_client.fetch_group_members", side_effect=AssertionError) as fetch, \
                patch("core.onebot_client._call_onebot", side_effect=AssertionError) as call:
            check(fixture)
            fetch.assert_not_called()
            call.assert_not_called()
        print("ok: 群名单及 OneBot 调用次数均为 0（社区登录资料使用合成值）")
