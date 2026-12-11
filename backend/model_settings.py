"""Local model profiles; credentials are never returned to the browser."""
import json
import os
import secrets
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

class ModelSettings:
    def __init__(self, root):
        self.path=Path(root)/'model-settings.json';self.lock=threading.RLock()
    def _read(self):
        if not self.path.exists():return []
        data=json.loads(self.path.read_text())
        if not isinstance(data,list):raise ValueError('模型配置文件格式无效。')
        return data
    def _write(self, rows):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(dir=self.path.parent,prefix='.model-',suffix='.tmp')
        try:
            os.fchmod(fd,0o600)
            with os.fdopen(fd,'w') as f:json.dump(rows,f,ensure_ascii=False)
            os.replace(name,self.path)
        finally:
            if os.path.exists(name):os.unlink(name)
    def list(self):
        with self.lock:return [{k:v for k,v in p.items() if k!='apiKey'} | {'hasKey':bool(p.get('apiKey'))} for p in self._read()]
    def get(self, ident):
        with self.lock:
            for item in self._read():
                if item['id']==ident:return item.copy()
        raise ValueError('模型配置不存在，请重新选择。')
    def save(self, data):
        name=data.get('name','');url=data.get('baseUrl','');model=data.get('imageModel','');key=data.get('apiKey','')
        if any(not isinstance(x,str) for x in (name,url,model,key)):raise ValueError('模型配置格式无效。')
        name=name.strip();url=url.strip().rstrip('/');model=model.strip();key=key.strip()
        parts=urlsplit(url)
        if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:raise ValueError('接口地址须为不含凭据、查询参数的 HTTP(S) 地址。')
        if parts.scheme=='http' and parts.hostname not in ('localhost','127.0.0.1','::1'):raise ValueError('非本机模型接口必须使用 HTTPS。')
        if not name or len(name)>100 or not model or len(model)>120 or len(key)>2000 or chr(10) in key or chr(13) in key:raise ValueError('请检查配置名称、模型名称和 API Key。')
        with self.lock:
            rows=self._read();ident=data.get('id');old=next((p for p in rows if p['id']==ident),None)
            if ident and not old:raise ValueError('模型配置不存在。')
            if old and old['baseUrl']!=url and not key:raise ValueError('更换接口地址时，请重新填写对应的 API Key。')
            key=key or (old.get('apiKey','') if old else '')
            if not key:raise ValueError('请填写 API Key。')
            record={'id':ident or secrets.token_hex(16),'name':name,'protocol':'openai-edits','baseUrl':url,'imageModel':model,'apiKey':key}
            self._write([p for p in rows if p['id']!=ident]+[record])
            return {'id':record['id']}
    def delete(self, ident):
        with self.lock:
            rows=self._read()
            if not any(p['id']==ident for p in rows):raise ValueError('模型配置不存在。')
            self._write([p for p in rows if p['id']!=ident])
        return {'ok':True}
