"""Deterministic silhouette layout. Physical dimensions describe the cut shape."""
import math
import re
from PIL import Image, ImageOps


def properties():
    result={k:{'type':'number','minimum':lo,'maximum':hi,'default':default} for k,lo,hi,default in [
        ('long_edge_mm',30,1000,406.4),('border_mm',0,80,15),('gap_mm',0,100,10),
        ('stroke_mm',0,5,0.5),('bleed_mm',0,30,0),('tab_width_mm',0,200,40),('tab_height_mm',0,100,15),
        ('smooth_mm',0,10,1),('tab_offset_mm',-200,200,0)]}
    result.update(dpi={'type':'integer','minimum':72,'maximum':300,'default':150},
        sides={'type':'string','enum':['single','mirror','same_photo','blank','custom'],'default':'single'},
        layout={'type':'string','enum':['horizontal','vertical'],'default':'horizontal'},
        tab_anchor={'type':'string','enum':['center','custom'],'default':'center'},
        remove_background={'type':'boolean','default':False},
        stroke_color={'type':'string','pattern':'^#[0-9A-Fa-f]{6}$','default':'#000000'})
    descriptions={
        'long_edge_mm':'单片裁切成品最长边，包含白边和底部预留，不含出血。',
        'border_mm':'主体到裁切线的白边距离。',
        'gap_mm':'双面拼版中两片画布边缘之间的距离，各片已含出血和透明保护边。',
        'stroke_mm':'仅校样的描边宽度；0 关闭，不写入印刷图。',
        'bleed_mm':'裁切轮廓外的白色延伸，不延伸彩图。',
        'tab_anchor':'center 居中或手动偏移；custom 按 tab_point 把矩形接在指定局部轮廓，不跨空隙。背片随刀线镜像。',
        'tab_offset_mm':'仅居中模式使用：相对中心的横向偏移，负数向左、正数向右；背面镜像。',
        'sides':'single 单片；mirror 镜像背面（图内文字反转）；same_photo 同图双面（照片和刀线镜像，独立印字在两面正读）；blank 空白背面；custom 独立背图。',
        'layout':'双片排列方向：horizontal 正面在左、背面在右；vertical 正面在上、背面在下。单片不拼版。',
    }
    for key,description in descriptions.items():result[key]['description']=description
    result['dimensions']={
        'type':'object','additionalProperties':False,'minProperties':1,
        'description':'可混用 mm、cm、in、px 的尺寸。px 按本次 dpi 换算；同一尺寸不要同时传 dimensions 和旧的 _mm 字段。未指定项沿用毫米默认值。',
        'properties':{key[:-3]:{
            'type':'object','additionalProperties':False,'required':['value','unit'],
            'description':spec.get('description',key)+f" 换算后范围 {spec['minimum']} 至 {spec['maximum']} mm。",
            'properties':{'value':{'type':'number'},'unit':{'type':'string','enum':['mm','cm','in','px']}}
        } for key,spec in result.items() if key.endswith('_mm')}
    }
    result['tab_point']={'type':'object','additionalProperties':False,'required':['x','y'],
        'description':'自定义矩形上沿中心相对正面裁切主体（未加矩形、含白边）包围框的位置。左上为 0,0，右下为 1,1。',
        'properties':{axis:{'type':'number','minimum':0,'maximum':1} for axis in ('x','y')}}
    return result


