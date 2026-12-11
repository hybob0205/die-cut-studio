import hashlib
import io
from PIL import Image, ImageCms, ImageOps

def _read(path):
    raw=path.read_bytes()
    with Image.open(io.BytesIO(raw)) as opened:
        image=ImageOps.exif_transpose(opened).copy()
    return image, {'sha256':hashlib.sha256(raw).hexdigest()}

def _srgb(image):
    profile=image.info.get('icc_profile')
    alpha=image.convert('RGBA').getchannel('A')
    if profile:
        try:
            color=ImageCms.profileToProfile(image.convert('RGB') if image.mode not in ('RGB','CMYK','LAB') else image,ImageCms.ImageCmsProfile(io.BytesIO(profile)),ImageCms.createProfile('sRGB'),outputMode='RGB')
        except (OSError,ValueError,ImageCms.PyCMSError):
            raise ValueError('源图 ICC 配置不可转换，请先核对色彩配置。') from None
    elif image.mode in ('CMYK','LAB'):
        raise ValueError('源图缺少可用 ICC 配置，不能可靠转换为 RGB。')
    else:color=image.convert('RGB')
    color.putalpha(alpha);color.info.clear();return color
