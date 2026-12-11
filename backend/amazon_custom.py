"""Local, single-item Amazon Custom archive intake. Template URLs are never resolved."""
import hashlib
import io
import json
import math
from pathlib import PurePosixPath
import re
import stat
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib

from .uploads import inspect_image_bytes

MIB = 1024 * 1024
MAX_ZIP = 32 * MIB
MIMES = {'.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.png':'image/png', '.webp':'image/webp'}


def _string(value, limit=4000):
    if value is None:return ''
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 and c not in '\n\r\t' for c in value):
        raise ValueError('订单字段不正确或过长。')
    return value


def _xml(raw):
    text=raw.decode('utf-8-sig')
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)|\x00',text,re.I):raise ValueError('不支持带实体或 DTD 的订单 XML。')
    def convert(el,level=0):
        if level>40:raise ValueError('订单 XML 嵌套过深。')
        if not len(el):return el.text or ''
        obj={}
        for child in el:
            value=convert(child,level+1)
            if child.tag=='children':obj.setdefault('children',[]).append(value)
            elif child.tag in obj:raise ValueError('订单 XML 存在重复字段。')
            else:obj[child.tag]=value
        return obj
    # Only the modern tree and identity are used, including for XML-only exports.
    root=ET.fromstring(text)
    keep=('orderId','orderItemId','asin','title','quantity','customizationData')
    return {n:convert(root.find(n)) for n in keep if root.find(n) is not None}


def _placement(node):
    def number(value):
        v=float(value)
        if not math.isfinite(v) or abs(v)>10**8:raise ValueError('订单排版坐标无效。')
        return v
    out={}
    for key,subkeys in (('position',('x','y')),('dimension',('width','height')),('scale',('scaleX','scaleY'))):
        item=node.get(key) or {}
        if item:out[key]={k:number(item[k]) for k in subkeys if k in item}
    if 'angleOfRotation' in node:out['angleOfRotation']=number(node['angleOfRotation'])
    return out


def _fields(root):
    options=[];photos=[];previews=[];texts=[];notes=[];unknown=[];surfaces=[];count=0
    def add_unknown(label):
        if label not in unknown:unknown.append(label)
    def visit(node,surface='',style=None,placement=None,level=0):
        nonlocal count
        count+=1
        if count>600 or level>36 or not isinstance(node,dict):raise ValueError('订单字段过多或定制结构无效。')
        t=_string(node.get('type'),120);label=_string(node.get('label') or node.get('name'),280) or t
        children=node.get('children',[])
        if not isinstance(children,list) or any(not isinstance(c,dict) for c in children):raise ValueError('订单定制分组无效。')
        if t=='PreviewContainerCustomization':
            surface=label;surfaces.append(label)
            snap=node.get('snapshot') or {}
            if snap.get('imageName'):previews.append({'ref':_string(snap['imageName'],300),'surface':label})
        if t=='PlacementContainerCustomization':
            placement={k:_placement(node[k]) for k in ('buyerPlacement',) if node.get(k)}
            placement['region']=_placement(node)
        style=dict(style or {})
        # Siblings within this group style its own text; do not leak across surfaces.
        for c in children:
            if c.get('type')=='FontCustomization':style['font']=_string((c.get('fontSelection') or {}).get('family'),120)
            if c.get('type')=='ColorCustomization':
                color=c.get('colorSelection') or {};style.update(color=_string(color.get('value'),40),colorName=_string(color.get('name'),80))
        field={'label':label,'surface':surface}
        if t=='OptionCustomization':
            selection=node.get('optionSelection') or {};options.append({**field,'value':_string(node.get('displayValue') or selection.get('label') or selection.get('name'))})
        elif t=='ImageCustomization':
            img=node.get('image') or {};photos.append({**field,'ref':_string(img.get('imageName'),300),'buyerFilename':_string(img.get('buyerFilename'),240),'placement':placement or {}})
        elif t=='TextCustomization':
            v=_string(node.get('inputValue'));seller=re.search(r'seller|instructions?|special requests?|notes?|备注|卖家|賣家|留言',label,re.I)
            if seller or not (style or placement):notes.append({**field,'value':v,'role':'seller' if seller else 'unassigned'})
            else:texts.append({**field,'value':v,**style,'placement':placement or {}})
        elif not t.endswith('ContainerCustomization') and t not in ('FontCustomization','ColorCustomization'):
            add_unknown(label)
        for c in children:visit(c,surface,style,placement,level+1)
    visit(root)
    return dict(options=options,photos=photos,previews=previews,texts=texts,notes=notes,unknown=unknown,surfaces=surfaces)