def normalize(args):
    specs=properties()
    opts={k:v['default'] for k,v in specs.items() if 'default' in v}
    opts.update({k:v for k,v in args.items() if k in opts})
    dpi=opts['dpi']
    if isinstance(dpi,bool) or not isinstance(dpi,(int,float)) or not math.isfinite(dpi) or not 72<=dpi<=300 or int(dpi)!=dpi:
        raise ValueError('DPI 须为 72 至 300 的整数。')
    opts['dpi']=int(dpi)
    units={'mm':1,'cm':10,'in':25.4,'px':25.4/dpi}
    dimensions=args.get('dimensions',{})
    if not isinstance(dimensions,dict) or ('dimensions' in args and not dimensions):raise ValueError('dimensions 需要至少一个带 value 和 unit 的尺寸。')
    for name,measure in dimensions.items():
        key=name+'_mm'
        if key not in opts:raise ValueError('未知尺寸：'+name)
        if key in args:raise ValueError('同一尺寸不能同时提供 '+key+' 和 dimensions.'+name+'。')
        if not isinstance(measure,dict) or set(measure)!={'value','unit'}:raise ValueError(name+' 需要 value 和 unit。')
        value=measure['value'];unit=measure['unit']
        if not isinstance(unit,str) or unit not in units:raise ValueError('尺寸单位须为 mm、cm、in 或 px。')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):raise ValueError(name+' 必须为有限数值。')
        opts[key]=value*units[unit]
        # Unit round trips can land one floating point epsilon outside a bound.
        for bound in ('minimum','maximum'):
            limit=specs[key][bound]
            if math.isclose(opts[key],limit,rel_tol=0,abs_tol=1e-9):opts[key]=limit
    for k,value in opts.items():
        v=specs[k]
        if v['type'] in ('integer','number') and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not v['minimum']<=value<=v['maximum']):raise ValueError('参数超出范围：'+k)
        if v['type']=='integer' and int(value)!=value:raise ValueError('参数必须为整数：'+k)
        if v['type']=='boolean' and not isinstance(value,bool):raise ValueError('参数必须为布尔值：'+k)
        if 'enum' in v and value not in v['enum']:
            raise ValueError({'layout':'不支持的排列方向。','tab_anchor':'不支持的底部矩形位置。','sides':'不支持的单双面模式。'}[k])
        if 'pattern' in v and (not isinstance(value,str) or not re.fullmatch(v['pattern'],value)):raise ValueError('描边颜色须为 #RRGGBB。')
        if k.endswith('_mm'):opts[k]=round(value,9)
    if opts['tab_anchor']=='custom':
        point=args.get('tab_point')
        if not isinstance(point,dict) or set(point)!={'x','y'} or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in point.values()):
            raise ValueError('请先在正面轮廓上选择矩形位置；X、Y 坐标须在 0–100% 之间。')
        if opts['tab_offset_mm']:raise ValueError('自定义位置不能同时使用中心偏移。')
        opts['tab_point']={k:float(point[k]) for k in ('x','y')}
    elif 'tab_point' in args:raise ValueError('请先选择自定义矩形位置。')
    return opts


def _expand(mask, distance):
    """Include pixel centers within the requested Euclidean distance."""
    import cv2
    if not distance:
        return mask
    distances = cv2.distanceTransform(255 - mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return (distances <= distance).astype('uint8') * 255


def _close(mask, radius):
    import cv2
    if not radius:
        return mask
    if radius < 16:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)
        return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    # Close with a disk: dilate, then keep points farther than r from background.
    # The workspace includes the radius plus a guard of empty pixels on every side.
    expanded = _expand(mask, radius)
    return (cv2.distanceTransform(expanded, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) > radius).astype('uint8') * 255


def _prepare_front(image,opts,*,subject_edge=False, smooth_radius=None):
    try:import cv2
    except ImportError:raise ValueError('异形印刷需要 OpenCV，请安装 requirements-image-tools.txt 中的图像工具依赖。') from None
    import numpy as np
    ppm=opts['dpi']/25.4
    px=lambda key:round(opts[key]*ppm)
    target=px('long_edge_mm');border=px('border_mm');tabh=px('tab_height_mm');tabw=px('tab_width_mm');bleed=px('bleed_mm')
    if (tabw==0)!=(tabh==0):raise ValueError('底部预留的宽和高须同时为零或同时大于零。')
    if not subject_edge and (target<=2*border+tabh+8 or tabw>target):raise ValueError('留白或底部预留相对成品尺寸过大。')
    if target*target*(2 if opts['sides']!='single' else 1)>24_000_000:raise ValueError('输出过大，请降低 DPI 或成品尺寸。')
    front=image.convert('RGBA');alpha=front.getchannel('A');opaque=alpha.getextrema()[0]==255
    bbox=alpha.point(lambda value:255 if value>16 else 0).getbbox()
    if not bbox:raise ValueError('图片完全透明，没有可处理主体。')
    front=front.crop(bbox)
    silhouette=(np.asarray(front.getchannel('A'))>16).astype('float32')
    # For a locally placed tab only the part below the body consumes height.
    # H <= target and y*H + tabh <= target; widths and tab dimensions stay physical.
    body_height=target-tabh
    if opts['tab_anchor']=='custom' and tabh:
        fy=opts['tab_point']['y'];body_height=min(target,round((target-tabh)/fy)) if fy else target
    scale=target/max(front.size) if subject_edge else min((target-2*border)/front.width,(body_height-2*border)/front.height)
    front=front.resize((max(1,round(front.width*scale)),max(1,round(front.height*scale))),Image.Resampling.LANCZOS)
    # Resize geometry separately from soft image alpha: re-thresholding resampled
    # alpha can shrink a feathered silhouette by many pixels at print scale.
    silhouette=cv2.resize(silhouette,front.size,interpolation=cv2.INTER_NEAREST if scale>=1 else cv2.INTER_AREA)
    radius=px('smooth_mm') if smooth_radius is None else smooth_radius
    guard=max(4,math.ceil(5*ppm/2)+2)
    pad=border+bleed+radius+guard
    w=max(front.width,tabw)+2*pad;h=front.height+tabh+2*pad
    if w*h>32_000_000:raise ValueError('轮廓处理超过像素限制，请降低尺寸或 DPI。')
    mask=np.zeros((h,w),np.uint8);x=(w-front.width)//2;y=pad
    mask[y:y+front.height,x:x+front.width]=(silhouette>0).astype('uint8')*255
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(mask,contours,-1,255,cv2.FILLED)
    mask=_expand(_close(mask,radius),border)
    return mask,front,x,y,scale,opaque,guard


