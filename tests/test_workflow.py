import base64
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
import zipfile
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from PIL import Image,ImageDraw
import server

class Workflow(unittest.TestCase):
    def test_upload_render_and_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            server.store=server.Store(directory)
            server.products=server.Products(Path(directory)/'products')
            server.models=server.ModelSettings(Path(directory)/'products')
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
                status,profile=request('POST','/api/models/save',{'name':'测试','baseUrl':'https://example.com/v1','imageModel':'gpt-image-1','apiKey':'secret-fixture'});self.assertEqual(status,200,profile)
                status,listing=request('GET','/api/models');self.assertEqual(status,200);self.assertNotIn('secret-fixture',json.dumps(listing));self.assertTrue(listing['models'][0]['hasKey'])
                self.assertEqual(request('POST','/api/models/save',{'id':profile['id'],'name':'测试','baseUrl':'https://other.example/v1','imageModel':'gpt-image-1'})[0],400)
                self.assertEqual(request('POST','/api/models/delete',{'id':profile['id']})[0],200)
                image=Image.new('RGBA',(300,400));ImageDraw.Draw(image).ellipse((40,30,260,370),fill='red')
                raw=io.BytesIO();image.save(raw,'PNG');raw_image=raw.getvalue();name='订单-10in.png'
                status,source=request('POST','/api/upload',{'name':name,'data':'data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode()});self.assertEqual(status,200)
                status,result=request('POST','/api/die-cut/quick',{'image':source['id']});self.assertEqual(status,200,result)
                self.assertEqual(result['output']['name'],name)
                status,raw=request('GET',result['output']['url']);self.assertEqual(status,200)
                with Image.open(io.BytesIO(raw)) as out:self.assertGreater(out.width,out.height)
                status,raw=request('POST','/api/die-cut/quick-bundle',{'images':[result['output']['id']]});self.assertEqual(status,200)
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:self.assertEqual(archive.namelist(),[name])
                self.assertEqual(request('POST','/api/die-cut/quick',{'image':source['id']},False)[0],403)
                params={'long_edge_mm':100,'dpi':100,'sides':'blank','tab_width_mm':20,'tab_height_mm':10}
                status,item=request('POST','/api/products/create',{'images':[source['id']],'parameters':params});self.assertEqual(status,200,item)
                self.assertEqual(item['status'],'pending');self.assertEqual(request('GET','/api/products')[1]['items'][0]['id'],item['id'])
                status,svg=request('GET','/api/products/'+item['id']+'/cutline.svg');self.assertEqual(status,200);self.assertIn(b'<svg',svg)
                status,review=request('POST','/api/products/review',{'id':item['id'],'status':'needs_changes','note':'检查白边'});self.assertEqual(status,200);self.assertEqual(review['note'],'检查白边')
                status,review=request('POST','/api/products/review',{'id':item['id'],'status':'approved','note':'已修正'});self.assertEqual(status,200);self.assertEqual(len(review['reviews']),2)
                server.products=server.Products(Path(directory)/'products')
                self.assertEqual(len(request('GET','/api/products/'+item['id'])[1]['reviews']),2)
                status,restored=request('POST','/api/products/restore',{'id':item['id']});self.assertEqual(status,200)
                self.assertEqual((server.store.files/restored['images'][0]).read_bytes(),(server.products._dir(item['id'])/'source0').read_bytes())
                status,raw=request('GET','/api/products/'+item['id']+'/bundle');self.assertEqual(status,200)
                with zipfile.ZipFile(io.BytesIO(raw)) as z:self.assertIn('cutline.svg',z.namelist())
                status,version=request('POST','/api/products/create',{'images':restored['images'],'parameters':params,'parentId':item['id']});self.assertEqual(status,200,version);self.assertEqual(version['version'],2)
                params={'dpi':100,'sides':'single','dimensions':{'long_edge':{'value':4,'unit':'in'},'tab_width':{'value':20,'unit':'mm'},'tab_height':{'value':10,'unit':'mm'}}}
                artwork={'lettering':{'text':'Hello','font':'Lato-Regular','color':'#000000','x':.5,'y':.5,'size':.1}}
                status,printed=request('POST','/api/products/create',{'images':[source['id']],'parameters':params,'artwork':artwork});self.assertEqual(status,200,printed)
                doc={'orderId':'test-order','orderItemId':'item-1','quantity':'1','customizationData':{'type':'PreviewContainerCustomization','label':'Front','children':[{'type':'ImageCustomization','label':'Photo','image':{'imageName':'photo.png','buyerFilename':'photo.png'}}]}}
                packed=io.BytesIO()
                with zipfile.ZipFile(packed,'w') as z:z.writestr('order.json',json.dumps(doc));z.writestr('photo.png',raw_image)
                status,order=request('POST','/api/orders/import',{'data':base64.b64encode(packed.getvalue()).decode()});self.assertEqual(status,200,order)
                status,ordered=request('POST','/api/products/create',{'images':[order['photos'][0]['asset']['id']],'parameters':params,'orderId':order['id']});self.assertEqual(status,200,ordered)
            finally:http.shutdown();thread.join();http.server_close()

if __name__=='__main__':unittest.main()
