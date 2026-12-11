"""
图片上传安全边界校验（格式解码、像素上限与 8MB 体积限制）
"""
import base64,binascii,io,re
from PIL import Image,ImageOps
MAX_IMAGE_BYTES=8*1024*1024

def inspect_upload(item):
    name = str(item.get("name", "素材"))[:180]
    match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\s]+)", str(item.get("data", "")))
    if not match:
        raise ValueError(f"{name}：请选择 PNG、JPEG 或静态 WebP 图片。")
    try:
        raw = base64.b64decode(match[2], validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError(f"{name}：图片内容无效。") from error
    return {**inspect_image_bytes(raw, match[1], name), "data": item["data"]}


def inspect_image_bytes(raw, mime, name):
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(f"{name}：单张图片请控制在 8 MB 以内。")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 25_000_000 or getattr(image, "n_frames", 1) != 1:
                raise ValueError("请选择不超过 2500 万像素的静态图片。")
            expected_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(image.format)
            if expected_mime != mime or not expected_mime:
                raise ValueError("图片文件类型与内容不一致。")
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            width, height = ImageOps.exif_transpose(image).size
    except Exception as error:
        raise ValueError(f"{name}：{error}") from error
    return {"name": name, "raw": raw, "mime": mime, "width": width, "height": height}

