"""Real loopback server, synthetic bodies; first response reuses owned bundle."""
import contextlib
import http.client
import json
import queue
import threading
import unittest
from urllib.parse import urlsplit

import online_source as source


class InitialPreviewTests(unittest.TestCase):
    def test_first_data_uses_prefetched_bundle_and_second_refreshes(self):
        initial={'summary':{'value':1},'rows':['initial synthetic text']}
        output=queue.Queue();errors=[];calls=[]
        class Sink:
            def write(self,text):
                if text.strip():output.put(json.loads(text))
                return len(text)
            def flush(self):pass
        def refresh():
            calls.append(1)
            return {'summary':{'value':2},'rows':['next synthetic text']}
        def serve():
            try:
                with contextlib.redirect_stdout(Sink()):
                    source.legacy.preview.serve_bundle(initial,5,refresh=refresh,
                        summary_validator=lambda value:dict(value['summary']),use_initial_bundle=True)
            except Exception as error:errors.append(type(error).__name__);output.put({'status':'FAILED'})
        worker=threading.Thread(target=serve);worker.start()
        ready=output.get(timeout=2)
        self.assertEqual(ready['status'],'READY',errors)
        url=urlsplit(ready['url']);origin='http://'+url.netloc
        def request(suffix,method='GET',headers=None):
            conn=http.client.HTTPConnection(url.hostname,url.port,timeout=2)
            try:
                conn.request(method,url.path+suffix,headers=headers or {'Origin':origin})
                response=conn.getresponse();return response.status,response.read()
            finally:conn.close()
        try:
            self.assertEqual(request('data',headers={'Origin':'https://invalid.invalid'})[0],403)
            status,first=request('data');self.assertEqual(status,200)
            self.assertEqual(json.loads(first)['bundle']['rows'],['initial synthetic text'])
            self.assertEqual(calls,[])
            self.assertEqual(initial['rows'],['initial synthetic text'])
            status,second=request('data');self.assertEqual(status,200)
            self.assertEqual(json.loads(second)['bundle']['rows'],['next synthetic text'])
            self.assertEqual(calls,[1])
        finally:
            request('close','POST');worker.join(2)
        self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
        self.assertEqual(initial,{})


if __name__=='__main__':unittest.main()
