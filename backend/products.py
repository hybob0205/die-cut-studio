"""Local persistent fine-production results and review records."""
import io
import json
import secrets
import tempfile
import time
import zipfile
from pathlib import Path
from PIL import Image, ImageCms
from .delivery_workflows import _read, _srgb
from .die_cut import render
from .die_cut_quick import white_background

class Products:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
    def _dir(self,key):
        if not isinstance(key,str) or len(key)!=32 or any(c not in '0123456789abcdef' for c in key):raise ValueError('成品编号无效。')
        path=self.root/key
        if not (path/'record.json').is_file():raise ValueError('成品不存在。')
        return path
    def get(self,key):return json.loads((self._dir(key)/'record.json').read_text())
    def list(self):
        rows=[]
        for p in self.root.glob('*/record.json'):
            try:rows.append(json.loads(p.read_text()))
            except (OSError,ValueError):continue
        return sorted(rows,key=lambda x:x['created'],reverse=True)
    def create(self,store,body):
        ids=body.get('images');args=body.get('parameters');background=body.get('background','alpha')
        if not isinstance(ids,list) or not 1<=len(ids)<=2 or not isinstance(args,dict):raise ValueError('请选择原图与制作参数。')
        if background not in ('alpha','solid'):raise ValueError('背景处理方式无效。')
        sources=[store.asset({},i) for i in ids];images=[]
        for source in sources:
            im=_srgb(_read(store.files/source['id'])[0])
            if background=='solid':im=white_background(im)
            elif im.getchannel('A').getextrema()[0]==255:raise ValueError('图片不是透明图，请选择自动去除纯色背景。')
            images.append(im)
        outputs,report=render(images,args)
        key=secrets.token_hex(16);p=self.root/key;p.mkdir()
        try:
            profile=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
            for index,source in enumerate(sources):
                (p/f'source{index}').write_bytes((store.files/source['id']).read_bytes())
            for filename,(_,image) in zip(('print.png','proof.png'),outputs):image.save(p/filename,'PNG',dpi=(report['dpi'],)*2,icc_profile=profile)
            (p/'cutline.svg').write_text(report['cutlineSvg'])
            parent=body.get('parentId');old=self.get(parent) if parent else None
            record={'id':key,'title':sources[0]['name'],'created':time.time(),'status':'pending','note':'','version':old['version']+1 if old else 1,'parentId':parent,'parameters':args,'background':background,'report':report,'sourceIds':ids}
            (p/'record.json').write_text(json.dumps(record,ensure_ascii=False))
            return record
        except BaseException:
            import shutil
            shutil.rmtree(p);raise
    def restore_sources(self,store,key):
        p=self._dir(key);record=self.get(key);ids=[]
        for index in range(len(record['sourceIds'])):
            path=p/f'source{index}'
            if not path.is_file():raise ValueError('原图缺失，无法编辑此版本。')
            with store.lock:ids.append(store.save_asset('',record['title'],path.read_bytes())['id'])
        return ids
    def review(self,body):
        p=self._dir(body.get('id'));record=self.get(body['id']);status=body.get('status');note=body.get('note','')
        if status not in ('approved','needs_changes') or not isinstance(note,str) or len(note)>1000:raise ValueError('审核信息无效。')
        if status=='needs_changes' and not note.strip():raise ValueError('请填写修改说明。')
        record.update(status=status,note=note.strip());(p/'record.json').write_text(json.dumps(record,ensure_ascii=False));return record
    def bundle(self,key):
        p=self._dir(key);record=self.get(key);f=tempfile.TemporaryFile()
        with zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
            for n in ('print.png','proof.png','cutline.svg','record.json'):z.write(p/n,n)
        f.seek(0);return f
