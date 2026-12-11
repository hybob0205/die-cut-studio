"""Editable subject mask and upright type for imported photo orders."""
import math
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

FONT_ROOT=Path(__file__).resolve().parents[1]/'fonts'
FONTS={'Lato':FONT_ROOT/'Lato-Regular.ttf'}


def schema():
    fraction={'type':'number','minimum':0,'maximum':1}
    return {'type':'object','additionalProperties':False,'properties':{
        'polygon':{'type':'array','minItems':3,'maxItems':128,'items':{'type':'array','items':fraction,'minItems':2,'maxItems':2}},
        'lettering':{'type':'object','additionalProperties':False,'required':['text','font','color','x','y','size'],'properties':{
            'text':{'type':'string','maxLength':160},'font':{'type':'string','enum':list(FONTS)},'color':{'type':'string','pattern':'^#[0-9a-fA-F]{6}$'},
            'x':fraction,'y':fraction,'size':{'type':'number','minimum':.02,'maximum':.65}}}}}


def validate_order(order,art,ids,args,front_cutout=None):
    if order['blocked']:raise ValueError('此订单需核对模板：'+'；'.join(order['blocked']))
    if not order['defaults']['edge'] and 'long_edge_mm' not in args and 'long_edge' not in args.get('dimensions',{}):raise ValueError('订单未能确定成品尺寸，请明确设置最长边。')
    if not order['defaults']['sides'] and 'sides' not in args:raise ValueError('订单未能确定印刷面，请选择单面或双面。')
    if ids[0]!=order['photos'][0]['asset']['id']:raise ValueError('正面必须使用这笔订单的买家原图；不能用结账预览代替。')
    if any(a['asset']['id'] in ids for a in order['previews']):raise ValueError('结账预览仅供核对，不能作为印刷图。')
    if order['defaults']['faceOnly'] and not art.get('polygon') and (front_cutout or {}).get('scope')!='head':raise ValueError('买家选择仅头部，请圈出头部或采用已核对的 GPT 头部抠图。')
    if order['texts'] and order['texts'][0]['value'].strip() and not (art.get('lettering') or {}).get('text','').strip():raise ValueError('订单有买家印字，请填写文字并确认可用字体。')
    for field in ('x','y','size'):
        if field in art.get('lettering',{}) and not math.isfinite(art['lettering'][field]):raise ValueError('文字位置与字号须为有限数值。')


def mask_subject(image,points):
    if not points:return image
    if not isinstance(points,list) or not 3<=len(points)<=128 or any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in p) for p in points):raise ValueError('轮廓选区无效。')
    w,h=image.size;mask=Image.new('L',(w,h));ImageDraw.Draw(mask).polygon([(round(x*(w-1)),round(y*(h-1))) for x,y in points],fill=255)
    result=image.convert('RGBA');result.putalpha(ImageChops.multiply(result.getchannel('A'),mask));return result


def add_type(face,box,spec,reverse_position=False):
    if not spec:return
    if not isinstance(spec,dict) or set(spec)!={'text','font','color','x','y','size'} or not isinstance(spec['text'],str) or len(spec['text'])>160 or not isinstance(spec['font'],str) or not isinstance(spec['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',spec['color']):raise ValueError('印字参数无效。')
    if not spec['text']:return
    if any(ord(c)<32 for c in spec['text']):raise ValueError('当前支持单行印字，不支持换行或控制字符。')
    name=spec.get('font','Lato');font_path=FONT_ROOT/(name+'.ttf')
    if not name.replace('-','').replace('_','').isalnum() or not font_path.is_file():raise ValueError('字体不存在，请在 fonts 目录添加 TTF 字体。')
    if any(type(spec.get(k)) not in (int,float) or not math.isfinite(spec[k]) for k in ('x','y','size')) or not 0<=spec['x']<=1 or not 0<=spec['y']<=1 or not .02<=spec['size']<=.65:raise ValueError('文字位置或字号无效。')
    x,y,w,h=box;font=ImageFont.truetype(str(font_path),max(1,round(min(w,h)*spec['size'])))
    # Pillow renders unsupported code points as .notdef; never silently print tofu.
    missing=bytes(font.getmask(chr(0x10ffff)))
    if any(bytes(font.getmask(c))==missing for c in set(spec['text']) if not c.isspace()):raise ValueError('当前字体缺少部分字符，请核对文字或更换字体。')
    left,top,right,bottom=font.getbbox(spec['text']);tw=right-left;th=bottom-top
    cx=round(x+w*spec['x']);cy=round(y+h*spec['y']);cx=face.width-1-cx if reverse_position else cx
    a=cx-tw//2;b=cy-th//2
    if min(a,b)<0 or a+tw>face.width or b+th>face.height:raise ValueError('印字超出成品边界，请移动文字或缩小字号。')
    ink=Image.new('L',(max(1,tw),max(1,th)));ImageDraw.Draw(ink).text((-left,-top),spec['text'],font=font,fill=255)
    area=face.getchannel('A').crop((a,b,a+ink.width,b+ink.height))
    if ImageChops.subtract(ink,area).getextrema()[1]>16:raise ValueError('印字超出成品轮廓，请移动文字或缩小字号。')
    face.paste(spec['color'],(a,b,a+ink.width,b+ink.height),ink)
