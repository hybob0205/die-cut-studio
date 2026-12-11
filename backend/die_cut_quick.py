"""Fast per-file outline exports; names and encodings match the uploaded files."""
import io
import zipfile
import tempfile
from pathlib import PurePath

from jsonschema import Draft7Validator
from PIL import Image, ImageCms, ImageOps

from .delivery_workflows import _read, _srgb
from .die_cut import render

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['image'], 'properties': {
    'image': {'type': 'string', 'pattern': '^[a-f0-9]{32}$'},
    **{k: {'type': 'integer', 'minimum': lo, 'maximum': hi, 'default': default} for k, lo, hi, default in [
        ('dpi', 150, 300, 150), ('border', 0, 400, 200), ('stroke', 0, 20, 6),
        ('margin', 0, 500, 50), ('smooth', 0, 100, 6), ('gap', 0, 500, 102), ('tab_width', 1, 1000, 570), ('tab_height', 1, 500, 190)]},
    'inches': {'type': 'number', 'minimum': 4, 'maximum': 16, 'default': 10},
    'tab_enabled': {'type': 'boolean', 'default': True},
    'sides': {'type': 'string', 'enum': ['single', 'blank', 'mirror'], 'default': 'blank'},
    'background': {'type': 'string', 'enum': ['white', 'alpha'], 'default': 'white'},
}}


def white_background(image):
    """Remove a nearly uniform background connected to the image boundary."""
    import cv2
    import numpy as np
    rgba = np.array(image.convert('RGBA'))
    if rgba[:, :, 3].min() < 255:
        return image
    h, w = rgba.shape[:2]
    n = max(1, min(12, h // 20, w // 20))
    rgb = rgba[:, :, :3]
    samples = np.concatenate([rgb[:n, :n].reshape(-1, 3), rgb[:n, -n:].reshape(-1, 3),
                              rgb[-n:, :n].reshape(-1, 3), rgb[-n:, -n:].reshape(-1, 3)])
    color = np.median(samples, axis=0).astype('uint8')
    low = np.maximum(color.astype('int16') - 20, 0).astype('uint8')
    high = np.minimum(color.astype('int16') + 20, 255).astype('uint8')
    matches = cv2.inRange(rgb, low, high)
    edge = np.concatenate([matches[0], matches[-1], matches[:, 0], matches[:, -1]])
    # Reject photographs with varied edges instead of silently cutting out the wrong area.
    if np.mean(edge != 0) < .75 or np.mean(cv2.inRange(samples.reshape(-1, 1, 3), low, high) != 0) < .75:
        raise ValueError('图片边缘不是近似纯色背景，请先抠图后上传透明 PNG。')
    padded = np.pad((matches != 0).astype('uint8'), 1, constant_values=1)
    cv2.floodFill(padded, None, (0, 0), 2)
    exterior = padded[1:-1, 1:-1] == 2
    rgba[exterior, 3] = 0
    return Image.fromarray(rgba)


def execute(store, user, body):
    error = next(Draft7Validator(SCHEMA).iter_errors(body), None)
    if error:
        raise ValueError('快速描边参数错误：' + error.message[:160])
    opts = {k: v['default'] for k, v in SCHEMA['properties'].items() if 'default' in v}
    opts.update(body)
    asset = store.asset(user, opts['image'])
    name = asset['name']
    suffix = PurePath(name).suffix.lower()
    formats = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}
    if suffix not in formats or '/' in name or '\\' in name:
        raise ValueError('文件名须保留 PNG、JPG、JPEG 或 WebP 扩展名，且不能含路径。')
    image = _srgb(_read(store.files / asset['id'])[0])
    auto_background = opts['background'] == 'white' and image.getchannel('A').getextrema()[0] == 255
    if opts['background'] == 'white':
        image = white_background(image)
    elif image.getchannel('A').getextrema()[0] == 255:
        raise ValueError('图片没有透明背景，请选择自动去除纯色背景或上传透明 PNG。')
    pixels = {k: opts[k] for k in ('border', 'stroke', 'tab_width', 'tab_height')}
    if not opts['tab_enabled']:
        pixels.update(tab_width=0, tab_height=0)
    outputs, report = render([image], {'dpi': opts['dpi'], 'sides': opts['sides'], 'gap_mm': 0, 'smooth_mm': 0,
        'dimensions': {'long_edge': {'value': opts['inches'], 'unit': 'in'},
                       **{k: {'value': v, 'unit': 'px'} for k, v in pixels.items()}}}, tab_visible_height=True, subject_edge=True, smooth_radius=opts['smooth'])
    if auto_background:
        report['warnings'].append('已自动去除边缘近似纯色背景，请检查轮廓；背景相近的主体细节或阴影可能受影响。')
    proof = outputs[1][1]
    if opts['sides'] == 'single':
        proof = proof.crop(proof.getchannel('A').getbbox())
    else:
        # The renderer adds protection around each face. Remove it before
        # measuring the gap so it describes the visible outline edges.
        half = proof.width // 2
        front = proof.crop((0, 0, half, proof.height))
        back = proof.crop((half, 0, proof.width, proof.height))
        front = front.crop(front.getchannel('A').getbbox())
        back = back.crop(back.getchannel('A').getbbox())
        if (front.width + back.width + opts['gap'] + 2 * opts['margin']) * (max(front.height, back.height) + 2 * opts['margin']) > 32_000_000:
            raise ValueError('拼版超过像素限制，请降低尺寸、DPI 或间距。')
        proof = Image.new('RGBA', (front.width + opts['gap'] + back.width, max(front.height, back.height)))
        proof.alpha_composite(front, (0, 0))
        proof.alpha_composite(back, (front.width + opts['gap'], 0))
    proof = ImageOps.expand(proof, border=opts['margin'], fill=(0, 0, 0, 0))
    if formats[suffix] == 'JPEG':
        flattened = Image.new('RGB', proof.size, 'white')
        flattened.paste(proof, mask=proof.getchannel('A'))
        proof = flattened
    raw = io.BytesIO()
    options = {'quality': 100, 'subsampling': 0} if formats[suffix] == 'JPEG' else {'lossless': True} if formats[suffix] == 'WEBP' else {}
    proof.save(raw, formats[suffix], dpi=(opts['dpi'],) * 2,
        icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes(), **options)
    with store.lock:
        output = store.save_asset(user['id'], name, raw.getvalue(), 'output', origin='image_conversion_tool')
    return {'output': output, 'cutPixels': report['cutPixels'], 'warnings': report['warnings']}


def bundle(store, user, body):
    ids = body.get('images') if isinstance(body, dict) else None
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(not isinstance(v, str) for v in ids):
        raise ValueError('每批请选择 1–100 张结果。')
    assets = [store.asset(user, key) for key in ids]
    names = [a['name'] for a in assets]
    if len(set(names)) != len(names):
        raise ValueError('同批存在重名文件，请分批下载，避免覆盖订单。')
    if any('/' in n or '\\' in n or n in ('.', '..') for n in names):
        raise ValueError('文件名不能含路径。')
    stream = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for asset in assets:
                archive.write(store.files / asset['id'], asset['name'])
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise
