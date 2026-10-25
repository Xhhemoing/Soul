"""Actual loopback refresh/TTL tests with generated in-memory counters only."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.error import URLError
from urllib.request import Request, urlopen


class OnlineRefreshTests(unittest.TestCase):
    def run_server(self, *, slow=False):
        script = '''
import sys,time
sys.path.insert(0,sys.argv[1])
import online_source as source
count=1
def refresh():
 global count
 count+=1
 if sys.argv[2]=='slow': time.sleep(1.3)
 return {'summary':{'kind':'online_acquisition','window_rows':count,'owner_rows':0,'direct_text_rows':0,'primary_body_missing_rows':count,'undecoded_blob_rows':0,'after_old_snapshot_rows':count,'cached_candidate_rows':0},'source_rows_preview':[],'source_state':'online_committed','qualification_state':'not_run'}
bundle=refresh()
source.legacy.preview.serve_bundle(bundle,1 if sys.argv[2]=='slow' else 5,refresh=refresh,summary_validator=source.safe_summary)
'''
        child = subprocess.Popen([sys.executable,'-B','-c',script,str(Path(__file__).parent),'slow' if slow else 'normal'],
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
        self.addCleanup(self.stop,child)
        ready=json.loads(child.stdout.readline())
        return child,ready['url']

    @staticmethod
    def stop(child):
        if child.poll() is None:
            child.kill();child.wait(timeout=5)
        child.stdout.close();child.stderr.close()

    def test_data_requests_refresh_committed_source_instead_of_reusing_bundle(self):
        child,url=self.run_server()
        origin=url.rstrip('/').rsplit('/',1)[0]
        def get():
            with urlopen(Request(url+'data',headers={'Origin':origin}),timeout=3) as response:
                return json.load(response)
        first,second=get(),get()
        self.assertEqual(first['bundle']['summary']['window_rows'],3)
        self.assertEqual(second['bundle']['summary']['window_rows'],4)
        self.assertLessEqual(second['remaining_ms'],first['remaining_ms'])
        with urlopen(Request(url+'close',data=b'',headers={'Origin':origin},method='POST'),timeout=3):
            pass
        self.assertEqual(json.loads(child.stdout.readline())['status'],'CLOSED')
        self.assertEqual(child.wait(timeout=5),0)
        self.assertEqual(child.stderr.read(),'')

    def test_refresh_finishing_after_expiry_cannot_republish_body(self):
        child,url=self.run_server(slow=True)
        origin=url.rstrip('/').rsplit('/',1)[0]
        try:
            with urlopen(Request(url+'data',headers={'Origin':origin}),timeout=4) as response:
                self.assertNotEqual(response.status,200)
        except (OSError,URLError):
            pass
        self.assertEqual(json.loads(child.stdout.readline()),{'status':'CLOSED','reason':'expired'})
        self.assertEqual(child.wait(timeout=5),0)
        self.assertEqual(child.stderr.read(),'')


if __name__ == '__main__':
    unittest.main()
