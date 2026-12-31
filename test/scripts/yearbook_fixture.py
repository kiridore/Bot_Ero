"""V05 本机合成演练，独立进程运行，不由 pytest 启动服务。

1. python test/scripts/yearbook_fixture.py [--dir 仓库外不存在的临时目录]
2. 另一终端设置 BOTERO_CONFIG 为打印的路径，启动
   python -m webapp --yearbook-preview --host 127.0.0.1
3. 打开 /yearbook/2026，用 login.key、other.key（两位同名作者）或 reader.key（无记录）登录。
   第 2 页 12-20 的首张横图是故障目标。单独演练原图 401 时，只将第 2 步命令换为
   python test/scripts/yearbook_fixture.py serve。
4. 向 control.txt 写一条命令，待文件消失再发下一条：a/b 切版；suspend/restore 停供或恢复；
   fault/recover 模拟或恢复控制记录损坏。
   先停 Web，再发 stop；默认目录自动清除，--dir 目录由调用者自行清理。
"""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from secrets import token_hex
from typing import cast

from PIL import Image, ImageDraw

from _env import write_config

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
PORT = 8765
SITE = f"http://{HOST}:{PORT}"
MEDIA = "/api/yearbook/2026/media/"
GROUP, BOT, AUTHOR, OTHER, READER, THIRD = "900001", "900002", "900003", "900004", "900005", "900006"
SPEAKERS = (AUTHOR, OTHER, THIRD)
NAMES = {AUTHOR: "小舟", OTHER: "小舟", READER: "读者", THIRD: "在灯塔旁等海风吹来的纸飞机"}
COMMANDS = "a/b suspend/restore fault/recover stop"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def sunset(width, height, x):
    image = Image.new("RGB", (width, height), "#f7ad7b")
    draw = ImageDraw.Draw(image)
    horizon = height * 3 // 5
    r = min(width, height) // 7
    y = int(height * (0.2 + x * 0.4))
    cx = int(x * width)
    draw.ellipse((cx - r, y - r, cx + r, y + r), fill="#fff6bd")
    draw.rectangle((0, horizon, width, height), fill="#307d8e")
    for i in range(1, 7):
        line = horizon + (height - horizon) * i // 7
        draw.line((cx - r // i, line, cx + r // i, line), fill="#ffdd92", width=max(1, r // 10))
    return image


def part(kind, text=None, *, target=None, thumb=None, media=None, animated=False):
    return dict(kind=kind, text=text, target=target, thumb=thumb, media=media, animated=animated)


def build_release(root, edition):
    revision, clip = token_hex(16), token_hex(16)
    folder = root / "releases" / revision
    (folder / "clips").mkdir(parents=True)
    (folder / "media").mkdir()
    media = {}

    def picture(image, *frames):
        asset = token_hex(16)
        path = folder / "media" / asset
        if frames:
            image.save(path, "GIF", save_all=True, append_images=frames, duration=400, loop=0)
            media[asset] = "image/gif"
        else:
            image.save(path, "PNG")
            media[asset] = "image/png"
        return MEDIA + asset

    def photo(image, *frames):
        thumb = image.copy()
        thumb.thumbnail((240, 240))
        return part("image", thumb=picture(thumb), media=picture(image, *frames), animated=bool(frames))

    wide = photo(sunset(1280, 720, 0.3 if edition == "a" else 0.7))
    tall = photo(sunset(600, 1080, 0.5))
    gif = photo(*(sunset(400, 240, x) for x in (0.2, 0.4, 0.6, 0.8)))
    avatars = [picture(sunset(64, 64, x)) for x in (0.25, 0.75)] + [None]
    authors = {uid: token_hex(16) for uid in SPEAKERS}
    zone = timezone(timedelta(hours=8))
    start = datetime(2026, 12, 20, 16, 30, tzinfo=zone)
    messages = []

    def say(who, *parts, gap=False):
        when = start + timedelta(seconds=30 * len(messages))
        msg_id = token_hex(16)
        uid = SPEAKERS[who]
        messages.append(dict(id=msg_id, ms=int(when.timestamp() * 1000), nickname=NAMES[uid],
                             author=authors[uid], avatar=avatars[who], break_before=gap, parts=list(parts)))
        return msg_id

    first = say(1, part("text", f"海边的落日 {edition.upper()}，你们看见了吗？"))
    say(0, part("at", "@小舟"), part("text", " 赶上了！"), part("face", "[微笑]"))
    say(1, part("text", "先看横幅。"), wide)
    movie = say(0, part("text", "太阳在动呢。"), gif)
    say(2, part("text", "这是竖着拍的。"), tall)
    say(1, part("missing"))
    say(2, part("text", "潮水沿着礁石退回海里，灯塔的影子越拉越长。海鸟绕着小船低低飞过，浪花在岸边写了一行又一行的诗。\n" * 8), gap=True)
    reply = say(0, part("reply", target=first), part("text", "看见啦，天边还有一艘小船。"))
    say(1, part("text", "明天再来看日出吧！"))
    write_json(folder / "clips" / (clip + ".json"), dict(revision=revision, id=clip,
               highlights=[movie, reply], messages=messages))
    cutoff = datetime(2026, 12, 29, 17, 26, 34, tzinfo=zone)
    cutoff_ms = int(cutoff.timestamp() * 1000)
    days = []
    for n in range(59):
        day = cutoff.date() - timedelta(days=58 - n)
        selected = day == start.date()
        links = [dict(id=clip, label="海边的落日 " + edition.upper())] if selected else []
        days.append(dict(day=day.isoformat(), partial=day == cutoff.date(), has_gap=selected,
                         messages=len(messages) if selected else 10 + n % 17 + (edition == "b"),
                         speakers=3 if selected else 1 + n % 3, clips=links))
    write_json(folder / "stats.json", dict(revision=revision, cutoff_ms=cutoff_ms, items=days))
    files = {p.relative_to(folder).as_posix(): digest(p) for p in folder.rglob("*") if p.is_file()}
    manifest = folder / "manifest.json"
    write_json(manifest, dict(format=2, year=2026, group_id=GROUP, revision=revision, review=1,
                              cutoff_ms=cutoff_ms, files=files, clips={clip: list(media)}, media=media))
    release = dict(active=revision, manifest_sha256=digest(manifest), authors=authors)
    return release, wide["media"]


class Fixture:
    def __init__(self, root):
        self.root = root
        self.releases = {}
        self.originals = []
        for edition in ("a", "b"):
            self.releases[edition], original = build_release(root, edition)
            self.originals.append(original)
        self.edition = "a"
        self.serial = 0
        self.suspended = self.fault = False
        self.apply("a")

    def apply(self, command):
        if command in self.releases:
            self.edition = command
        elif command in ("suspend", "restore"):
            self.suspended = command == "suspend"
        elif command in ("fault", "recover"):
            self.fault = command == "fault"
        else:
            raise ValueError("Unknown command: " + command)
        self.serial += 1
        release = dict(active=None, manifest_sha256=None, authors={}) if self.suspended else self.releases[self.edition]
        gate = dict(year=2026, group_id=GROUP, serial=self.serial, min_review=1, pending=None, **release)
        tmp = self.root / "gate.tmp"
        write_json(tmp, {} if self.fault else gate)
        tmp.replace(self.root / "gate.json")


class FixtureServer(ThreadingHTTPServer):
    fixture: Fixture
    nonce: str
    avatar: bytes
    config_hash: str


class OneBot(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass

    def respond(self, payload, mime="application/json"):
        if mime == "application/json":
            payload = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        server = cast(FixtureServer, self.server)
        if self.path == "/avatar.png":
            self.respond(server.avatar, "image/png")
        elif self.path == "/fixture/" + server.nonce:
            self.respond(dict(work=str(server.fixture.root.parent), config=server.config_hash,
                              originals=server.fixture.originals))
        else:
            self.send_error(404)

    def do_POST(self):
        server = cast(FixtureServer, self.server)
        if self.headers.get("Authorization") != "Bearer " + server.nonce:
            self.send_error(403)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        action = self.path.strip("/") or body.get("action")
        params = body.get("params", body)
        user = str(params.get("user_id"))
        if action == "get_stranger_info" and user in NAMES:
            data = dict(user_id=int(user), nickname=NAMES[user])
        elif action == "get_qq_avatar" and user in NAMES:
            data = dict(url=f"http://{HOST}:{server.server_port}/avatar.png")
        else:
            self.send_error(404)
            return
        self.respond(dict(status="ok", retcode=0, data=data))


def prepare(work: Path, server: FixtureServer):
    server.fixture = Fixture(work / "yearbook")
    avatar = BytesIO()
    sunset(64, 64, 0.5).save(avatar, "PNG")
    server.avatar = avatar.getvalue()
    server.nonce = token_hex(16)
    (work / "donate").mkdir()
    config_path = write_config(
        str(work), paths={"yearbook": str(work / "yearbook"), "donate": str(work / "donate")},
        bot=dict(edition="community", qq=BOT, super_users=[int(OTHER)], default_group=None, ws_url="ws://127.0.0.1:1"),
        onebot=dict(http_url=f"http://{HOST}:{server.server_port}", token=server.nonce),
        yearbook=dict(group_id=GROUP), webapp=dict(host=HOST, port=PORT), panel=dict(host=HOST),
        auth=dict(salt=token_hex(32)), weekly=dict(web_base_url=SITE, notify=False), live=dict(flv_url=SITE),
    )
    os.environ["BOTERO_CONFIG"] = config_path
    from core import config
    from core.auth import make_login_key
    from core.database_manager import init_schema

    if config.CONFIG_PATH != Path(config_path):
        raise RuntimeError("Run the fixture in a fresh process")
    with closing(sqlite3.connect(config.DB_PATH)) as db:
        init_schema(db, db.cursor())
        db.commit()
    server.config_hash = digest(config.CONFIG_PATH)
    write_json(work / "fixture.json", dict(port=server.server_port, nonce=server.nonce))
    for name, uid in (("login", AUTHOR), ("other", OTHER), ("reader", READER)):
        (work / f"{name}.key").write_text(make_login_key(uid), encoding="ascii")
    print(f"BOTERO_CONFIG={config_path}\n{SITE}/yearbook/2026  login.key ({AUTHOR}) / other.key ({OTHER}) / "
          f"reader.key ({READER})\ncontrol.txt: {COMMANDS}", flush=True)


def run(work):
    with FixtureServer((HOST, 0), OneBot) as server:
        prepare(work, server)
        server.timeout = 0.15
        control = work / "control.txt"
        while True:
            server.handle_request()
            if not control.is_file() or control.is_symlink():
                continue
            try:
                raw = control.read_bytes()
                command = raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else "utf-8-sig").strip().lower()
                if not command:
                    continue
                if command == "stop":
                    control.unlink()
                    return
                server.fixture.apply(command)
                control.unlink()
                print("Applied:", command, flush=True)
            except PermissionError:
                # Windows 写命令或读取 gate 时可能短暂锁文件，下轮重试。
                continue
            except ValueError as exc:
                print(exc, COMMANDS, flush=True)
                control.unlink()


def live_originals(config_path):
    # 在导入 core 之前，先经本次夹具的回环端口核对配置，不能把普通配置当作演练实例。
    marker = config_path.with_name("fixture.json")
    if config_path.name != "config.yaml" or not marker.is_file() or marker.is_symlink() or config_path.is_symlink():
        raise ValueError("Not a fixture")
    info = json.loads(marker.read_bytes())
    with closing(HTTPConnection(HOST, int(info["port"]), timeout=2)) as http:
        http.request("GET", "/fixture/" + info["nonce"])
        response = http.getresponse()
        if response.status != 200:
            raise ValueError("Not a live fixture")
        live = json.loads(response.read())
    if Path(live["work"]) != config_path.parent.resolve() or live["config"] != digest(config_path):
        raise ValueError("Fixture config changed")
    return live["originals"]


def fail_first_original(app, originals):
    armed = True

    async def wrapper(scope, receive, send):
        nonlocal armed
        if armed and scope["type"] == "http" and scope["method"] == "GET" and scope["path"] in originals:
            armed = False
            headers = [(k, v) for k, v in scope["headers"] if k.lower() not in (b"cookie", b"authorization")]
            scope = dict(scope, headers=headers)
        await app(scope, receive, send)

    return wrapper


def serve():
    try:
        originals = live_originals(Path(os.environ["BOTERO_CONFIG"]))
    except (KeyError, OSError, ValueError, TypeError) as exc:
        raise SystemExit("serve requires BOTERO_CONFIG from a running yearbook_fixture.py") from exc
    import uvicorn
    from webapp.__main__ import yearbook_preview_app

    app = yearbook_preview_app(HOST, PORT)
    uvicorn.run(fail_first_original(app, originals), host=HOST, port=PORT,
                proxy_headers=False, workers=1, access_log=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["serve"], nargs="?")
    parser.add_argument("--dir", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    if args.mode:
        if args.dir:
            parser.error("serve uses BOTERO_CONFIG, not --dir")
        serve()
    elif args.dir:
        work = args.dir.resolve()
        if work.is_relative_to(ROOT):
            parser.error("use a fresh temporary directory outside the repository")
        work.mkdir(mode=0o700, parents=True)
        run(work)
    else:
        with tempfile.TemporaryDirectory(prefix="yearbook-v05-") as tmp:
            run(Path(tmp).resolve())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
