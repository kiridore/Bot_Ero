"""同源导出身份；不从群昵称、头像相似度或最近登录资料推断账号。"""
import base64
import hashlib
import json
import re
from pathlib import Path

from scripts.yearbook.media import inspect_image


def _accounts(pairs):
    entries = dict(pairs)
    if len(entries) != len(pairs):
        raise ValueError("头像索引账号重复")
    return entries


def read_avatars(data: bytes | None, excluded: str, forbidden: set) -> tuple[dict, int]:
    images = json.loads(data, object_pairs_hook=_accounts) if data is not None else {}
    if not isinstance(images, dict) or any(not k.isascii() or not k.isdigit() for k in images):
        raise ValueError("头像索引必须以账号为键")
    result = {}
    mismatched = 0
    for account, value in images.items():
        match = re.fullmatch(r"data:image/(jpeg|png);base64,(.+)", value) if isinstance(value, str) else None
        if not match:
            raise ValueError("头像声明格式不合法")
        raw = base64.b64decode(match[2], validate=True)
        meta = inspect_image(raw)
        if meta["format"] not in ("png", "jpeg") or meta["frames"] != 1:
            raise ValueError("头像实际格式不合法")
        mismatched += meta["format"] != match[1]
        digest = hashlib.md5(raw).hexdigest()
        if account == excluded:
            forbidden.add(digest)
        else:
            result[account] = (digest, f"avatars/{meta['sha256']}.{meta['format']}", raw)
    return result, mismatched


def write_identity(output: Path, senders: list, accounts: dict, names: dict, excluded: str,
                   images: dict, forbidden: set) -> None:
    people = {}
    for sender in senders:
        uid = sender["uid"]
        account = accounts[uid]
        if sender.get("uin", account) != account:
            raise ValueError("清单账号与导出身份冲突")
        if uid == excluded:
            continue
        nickname = sender.get("name") or names.get(uid)
        if not isinstance(nickname, str) or not nickname.strip():
            raise ValueError("缺少可核实的导出昵称")
        path = None
        if account in images and images[account][0] not in forbidden:
            _, path, raw = images[account]
            (output / "avatars").mkdir(exist_ok=True)
            (output / path).write_bytes(raw)
        people[account] = {"nickname": nickname, "avatar": path}
    (output / "identity.json").write_text(json.dumps(people, ensure_ascii=False) + "\n", encoding="utf-8")
