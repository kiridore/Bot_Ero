"""一键安装 2026 R1：所有社区登录用户可通过直链阅读，不显示首页入口。"""
import argparse
import hashlib
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from core import config
from scripts.manage_yearbook import Refused, _require, deploy_direct
from webapp.yearbook.preview import validate_root
from webapp.yearbook.release import checked_path

PACKAGE = "yearbook-2026-r1.tar.gz"
# 制作机独立回执，不从上传目录读取或自动更新。
PACKAGE_SHA256 = "570f4cff6054785afdf252fb1dc1e3e69dc600f0717c29021d402b4293d77245"
TRANSFER_SHA256 = "087c76c2ed1ff9e2e0cf5a86b2e611007edf14a26095edc1c15505ebf982327e"


def _unpack(package: Path, source: Path):
    info = checked_path(package)
    # 对私有副本验摘要再解包，上传中的文件被替换也不会解出未核验的字节。
    with package.open("rb") as upload, tempfile.TemporaryFile(dir=source.parent) as frozen:
        _require(os.path.samestat(info, os.fstat(upload.fileno())), "上传文件已变化")
        digest = hashlib.sha256()
        while chunk := upload.read(1024 * 1024):
            _require(upload.tell() <= 512 * 1024 * 1024, "文件过大，不是 R1 原包")
            digest.update(chunk)
            frozen.write(chunk)
        _require(digest.hexdigest() == PACKAGE_SHA256, "不是完整的 R1 原包，请重新上传，勿解压或重新打包")
        frozen.seek(0)
        with tarfile.open(fileobj=frozen, mode="r:gz") as archive:
            for item in archive:
                name = item.name
                _require(item.isfile() and re.fullmatch(r"transfer\.json|release/(?:[\w.-]+/)*[\w.-]+", name, re.ASCII)
                         and not {".", ".."}.intersection(name.split("/")), "压缩包含非法路径或文件类型")
                out = source / name
                _require(not out.exists(), "压缩包内文件重复")
                out.parent.mkdir(parents=True, exist_ok=True)
                stream = archive.extractfile(item)
                if stream is None:
                    raise Refused("压缩包内容不完整")
                with stream, out.open("xb") as dest:
                    shutil.copyfileobj(stream, dest)


def deploy() -> dict:
    _require(config.YEARBOOK_DIRECT_ALLOWED and not config.YEARBOOK_ONLINE,
             "请确认 yearbook 配置有效且未启用首页入口（online: false）")
    inbox = config.YEARBOOK_INBOX
    uploads = [d / PACKAGE for d in (inbox.parent, inbox) if os.path.lexists(d / PACKAGE)]
    _require(uploads, f"请先上传 {PACKAGE} 到 {inbox.parent}")
    _require(len(uploads) == 1, "数据目录和 yearbook 子目录均有压缩包，请只保留一份")
    package = uploads[0]
    root = config.YEARBOOK_ROOT
    try:
        validate_root(package)
        inbox.mkdir(mode=0o700, exist_ok=True)
        validate_root(inbox)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        validate_root(root)
    except (OSError, ValueError):
        raise Refused("请核对私有目录权限、链接和静态资源路径，不能使用公开目录") from None
    with tempfile.TemporaryDirectory(dir=inbox) as tmp:
        source = Path(tmp)
        _unpack(package, source)
        return deploy_direct(root, source, TRANSFER_SHA256)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print("正在核验 R1。成功后所有社区登录用户均可通过直链阅读，首页不显示入口。", flush=True)
    try:
        deploy()
    except Refused as exc:
        parser.exit(1, f"{exc}\n")
    except (OSError, EOFError, tarfile.TarError, sqlite3.Error, ValueError, KeyError, TypeError,
            RecursionError, HTTPException):
        parser.exit(1, "部署未完成，请核对空间、权限、内容包与 manage_yearbook.py status；不要手改控制记录。\n")
    print("R1 已核验并启用。所有社区登录用户可直达 /yearbook/2026，首页无入口。")
    print("如刚更新了程序，请重启 botero-web 使新版代码生效。")


if __name__ == "__main__":
    main()
