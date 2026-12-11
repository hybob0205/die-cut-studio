import base64
import io
import json
import tempfile
import threading
import unittest
import zipfile
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from PIL import Image,ImageDraw
import server

class Workflow(unittest.TestCase):
    def test_upload_render_and_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            server.store=server.Store(directory)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            try:
                def request(method,path,data=None,token=True):
                    conn=HTTPConnection('127.0.0.1',http.server_port,timeout=30)
                    body=json.dumps(data).encode() if data is not None else None
                    headers={'Content-Type':'application/json'}
                    if token:headers['X-CSRF-Token']=server.TOKEN
                    conn.request(method,path,body,headers);resp=conn.getresponse();raw=resp.read();status=resp.status;mime=resp.getheader('Content-Type');conn.close()
                    return status,json.loads(raw) if mime.startswith('application/json') else raw
                self.assertEqual(request('GET','/')[0],200)
                image=Image.new('RGBA',(300,400));ImageDraw.Draw(image).ellipse((40,30,260,370),fill='red')
                raw=io.BytesIO();image.save(raw,'PNG');name='订单-10in.png'
                status,source=request('POST','/api/upload',{'name':name,'data':'data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode()});self.assertEqual(status,200)
                status,result=request('POST','/api/die-cut/quick',{'image':source['id']});self.assertEqual(status,200,result)
                self.assertEqual(result['output']['name'],name)
                status,raw=request('GET',result['output']['url']);self.assertEqual(status,200)
                with Image.open(io.BytesIO(raw)) as out:self.assertGreater(out.width,out.height)
                status,raw=request('POST','/api/die-cut/quick-bundle',{'images':[result['output']['id']]});self.assertEqual(status,200)
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:self.assertEqual(archive.namelist(),[name])
                self.assertEqual(request('POST','/api/die-cut/quick',{'image':source['id']},False)[0],403)
            finally:http.shutdown();thread.join();http.server_close()

if __name__=='__main__':unittest.main()
