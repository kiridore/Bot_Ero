"""仅供本机复核当前批次的邻近隔离行；不生成素材，也不授予用途。"""
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from scripts.prepare_yearbook import HASH, asset_key, check_entry, checked
from scripts.yearbook.media import inspect_image


class EvidenceMedia:
    def __init__(self, plan: Path, audit: dict):
        self.plan, self.audit = plan, audit
        self._cache = None

    def _paths(self, config, key, data):
        location = data.get("localPath")
        if location:
            match = re.fullmatch(r"(images|files)/([^/:]+)", location.replace("\\", "/"), re.I)
            if not match or not match[2].lower().startswith(key):
                raise ValueError("导出图片路径或标识不符")
            source = self.plan.parent / Path(config["source"]).expanduser()
            yield source / "resources" / match[1].lower() / match[2]

        # 只索引文件名，避免逐条复核时反复扫描整个缓存；读取时重新验路径及字节。
        if self._cache is None:
            cache = self.plan.parent / Path(config["qq_cache"]).expanduser()
            files = defaultdict(list)
            for folder in ("Pic", "Emoji/emoji-recv", "Emoji/personal_emoji"):
                root = checked(cache / folder)
                for base in [root] if folder == "Emoji/personal_emoji" else root.glob("*"):
                    for kind in ("Ori", "Thumb"):
                        for path in checked(base / kind).glob("*"):
                            if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".suf"}:
                                files[path.name[:32].lower()].append(path)
            self._cache = files
        yield from self._cache.get(key, ())
        alias = HASH.search(data.get("filename", "").lower())
        if alias and alias[0] != key:
            yield from self._cache.get(alias[0], ())

    def find(self, row: dict, element: dict) -> Path | None:
        # clean 在全量媒体关联闭包及 normalize 硬排除后才给出 nearby_review。
        # 调用方已核实该行证据；只能返回该元素原件，不能换成其他摘要的副本或预览。
        try:
            if (self.audit.get("verified") is not True or element.get("type") != "image"
                    or element not in row["content"]["elements"]):
                return None
            plan = checked(self.plan).read_bytes()
            if hashlib.sha256(plan).hexdigest() != self.audit["input_sha256"]:
                return None
            key, data = asset_key(element), element["data"]
            size, width, height = data["size"], data["width"], data["height"]
            if not all(type(n) is int and n > 0 for n in (size, width, height)):
                return None
            for path in self._paths(json.loads(plan), key, data):
                path = checked(path)
                if not path.is_file():
                    continue
                stamp = check_entry(path)
                if stamp[0] != size:
                    continue
                raw = path.read_bytes()
                if len(raw) != size or hashlib.md5(raw).hexdigest() != key:
                    continue
                meta = inspect_image(raw)
                if (meta["width"], meta["height"]) == (width, height) and check_entry(checked(path)) == stamp:
                    return path
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            return None
        return None
