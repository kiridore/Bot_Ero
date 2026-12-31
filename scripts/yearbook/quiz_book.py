"""从候选所依赖的图片重建用于核对的题图。"""
from io import BytesIO

from PIL import Image, ImageOps, ImageStat


def picture(raw, region=''):
    # 重建静态像素，裁切在缩放前完成；不带原尺寸、文件名、调色板注释或其他帧。
    with Image.open(BytesIO(raw)) as src:
        image = ImageOps.exif_transpose(src).convert('RGBA')
    if region:
        w, h = image.size
        side = min(w, h) // 2
        if side < 48:
            return b''
        # 四个选项等尺寸，不让长宽比直接配对。
        image = image.crop((0, 0, side, side) if region == 'left' else (w-side, h-side, w, h))
        image = image.resize((48, 48), Image.Resampling.LANCZOS)
    image.thumbnail((160, 160), Image.Resampling.LANCZOS)
    flat = Image.new('RGB', image.size, '#fffdf4')
    flat.paste(image, mask=image.getchannel('A'))
    if region and max(high-low for low, high in ImageStat.Stat(flat).extrema) < 30:
        return b''
    out = BytesIO()
    flat.quantize(colors=256).save(out, 'PNG')
    return out.getvalue()