def defaults(order):
    """Only map unambiguous *selected values*. Never read dimensions from a title."""
    result={'edge':None,'sides':None,'faceOnly':False};sizes=[];modes=[]
    for opt in order['options']:
        label,value=opt['label'],opt['value'].strip()
        if re.search(r'size|尺寸|大小',label,re.I):
            m=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(inches|inch|in|["″]|英寸|mm|毫米|cm|厘米)\s*(?:[-–—]\s*[^\d]*)?',value,re.I)
            if m:
                u=m[2].lower();unit='mm' if u in ('mm','毫米') else 'cm' if u in ('cm','厘米') else 'in';v=float(m[1]);mm=v*{'mm':1,'cm':10,'in':25.4}[unit]
                sizes.append({'value':v,'unit':unit} if 30<=mm<=1000 else None)
            else:sizes.append(None)
        if re.fullmatch(r'only face|face only|仅脸部|仅头部|只要头部',value,re.I):result['faceOnly']=True
        if re.search(r'same (?:photo|image|design) on (?:the )?back|双面同图',value,re.I):modes.append('same_photo')
        elif re.search(r'single[- ]sided|正面单印|单面印刷',value,re.I):modes.append('single')
        elif re.search(r'blank back|空白背面',value,re.I):modes.append('blank')
    if len(sizes)==1:result['edge']=sizes[0]
    if len(modes)==1:result['sides']=modes[0]
    return result


def parse(raw):
    if not 0<len(raw)<=MAX_ZIP:raise ValueError('订单 ZIP 不能超过 32 MB。')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos=archive.infolist();members={};folded=set()
            if len(infos)>128 or sum(i.file_size for i in infos)>64*MIB:raise ValueError('订单包文件过多或展开后超过 64 MB。')
            for i in infos:
                p=PurePosixPath(i.filename)
                if (p.is_absolute() or '..' in p.parts or '\\' in i.filename or ':' in i.filename or stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1):raise ValueError('订单包包含不支持的文件路径或加密文件。')
                if i.is_dir() or any(x.startswith('.') or x=='__MACOSX' for x in p.parts):continue
                if p.as_posix().casefold() in folded:raise ValueError('订单包存在重名文件，无法确定原图。')
                folded.add(p.as_posix().casefold());members[p]=i
            docs=[p for p in members if p.suffix.lower()=='.json'] or [p for p in members if p.suffix.lower()=='.xml']
            if len(docs)!=1:raise ValueError('请导入包含一个商品明细 JSON 或 XML 的 Amazon Custom ZIP；多商品请分别导入。')
            doc=docs[0]
            if members[doc].file_size>MIB:raise ValueError('订单明细超过 1 MB。')
            data=archive.read(members[doc]);j=json.loads(data.decode('utf-8-sig')) if doc.suffix.lower()=='.json' else _xml(data)
            if not isinstance(j,dict) or not isinstance(j.get('customizationData'),dict):raise ValueError('缺少支持的 customizationData 定制树；无法可靠区分原图和预览。')
            order={k:_string(j.get(k),300 if k!='title' else 1200) for k in ('orderId','orderItemId','asin','title')}
            if not order['orderId'] or not order['orderItemId']:raise ValueError('订单号或商品明细编号缺失。')
            q=str(j.get('quantity',''))
            if not re.fullmatch(r'[1-9]\d{0,5}',q):raise ValueError('订单数量缺失或无效。')
            order.update(quantity=int(q),**_fields(j['customizationData']));blobs={};warnings=[]
            for role in ('photos','previews'):
                for f in order[role]:
                    ref=PurePosixPath(f.pop('ref'));matches=[p for p in (doc.parent/ref,ref) if p in members]
                    if not matches:matches=[p for p in members if p.name==ref.name]
                    if ref.is_absolute() or '..' in ref.parts or len(set(matches))>1:raise ValueError('订单图片引用不明确，请核对压缩包。')
                    if not matches:
                        if role=='photos':raise ValueError('买家原图缺失；结账预览不能代替原图。')
                        warnings.append('包内缺少结账预览。');continue
                    p=matches[0];mime=MIMES.get(p.suffix.lower());key=p.as_posix();f['file']=key
                    if not mime or members[p].file_size>8*MIB:raise ValueError('订单图片须为 8 MB 以内的 PNG、JPEG 或 WebP。')
                    if key not in blobs:blobs[key]=inspect_image_bytes(archive.read(members[p]),mime,p.name)['raw']
            if not order['photos']:raise ValueError('此商品没有可关联的买家原图，无法制作照片类异形商品。')
            if {p['file'] for p in order['photos']}&{p['file'] for p in order['previews'] if 'file' in p}:raise ValueError('原图与结账预览引用同一文件，请人工核对订单包。')
            order['previews']=[p for p in order['previews'] if 'file' in p]
            reasons=[]
            if len(order['photos'])!=1 or len(order['surfaces'])>1:reasons.append('多张买家原图或多表面需分别排版，本版仅支持单表面一张原图。')
            if len(order['texts'])>1:reasons.append('此订单有多个印字区域，本版不自动合并。')
            if order['unknown']:reasons.append('存在未识别的定制字段：'+'、'.join(order['unknown']))
            if any(n['role']=='unassigned' for n in order['notes']):reasons.append('有文字未标明是印字还是备注，需核对模板。')
            order.update(warnings=warnings,blocked=reasons,defaults=defaults(order))
            return order,blobs
    except (zipfile.BadZipFile,zlib.error,NotImplementedError,RuntimeError,EOFError,UnicodeError,ET.ParseError,json.JSONDecodeError,AttributeError,TypeError,KeyError,RecursionError) as exc:
        raise ValueError('订单 ZIP、明细或图片引用无法读取，请重新下载完整的定制包。') from exc


def import_order(store,user,raw):
    if len(raw)>MAX_ZIP:raise ValueError('订单 ZIP 不能超过 32 MB。')
    digest=hashlib.sha256(raw).hexdigest();owner=user['id']
    def existing():
        row=store.one('SELECT data FROM die_cut_orders WHERE owner=? AND digest=?',(owner,digest))
        return json.loads(row['data']) if row else None
    with store.lock:
        if found:=existing():return found
    order,blobs=parse(raw)
    with store.lock:
        if found:=existing():return found
        order.update(id=uuid.uuid4().hex,archiveSha256=digest);saved={};store.db.execute('SAVEPOINT import_dc_order')
        try:
            for role in ('photos','previews'):
                for item in order[role]:
                    ref=item['file']
                    if ref not in saved:
                        name=PurePosixPath(item.get('buyerFilename') or ref).name if role=='photos' else '结账预览'+PurePosixPath(ref).suffix
                        saved[ref]=store.save_asset(owner,name,blobs[ref],kind='input' if role=='photos' else 'intermediate',origin='amazon_custom',metadata={'orderRole':role})
                    item['asset']=saved[ref]
            store.db.execute('INSERT INTO die_cut_orders VALUES(?,?,?,?,?)',(order['id'],owner,digest,json.dumps(order,ensure_ascii=False),time.time()))
            store.db.execute('RELEASE import_dc_order')
        except Exception:
            store.db.execute('ROLLBACK TO import_dc_order');store.db.execute('RELEASE import_dc_order')
            for a in saved.values():(store.files/a['id']).unlink(missing_ok=True)
            raise
    return order


def get_order(store,user,key):
    row=store.one('SELECT data FROM die_cut_orders WHERE id=? AND owner=?',(key,user['id']))
    if not row:raise ValueError('找不到当前账号的定制订单。')
    return json.loads(row['data'])
