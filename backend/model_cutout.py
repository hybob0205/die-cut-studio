"""User-configured OpenAI-compatible image-edit endpoint."""
import base64
import io
import json
import os
import secrets
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from PIL import Image

def run(store,body,profile=None):
    profile=profile or {}
    source=store.asset({},body.get('image'));url=profile.get('baseUrl',body.get('url',''));model=profile.get('imageModel',body.get('model',''));scope=body.get('scope','subject');target=body.get('target','')
    parts=urlsplit(url)
    if parts.scheme not in ('https','http') or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:raise ValueError('模型地址须为不含凭据或查询参数的 HTTP(S) 接口地址。')
    if parts.scheme=='http' and parts.hostname not in ('localhost','127.0.0.1','::1'):raise ValueError('非本机模型接口必须使用 HTTPS。')
    if not isinstance(model,str) or not model.strip() or len(model)>120 or scope not in ('subject','head') or not isinstance(target,str) or len(target)>240:raise ValueError('请填写模型名并检查抠图设置。')
    key=profile.get('apiKey') or os.environ.get('DIECUT_MODEL_API_KEY','')
    if not key:raise ValueError('请先在启动服务的环境中设置 DIECUT_MODEL_API_KEY。')
    prompt=('Remove background and return a transparent PNG. Preserve the subject and its details. ' if scope=='subject' else 'Remove background and return a transparent PNG containing only the head, including ears and chin. ') + target
    boundary='----diecut'+secrets.token_hex(16);chunks=[]
    for name,value in [('model',model),('prompt',prompt),('n','1'),('size','1024x1024'),('background','transparent')]:
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    raw=(store.files/source['id']).read_bytes()
    with Image.open(io.BytesIO(raw)) as im:
        out=io.BytesIO();im.convert('RGBA').save(out,'PNG')
    chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="input.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+out.getvalue()+b'\r\n')
    chunks.append(f'--{boundary}--\r\n'.encode())
    request=urllib.request.Request(url.rstrip('/')+'/images/edits',data=b''.join(chunks),headers={'Authorization':'Bearer '+key,'Content-Type':'multipart/form-data; boundary='+boundary})
    try:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):return None
        with urllib.request.build_opener(NoRedirect).open(request,timeout=180) as response:
            if response.headers.get('Content-Length') and int(response.headers['Content-Length'])>48*1024*1024:raise ValueError('模型返回内容过大。')
            result=json.loads(response.read(48*1024*1024+1))
        data=base64.b64decode(result['data'][0]['b64_json'],validate=True)
        with Image.open(io.BytesIO(data)) as im:
            if im.format!='PNG' or im.width*im.height>25_000_000 or im.convert('RGBA').getchannel('A').getextrema()[0]==255:raise ValueError('模型未返回透明 PNG，请更换模型或检查接口。')
            im.load()
    except urllib.error.HTTPError as e:raise ValueError('模型接口请求失败（HTTP '+str(e.code)+'），请检查地址、密钥与模型权限。') from None
    except urllib.error.URLError:raise ValueError('模型连接中断或超时，服务商可能已处理；请先核对服务商记录后再重试。') from None
    except (KeyError,IndexError,TypeError,ValueError,OSError) as e:raise ValueError('模型响应无效或不含透明 PNG：'+str(e)[:140]) from None
    with store.lock:return store.save_asset('',source['name'].rsplit('.',1)[0]+'.png',data)
