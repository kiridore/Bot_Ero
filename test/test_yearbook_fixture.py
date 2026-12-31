"""V05 的合成包和单次媒体故障；不启动手验服务器，不监听端口。"""

import asyncio
from contextlib import closing
from io import BytesIO

import httpx
import pytest
from fastapi import HTTPException
from PIL import Image, ImageSequence

from core import config
from core.auth import make_login_key
from scripts.yearbook.demo import create_demo
from scripts.yearbook.workspace import Workspace
from test.scripts import yearbook_fixture as fixture
from webapp.app import app
from webapp.yearbook.access import open_release
from webapp.yearbook.release import Release, read_gate


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "yearbook"
    monkeypatch.setattr(config, "YEARBOOK_GROUP_ID", fixture.GROUP)
    monkeypatch.setattr(config, "YEARBOOK_ROOT", root)
    return fixture.Fixture(root)


def test_two_releases_and_controls(sample):
    first = read_gate(sample.root)
    assert set(first.authors) == set(fixture.SPEAKERS) and fixture.READER not in first.authors
    sample.apply("suspend")
    stopped = read_gate(sample.root)
    assert stopped.serial > first.serial and stopped.active is stopped.manifest_sha256 is None
    assert not stopped.authors
    sample.apply("restore")
    assert read_gate(sample.root).authors == first.authors
    sample.apply("fault")
    with pytest.raises(ValueError):
        read_gate(sample.root)
    sample.apply("recover")
    assert read_gate(sample.root).active == first.active
    sample.apply("b")
    second = read_gate(sample.root)
    assert first.active != second.active and first.authors.keys() == second.authors.keys()
    assert set(first.authors.values()).isdisjoint(second.authors.values())
    for gate, original in zip((first, second), sample.originals, strict=True):
        release = Release(sample.root, gate)
        days = release.stats(2, 31).items
        day = next(day for day in days if day.clips)
        assert day.day == "2026-12-20" and day.has_gap and days[-1].partial
        replay = release.replay(day.clips[0].id)
        assert not any(m.is_me for m in replay.messages)
        assert {m.nickname for m in replay.messages} == {fixture.NAMES[uid] for uid in gate.authors}
        assert any(m.break_before for m in replay.messages)
        parts = [p for m in replay.messages for p in m.parts]
        assert {p.kind for p in parts} == {"text", "at", "face", "reply", "image", "missing"}
        assert replay.highlights and set(replay.highlights) <= {m.id for m in replay.messages}
        assert next(p.target for p in parts if p.kind == "reply") == replay.messages[0].id
        wide, gif, tall = [p for p in parts if p.kind == "image"]
        assert wide.media == original and wide.thumb != original and gif.animated
        for photo in (wide, gif, tall):
            assert photo.media
            data, _ = release.media(photo.media.removeprefix(fixture.MEDIA))
            with Image.open(BytesIO(data)) as image:
                if photo is gif:
                    frames = {frame.convert("RGB").tobytes() for frame in ImageSequence.Iterator(image)}
                    assert len(frames) >= 3
                else:
                    assert (image.width > image.height) == (photo is wide)


def test_open_release_rejects_suspension_even_if_same_version_restored(sample, monkeypatch):
    monkeypatch.setattr(config, "YEARBOOK_TEST_USER", fixture.READER)
    before = read_gate(sample.root)
    with pytest.raises(HTTPException) as exc:
        with open_release(fixture.READER) as release:
            release.stats(1, 31)
            sample.apply("suspend")
            sample.apply("restore")
    assert exc.value.status_code == 503
    after = read_gate(sample.root)
    assert after.active == before.active and after.serial > before.serial


def test_workbench_package_through_authenticated_routes(tmp_path, monkeypatch):
    plan, batch = create_demo(tmp_path)
    with closing(Workspace(plan, batch, demo=True)) as workspace:
        monkeypatch.setattr(config, "YEARBOOK_GROUP_ID", workspace.config["group"])
        monkeypatch.setattr(config, "YEARBOOK_ROOT", workspace.root)
        monkeypatch.setattr(app.state, "yearbook_preview", True, raising=False)
        monkeypatch.setattr(app.state, "yearbook_port", fixture.PORT, raising=False)
        clip = workspace.rows("clip")[0]["id"]
        workspace.range(clip, "m1", "m6", ["m4"])
        workspace.decide([clip], ["replay"], "approved")
        version = workspace.generate()
        transport = httpx.ASGITransport(app=app, client=(fixture.HOST, 12345))

        async def check():
            async with httpx.AsyncClient(transport=transport, base_url=fixture.SITE) as client:
                endpoint = "/api/yearbook/2026/stats"
                client.headers["Authorization"] = "Bearer " + make_login_key("55504")
                assert (await client.get(endpoint)).status_code == 404
                workspace.activate(version)
                stats = (await client.get(endpoint)).json()
                assert stats["revision"] == version
                target = "/api/yearbook/2026/replays/" + stats["items"][0]["clips"][0]["id"]
                for uid, own in (("55501", [2, 4, 6]), ("55502", [1, 3, 5]), ("55504", [])):
                    client.headers["Authorization"] = "Bearer " + make_login_key(uid)
                    response = await client.get(target)
                    assert response.status_code == 200
                    messages = response.json()["messages"]
                    assert [i for i, msg in enumerate(messages, 1) if msg["is_me"]] == own
                    assert all("author" not in msg for msg in messages)
                    photo = next(p for m in messages for p in m["parts"] if p["kind"] == "image")
                    assert (await client.get(photo["media"])).status_code == 200
                workspace.suspend()
                for url in (endpoint, target, photo["media"]):
                    assert (await client.get(url)).status_code == 404

        asyncio.run(check())


def test_only_first_full_image_loses_bearer_and_cookie(sample, monkeypatch):
    monkeypatch.setattr(app.state, "yearbook_preview", True, raising=False)
    monkeypatch.setattr(app.state, "yearbook_port", fixture.PORT, raising=False)
    wrapped = fixture.fail_first_original(app, sample.originals)
    transport = httpx.ASGITransport(app=wrapped, client=(fixture.HOST, 12345))
    key = make_login_key(fixture.READER)
    headers = {"Authorization": "Bearer " + key, "Cookie": "botero_key=" + key}

    async def check():
        async with httpx.AsyncClient(transport=transport, base_url=fixture.SITE) as client:
            page = await client.get("/api/yearbook/2026/stats?page=2", headers=headers)
            assert page.status_code == 200
            link = next(day["clips"][0] for day in page.json()["items"] if day["clips"])
            replay = await client.get("/api/yearbook/2026/replays/" + link["id"], headers=headers)
            assert replay.status_code == 200
            photo = next(p for m in replay.json()["messages"] for p in m["parts"] if p["kind"] == "image")
            assert (await client.get(photo["thumb"], headers=headers)).status_code == 200
            assert (await client.get(photo["media"], headers=headers)).status_code == 401
            assert (await client.get(photo["media"], headers=headers)).status_code == 200
            assert (await client.get(photo["media"])).status_code == 401

    asyncio.run(check())
