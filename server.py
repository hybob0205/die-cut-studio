"""Local-only, temporary file server for the extracted batch tool."""
import argparse
import json
import mimetypes
import secrets
import tempfile
import threading
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from backend.die_cut_quick import execute, bundle
from backend.uploads import inspect_upload
from backend.products import Products
from backend.die_cut import tab_guide
from backend.delivery_workflows import _read, _srgb
from backend.die_cut_quick import white_background
from backend.model_settings import ModelSettings

ROOT=Path(__file__).resolve().parent
TOKEN=secrets.token_urlsafe(32)

class Store:
    def __init__(self, root):
        self.files=Path(root);self.lock=threading.Lock();self.items={};self.orders={};self.cutouts={}
    def asset(self,user,key):
        if key not in self.items:raise ValueError('图片不存在，请重新上传。')
        return self.items[key]
    def save_asset(self,owner,name,raw,kind='input',**kwargs):
        key=secrets.token_hex(16);(self.files/key).write_bytes(raw)
        from PIL import Image
        import io
        with Image.open(io.BytesIO(raw)) as im:
            asset={'id':key,'name':name,'width':im.width,'height':im.height,'kind':kind,'url':'/api/assets/'+key}
        self.items[key]=asset;return asset

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,data,mime='application/json; charset=utf-8'):
        stream=hasattr(data,'read')
        if stream:data.seek(0,2);length=data.tell();data.seek(0)
        else:
            if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
            length=len(data)
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(length));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'");self.end_headers()
        try:
            if stream:
                while chunk:=data.read(65536):self.wfile.write(chunk)
            else:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def valid_host(self):return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def do_GET(self):
        if not self.valid_host():return self.send(403,{'error':'请使用本机地址访问。'})
        path=urlsplit(self.path).path
        if path=='/api/session':return self.send(200,{'csrf':TOKEN})
        if path=='/api/products':return self.send(200,{'items':products.list()})
        if path.startswith('/api/products/'):
            try:
                parts=path.split('/');key=parts[3]
                if len(parts)==4:return self.send(200,products.get(key))
                if len(parts)==5 and parts[4]=='bundle':
                    with products.bundle(key) as f:return self.send(200,f,'application/zip')
                if len(parts)==5 and parts[4] in ('print.png','proof.png','cutline.svg'):
                    return self.send(200,(products._dir(key)/parts[4]).read_bytes(),mimetypes.guess_type(parts[4])[0])
            except (ValueError,OSError):return self.send(404,{'error':'成品不存在。'})
            return self.send(404,{'error':'文件不存在。'})
        if path.startswith('/api/assets/'):
            try:
                item=store.asset({},path.rsplit('/',1)[-1]);raw=(store.files/item['id']).read_bytes()
                return self.send(200,raw,mimetypes.guess_type(item['name'])[0] or 'application/octet-stream')
            except (ValueError,OSError):return self.send(404,{'error':'图片不存在。'})
        if path=='/api/fonts':return self.send(200,{'fonts':[p.stem for p in (ROOT/'fonts').glob('*.ttf')]})
        if path=='/api/models':return self.send(200,{'models':models.list()})
        name={'/':'index.html','/style.css':'style.css','/app.js':'app.js','/support.js':'support.js','/fine.js':'fine.js','/tab-picker.js':'tab-picker.js'}.get(path)
        if not name:return self.send(404,{'error':'页面不存在。'})
        return self.send(200,(ROOT/'static'/name).read_bytes(),(mimetypes.guess_type(name)[0] or 'text/plain')+'; charset=utf-8')
    def do_POST(self):
        if not self.valid_host() or self.headers.get('X-CSRF-Token')!=TOKEN:return self.send(403,{'error':'会话已失效，请刷新页面。'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            path=urlsplit(self.path).path
            if size<1 or size>(45 if path=='/api/orders/import' else 12)*1024*1024:raise ValueError('请求过大或为空。')
            data=json.loads(self.rfile.read(size))
            if path=='/api/upload':
                item=inspect_upload(data)
                with store.lock:result=store.save_asset('',item['name'],item['raw'])
            elif path=='/api/products/create':result=products.create(store,data)
            elif path=='/api/products/review':result=products.review(data)
            elif path=='/api/products/restore':result={'images':products.restore_sources(store,data.get('id'))}
            elif path=='/api/models/save':result=models.save(data)
            elif path=='/api/models/discover':result=models.discover(data)
            elif path=='/api/models/delete':result=models.delete(data.get('id'))
            elif path=='/api/orders/import':
                from backend.amazon_custom import parse
                raw=base64.b64decode(data.get('data',''),validate=True);order,blobs=parse(raw)
                for role in ('photos','previews'):
                    for item in order[role]:
                        with store.lock:item['asset']=store.save_asset('',item.get('buyerFilename') or item['file'].split('/')[-1],blobs[item['file']])
                order['id']=secrets.token_hex(16);store.orders[order['id']]=order;result=order
            elif path=='/api/die-cut/tab-preview':
                args=dict(data);image=_srgb(_read(store.files/store.asset({},args.pop('image'))['id'])[0]);background=args.pop('background','alpha')
                if background=='solid':image=white_background(image)
                result=tab_guide(image,args)
            elif path=='/api/model/cutout':
                from backend.model_cutout import run
                profile=models.get(data['modelId']) if data.get('modelId') else None
                result=run(store,data,profile);store.cutouts[result['id']]={'source':data.get('image'),'scope':data.get('scope')}
            elif path=='/api/die-cut/quick':result=execute(store,{'id':''},data)
            elif path=='/api/die-cut/quick-bundle':
                with bundle(store,{'id':''},data) as archive:return self.send(200,archive,'application/zip')
            else:return self.send(404,{'error':'接口不存在。'})
            self.send(200,result)
        except (ValueError,TypeError,KeyError,OSError) as e:self.send(400,{'error':str(e)})

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8796);parser.add_argument('--data',default=str(ROOT/'.data'));args=parser.parse_args();products=Products(args.data);models=ModelSettings(args.data)
    with tempfile.TemporaryDirectory(prefix='die-cut-') as folder:
        store=Store(folder);server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
        print(f'异形印刷工作台：http://127.0.0.1:{server.server_port}',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:server.server_close()
