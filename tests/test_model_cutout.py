import base64
import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from PIL import Image
from backend.model_cutout import run
from server import Store
from backend.model_settings import ModelSettings

class ModelTest(unittest.TestCase):
    def test_local_compatible_service(self):
        png=io.BytesIO();Image.new('RGBA',(20,20),(255,0,0,100)).save(png,'PNG');raw=png.getvalue()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                self.server.authorization=self.headers.get('Authorization');self.server.path_seen=self.path
                response=json.dumps({'data':[{'id':'image-test'}]}).encode()
                self.send_response(200);self.send_header('Content-Length',str(len(response)));self.end_headers();self.wfile.write(response)
            def do_POST(self):
                self.server.path_seen=self.path
                self.server.authorization=self.headers.get('Authorization')
                self.rfile.read(int(self.headers['Content-Length']))
                response=json.dumps({'data':[{'b64_json':base64.b64encode(raw).decode()}]}).encode()
                self.send_response(200);self.send_header('Content-Length',str(len(response)));self.end_headers();self.wfile.write(response)
        http=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        try:
            with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'DIECUT_MODEL_API_KEY':'test-key'}):
                store=Store(folder);source=store.save_asset('','sample.png',raw)
                result=run(store,{'image':source['id'],'url':'http://127.0.0.1:'+str(http.server_port)+'/v1','model':'mock','scope':'subject'})
                self.assertEqual(http.path_seen,'/v1/images/edits');self.assertEqual(http.authorization,'Bearer test-key');self.assertEqual((store.files/result['id']).read_bytes(),raw)
                settings=ModelSettings(folder);url='http://127.0.0.1:'+str(http.server_port)+'/v1'
                ident=settings.save({'name':'test','baseUrl':url,'imageModel':'image-test','apiKey':'test-key'})['id']
                self.assertEqual(settings.discover({'id':ident,'baseUrl':url})['models'],['image-test'])
                self.assertEqual(http.path_seen,'/v1/models');self.assertEqual(http.authorization,'Bearer test-key')
                with self.assertRaises(ValueError):settings.discover({'id':ident,'baseUrl':url+'/other'})
        finally:http.shutdown();thread.join();http.server_close()