def _tab_support(mask,left,top,tw,th):
    """Rows in the proposed rectangle must touch only one existing solid run."""
    import numpy as np
    region=mask[top:top+th,left:left+tw]>0
    runs=region[:,0].astype(int)+(region[:,1:] & ~region[:,:-1]).sum(axis=1)
    return not np.any(runs>1)


def _place_custom(mask,bounds,point,tabw,tabh):
    import cv2
    bx,by,bw,bh=bounds
    left=bx+math.floor(point['x']*bw-tabw/2+.5);rect_top=by+math.floor(point['y']*bh+.5)
    end=rect_top+tabh;right=left+tabw
    if left<bx or right>bx+bw:raise ValueError('矩形超出主体左右边界，请移回轮廓或减小宽度。')
    originals,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(originals)!=1:raise ValueError('主体有分离区域，请先调整图像或白边，让主体连成一片。')
    cv2.drawContours(mask,originals,-1,255,cv2.FILLED)
    if not mask[rect_top-1,left:right].all():raise ValueError('矩形上沿没有全宽接到主体。请稍向上移动、换一处底边或调小宽度。')
    if mask[end-1:,left:right].any():raise ValueError('矩形下方仍有主体。请向下或向外移动，让下沿完整伸出轮廓。')
    if not _tab_support(mask,left,rect_top,tabw,tabh):raise ValueError('矩形横跨了轮廓缺口。请移到缺口一侧或减小矩形宽度。')
    # A rectangle must not rejoin a second branch and enclose an exterior bay.
    mask[rect_top:end,left:right]=255
    _,tree=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    if (tree[0,:,3]>=0).any():raise ValueError('矩形会封住原有开口。请移到一侧或减小宽度。')
    return left,rect_top


def tab_guide(image,args):
    """Read-only copy of the actual base outline, in production pixel coordinates."""
    import base64,io,cv2
    import numpy as np
    opts=normalize(args);mask,front,x,y,_,_,_=_prepare_front(image,opts)
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)!=1:raise ValueError('主体有分离区域，请先调整图像或白边，让主体连成一片。')
    cv2.drawContours(mask,contours,-1,255,cv2.FILLED)
    bx,by,bw,bh=cv2.boundingRect(mask);ppm=opts['dpi']/25.4
    tw,th=(round(opts[k]*ppm) for k in ('tab_width_mm','tab_height_mm'))
    if not tw or not th:raise ValueError('请先设置大于零的矩形宽度和高度。')
    base=Image.new('RGBA',(bw,bh),'white');base.putalpha(Image.fromarray(mask[by:by+bh,bx:bx+bw]))
    base.alpha_composite(front,(x-bx,y-by));base.thumbnail((640,640),Image.Resampling.LANCZOS)
    stream=io.BytesIO();base.save(stream,'PNG')
    pts=cv2.approxPolyDP(contours[0],.7,True).reshape(-1,2).tolist()
    occupied=mask[by:by+bh,bx:bx+bw][::-1]!=0
    floor=np.where(occupied.any(axis=0),bh-occupied.argmax(axis=0),-1).tolist()
    # Validate the exact placement using the same routine as the final raster and SVG.
    try:_place_custom(mask,(bx,by,bw,bh),opts['tab_point'],tw,th);problem=''
    except ValueError as exc:problem=str(exc)
    return {'width':bw,'height':bh,'rectWidth':tw,'rectHeight':th,'floor':floor,'problem':problem,'outline':[[a-bx,b-by] for a,b in pts],
            'imagePng':base64.b64encode(stream.getvalue()).decode('ascii')}


