import unittest
from unittest.mock import patch
from starlette.testclient import TestClient
from building_atlas_mcp.cloud import create_app


class CloudBrief(unittest.TestCase):
    def test_mcp_brief_with_partial_and_complete_evidence(self):
        token = 'a' * 43
        with patch.dict('os.environ', {'ATLAS_CLOUD_TOKEN': token}):
            app = create_app()
        with TestClient(app, base_url='http://127.0.0.1') as client:
            hdr = {'Authorization': 'Bearer '+token, 'Accept': 'application/json, text/event-stream'}
            def call(args):
                return client.post('/mcp', headers=hdr, json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'atlas_previsit_brief','arguments':args}})
            args = {'address':'시험시 시험로 12 <script>alert(1)</script>', 'permit_date':'2015-10-27', 'equipment':[{'name':'스프링클러설비','location':'지하 1층'},{'name':'제연설비','location':'계단 부속실'}]}
            self.assertEqual(call(args).status_code, 200)
            res = call(args).json()['result']['structuredContent']
            self.assertEqual(set(res['equipment'][0]), {'name','location','basis','installation','performance'})
            self.assertIsNone(res['equipment'][0]['basis'])
            self.assertIn('제연설비', res['html'])
            self.assertIn('근거 미확보', res['html'])
            self.assertIn('&lt;script&gt;', res['html'])
            self.assertNotIn('<script>', res['html'])
            self.assertEqual(len(res['route']), 6)
            self.assertEqual(res['maps'][0]['mode'], 'search')
            self.assertIn('%3Cscript%3E', res['maps'][0]['url'])
            args.update(permit_source='건축물대장 표제부', roadview={'latitude':37.5,'longitude':126.8,'source':'대상 주소와 직접 대조한 지도 좌표'})
            args['equipment'][0]['basis']={'as_of':'2015-10-27','effective_from':'2015-10-01','provision':'별표 5 제1호라목3)','excerpt':'시험용 인용 문자열','url':'https://www.law.go.kr/LSW/flDownload.do?flSeq=25495602&bylClsCd=110201'}
            res = call(args).json()['result']['structuredContent']
            self.assertEqual(res['equipment'][0]['basis']['provision'], '별표 5 제1호라목3)')
            self.assertIn('제공 근거', res['html'])
            self.assertEqual(res['maps'][0]['mode'], 'roadview')
            self.assertIn('/roadview/37.500000,126.800000', res['maps'][0]['url'])
            self.assertEqual(res['maps'][1]['mode'], 'search')
            args['equipment'][0]['basis']['url']='https://www.law.go.kr.evil.invalid/LSW/flDownload.do?flSeq=25495602'
            self.assertTrue(call(args).json()['result']['isError'])
            args['equipment'][0]['basis']['url']='https://www.law.go.kr/LSW/flDownload.do?flSeq=25495602'
            args['equipment'][0]['basis']['as_of']='2015-10-26'
            res = call(args).json()['result']['structuredContent']
            self.assertIsNone(res['equipment'][0]['basis'])
            self.assertIn('시점 불일치', res['html'])
