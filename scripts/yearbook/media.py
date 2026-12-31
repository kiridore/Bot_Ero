"""私有年鉴图片：仅核验本轮已匹配的字节，感知特征只供人工比较。"""
import hashlib
import io
import re
import stat
import struct
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image


# 恢复和生成事实分两步读文件；只复用相同 SHA-256 的解码结果，不缓存原图。
_checked = {}


def _gif_complete(raw: bytes) -> bool:
    # 结束符只能出现在块边界。导出的 GIF 后可能有附加数据，压缩流里也可能出现分号。
    def palette(flags):
        return (6 << (flags & 7)) if flags & 128 else 0

    if len(raw) < 13:
        return False
    pos = 13 + palette(raw[10])
    while pos < len(raw):
        if raw[pos] == 0x3B:
            return True
        if raw[pos] == 0x21:
            pos += 2
        elif raw[pos] == 0x2C and pos + 10 < len(raw):
            pos += 11 + palette(raw[pos + 9])
        else:
            return False
        while pos < len(raw) and raw[pos]:
            pos += 1 + raw[pos]
        pos += 1
    return False


def inspect_image(raw: bytes) -> dict:
    digest = hashlib.sha256(raw).hexdigest()
    if digest in _checked:
        return _checked[digest].copy()
    try:
        with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "GIF", "WEBP", "BMP")) as im:
            fmt = str(im.format).lower()
            if fmt == "gif" and not _gif_complete(raw):
                raise ValueError("动图不完整")
            im.verify()
        with Image.open(io.BytesIO(raw)) as im:
            size = im.size
            frames = getattr(im, "n_frames", 1)
            im.load()
            # 首帧的亮度横向梯度和粗色调，区分同构的不同色块；不据此合并或放行。
            tiny = im.resize((9, 8), Image.Resampling.BILINEAR).convert("RGB")
            gray = tiny.convert("L").tobytes()
            bits = 0
            for i in range(len(gray)):
                if i % 9:
                    bits = (bits << 1) | (gray[i] > gray[i - 1])
            color = bytes(c >> 5 for c in tiny.resize((1, 1)).tobytes())
            for frame in range(1, frames):
                im.seek(frame)
                im.load()
                if im.size != size:
                    raise ValueError("动图画布尺寸变化")
            result = dict(sha256=digest, format=fmt, width=im.width, height=im.height,
                          frames=frames, feature=f"{bits:016x}{color.hex()}")
    except (OSError, EOFError, ValueError, SyntaxError, struct.error, Image.DecompressionBombError) as exc:
        raise ValueError("图片格式或帧损坏") from exc
    if len(_checked) >= 65536:
        _checked.clear()
    _checked[digest] = result
    return result.copy()


def _check_file(run: Path, item: dict) -> dict:
    key, quality, source = item["key"], item["quality"], item.get("source")
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise ValueError("图片标识不合法")
    if quality == "missing":
        if "path" in item or source is not None:
            raise ValueError("缺图不能携带文件")
        return {"frames": 0, "sha256": None, "feature": None}
    if source not in ("export", "qq_cache") or quality not in (
            "original", "cache_copy", "thumbnail", "market_preview"):
        raise ValueError("图片质量或来源不合法")
    if (item["type"] == "market_face") != (quality == "market_preview"):
        raise ValueError("商城预览与图片类型不一致")
    name = item["path"]
    prefix = f"media/{key[:2]}/{key}."
    if name not in {prefix + ext for ext in ("png", "jpeg", "gif", "webp", "bmp")}:
        raise ValueError("图片路径越界或与标识不符")
    path = run
    info = None
    for part in name.split("/"):
        path /= part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("图片路径不能包含链接")
    if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("图片路径不是独立文件")
    raw = path.read_bytes()
    digest = hashlib.md5(raw).hexdigest()
    if len(raw) != item["bytes"] or digest != item["md5"]:
        raise ValueError("图片字节与索引不符")
    if item["type"] == "image" and (digest == key) != (quality == "original"):
        raise ValueError("原件与副本标记不符")
    checked = inspect_image(raw)
    if (checked["width"], checked["height"], checked["format"]) != (
            item["width"], item["height"], path.suffix[1:]):
        raise ValueError("图片尺寸或格式与索引不符")
    return checked


def verify_media(run: Path, index: dict, order: list[str]) -> dict:
    summary = {kind: {field: Counter() for field in ("keys", "uses", "sources")}
               for kind in ("image", "market_face")}
    features = defaultdict(list)
    for key in order:
        item = index[key]
        item.update(_check_file(run, item))
        counts = summary[item["type"]]
        counts["keys"][item["quality"]] += 1
        counts["uses"][item["quality"]] += item["uses"]
        item["similar"] = []
        if item["quality"] != "missing":
            counts["sources"][item["source"]] += 1
            features[item["feature"]].append(key)
    # 同一特征给出前后相邻候选；整组可按 feature 找回，避免大桶两两展开。
    for keys in features.values():
        for left, right in zip(keys, keys[1:]):
            index[left]["similar"].append(right)
            index[right]["similar"].append(left)
    return summary