def render(images, args, *, artwork=None, tab_visible_height=False, subject_edge=False, smooth_radius=None):
    import numpy as np
    opts=normalize(args);mode=opts['sides']
    if len(images)!=(2 if mode=='custom' else 1):raise ValueError('独立背图需要两张图片，其他模式只需一张。')
    from .order_artwork import mask_subject, add_type
    artwork=artwork or {}
    subject=mask_subject(images[0],artwork.get('polygon'))
    mask,front,x,y,scale,opaque,guard=_prepare_front(subject,opts,subject_edge=subject_edge,smooth_radius=smooth_radius)
    import cv2
    # In quick mode the requested tab height is the exposed straight side,
    # rather than the extension below the lowest point of the silhouette.
    if tab_visible_height and not subject_edge and opts['tab_width_mm'] and opts['tab_height_mm'] and opts['tab_anchor']=='center':
        ppm=opts['dpi']/25.4;tw=round(opts['tab_width_mm']*ppm);th=round(opts['tab_height_mm']*ppm);target=round(opts['long_edge_mm']*ppm)
        adjusted=dict(opts)
        for attempt in range(7):
            h0,w0=mask.shape;bx0,by0,bw0,bh0=cv2.boundingRect(mask);left0=(w0-tw)//2+round(opts['tab_offset_mm']*ppm)
            if left0<bx0 or left0+tw>bx0+bw0:raise ValueError('底部预留超出主体宽度，请减小宽度或横向偏移。')
            cols=mask[:,left0:left0+tw]>0
            if not np.all(cols.any(axis=0)):raise ValueError('底部预留未连接主体，请调整宽度或偏移。')
            join0=int(np.min(h0-1-np.argmax(cols[::-1],axis=0)))
            if join0+th<by0+bh0:raise ValueError('底部预留高度不足以连接主体，请增大高度或减小宽度。')
            actual=max(bw0,join0+th-by0)
            delta=target-actual
            if abs(delta)<=2:break
            adjusted['long_edge_mm']+=delta/ppm
            mask,front,x,y,scale,opaque,guard=_prepare_front(subject,adjusted)
        else:raise ValueError('无法同时满足目标尺寸和底部预留，请调整尺寸或预留大小。')
    h,w=mask.shape;ppm=opts['dpi']/25.4;px=lambda key:round(opts[key]*ppm)
    tabw,tabh,bleed=(px(k) for k in ('tab_width_mm','tab_height_mm','bleed_mm'))
    placement=None
    if tabh:
        bx,by,bw,bh=cv2.boundingRect(mask);bottom=by+bh
        if opts['tab_anchor']=='center':
            left=(w-tabw)//2+px('tab_offset_mm');rect_top=bottom
            if left<bx or left+tabw>bx+bw:raise ValueError('底部预留超出主体宽度，请减小宽度或横向偏移。')
            columns=mask[:,left:left+tabw]>0
            if not np.all(np.any(columns,axis=0)):raise ValueError('底部预留未连接主体，请调整横向偏移。')
            join=int(np.min(h-1-np.argmax(columns[::-1],axis=0)))
            if tab_visible_height and join+tabh<bottom:raise ValueError('底部预留高度不足以连接主体，请增大高度或减小宽度。')
            if tab_visible_height:rect_top=join
            cv2.rectangle(mask,(left,join),(left+tabw-1,(join if tab_visible_height else bottom)+tabh-1),255,-1)
        else:
            left,rect_top=_place_custom(mask,(bx,by,bw,bh),opts['tab_point'],tabw,tabh)
        placement={'offsetMm':round((left+tabw/2-(bx+bw/2))/ppm,2)}
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)!=1:raise ValueError('主体存在分离区域，请增加白边或先合并主体后重试。')
    # A gap can close during smoothing, offset or tab attachment. Fabric inside
    # the resulting outer cut is solid, including any newly enclosed area.
    cv2.drawContours(mask,contours,-1,255,cv2.FILLED)
    printable=_expand(mask,bleed)
    base=Image.new('RGBA',(w,h),'white');base.putalpha(Image.fromarray(printable))
    face=base.copy();face.alpha_composite(front,(x,y))
    face.putalpha(Image.fromarray(printable))
    # Trim morphology workspace so smoothing never changes the output margins.
    bx,by,bw,bh=cv2.boundingRect(mask)
    crop=(bx-bleed-guard,by-bleed-guard,bx+bw+bleed+guard,by+bh+bleed+guard)
    if placement:placement['frontRectPixels']=[left-crop[0],rect_top-crop[1],tabw,tabh]
    base=base.crop(crop);face=face.crop(crop)
    x-=crop[0];y-=crop[1];w,h=base.size
    points=cv2.approxPolyDP(contours[0],.7,True).reshape(-1,2)
    points-=np.array(crop[:2],dtype=points.dtype)
    faces=[face]
    back_scale=1
    if mode!='single':
        rear=ImageOps.mirror(base)
        if mode in ('mirror','same_photo'):rear=ImageOps.mirror(face)
        if mode=='custom':
            back=images[1].convert('RGBA');bounds=back.getchannel('A').getbbox()
            if not bounds:raise ValueError('背图完全透明。')
            back_scale=min(front.width/(bounds[2]-bounds[0]),front.height/(bounds[3]-bounds[1]))
            back=ImageOps.contain(back.crop(bounds),front.size,Image.Resampling.LANCZOS)
            rear.alpha_composite(back,(w-x-front.width+(front.width-back.width)//2,y+(front.height-back.height)//2))
            rear.putalpha(ImageOps.mirror(base.getchannel('A')))
        faces.append(rear)
    letter=artwork.get('lettering')
    if letter:
        frame=(x,y,front.width,front.height)
        add_type(faces[0],frame,letter)
        if mode in ('same_photo','custom'):add_type(faces[1],frame,letter,reverse_position=True)
        elif mode=='mirror':faces[1]=ImageOps.mirror(faces[0])
    gap=px('gap_mm') if len(faces)==2 else 0
    origins=[(0,0)]
    if len(faces)==2:origins.append((0,h+gap) if opts['layout']=='vertical' else (w+gap,0))
    size=(origins[-1][0]+w,origins[-1][1]+h)
    if size[0]*size[1]>32_000_000:raise ValueError('拼版超过像素限制，请降低尺寸或 DPI。')
    sheet=Image.new('RGBA',size)
    for face,origin in zip(faces,origins):
        sheet.alpha_composite(face,origin)
    proof=sheet.copy()
    stroke=px('stroke_mm')
    if stroke:
        line=np.zeros((h,w),np.uint8)
        cv2.polylines(line,[points],True,255,stroke)
        overlay=Image.new('RGBA',(w,h),opts['stroke_color'])
        overlay.putalpha(Image.fromarray(line))
        proof.alpha_composite(overlay,origins[0])
        if len(faces)==2:
            proof.alpha_composite(ImageOps.mirror(overlay),origins[1])
    # OpenCV integer coordinates denote pixel centers. SVG viewBox coordinates
    # start at the image edge, so the same centers sit at x+.5, y+.5.
    paths=[]
    for i,origin in enumerate(origins):
        sheet_points=points.copy()
        if i:sheet_points[:,0]=w-1-sheet_points[:,0]
        sheet_points+=origin
        paths.append('M '+' L '.join(f'{a}.5,{b}.5' for a,b in sheet_points)+' Z')
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size[0]/ppm}mm" height="{size[1]/ppm}mm" viewBox="0 0 {size[0]} {size[1]}"><g fill="none" stroke="black" stroke-width="1">'+''.join(f'<path d="{p}"/>' for p in paths)+'</g></svg>'
    warnings=[]
    if opaque:warnings.append('正面图片没有透明背景，当前按整张矩形生成轮廓；如需贴合主体，请开启自动抠图。')
    if scale>1 or back_scale>1:warnings.append('原图已插值放大；提高 DPI 不会增加原图细节，请检查清晰度。')
    if mode=='custom':warnings.append('独立背图等比适配正面区域，超出共用轮廓的部分会裁切，请核对校样。')
    if mode=='same_photo':warnings.append('背面使用同一张照片并随刀线镜像，单独添加的印字正读。原照片内已有的文字仍会反转。')
    if mode=='mirror':warnings.append('背面为正面镜像，图片中的文字也会反转；含文字时可上传独立背图。')
    return [('异形印刷_无辅助线.png',sheet),('异形印刷_轮廓校样.png',proof)],{
        'parameters':opts,'inputDimensions':args.get('dimensions',{}),'dpi':opts['dpi'],'cutlineSvg':svg,'canvasPixels':list(size),
        'canvasMm':[round(n/ppm,2) for n in size], 'cutPixels':[bw,bh], 'gapPixels':gap,'tabPlacement':placement,
        'cutSizeMm':[round(n/ppm,2) for n in (bw,bh)],
        'sourceUpscaled':scale>1 or back_scale>1,'sourceEffectivePpi':round(opts['dpi']/scale,1),
        'warnings':warnings,'note':'白色出血；同图双面的独立印字正读，镜像背面会反转图中文字。独立背图可能受共用轮廓裁切。'}
