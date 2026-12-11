"""Standalone batch mode accepts already prepared artwork, without lettering."""
def mask_subject(image, points):
    if points:
        raise ValueError('批量描边不支持多边形选区。')
    return image

def add_type(face, box, spec, reverse_position=False):
    raise ValueError('批量描边不支持添加文字。')
