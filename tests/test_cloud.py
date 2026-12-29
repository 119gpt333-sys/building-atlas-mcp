import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from building_atlas_mcp.cloud import create_app


class CloudTest(unittest.TestCase):
    def test_startup_requires_secret(self):
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaises(RuntimeError):
                create_app()

    def test_allowlist_over_authenticated_http(self):
        with patch.dict('os.environ', {'ATLAS_CLOUD_TOKEN': 't' * 48}):
            app = create_app()
        with TestClient(app, base_url='http://127.0.0.1') as client:
            self.assertEqual(client.get('/healthz').json(), {'ok': True})
            self.assertEqual(client.post('/mcp').status_code, 401)
            self.assertEqual(client.post('/mcp', headers={'Authorization': 'Bearer wrong'}).status_code, 401)
            headers = {'Authorization': 'Bearer ' + 't' * 48, 'Accept': 'application/json, text/event-stream'}

            def rpc(method, params=None):
                payload = {'jsonrpc': '2.0', 'id': 1, 'method': method}
                if params is not None:
                    payload['params'] = params
                response = client.post('/mcp', headers=headers, json=payload)
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            init = rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}})['result']
            headers['MCP-Protocol-Version'] = init['protocolVersion']
            tools = rpc('tools/list')['result']['tools']
            self.assertEqual({tool['name'] for tool in tools}, {'atlas_status', 'atlas_previsit_brief'})
            result = rpc('tools/call', {'name': 'atlas_status', 'arguments': {}})['result']['structuredContent']
            self.assertEqual(set(result), {'name', 'version', 'transport', 'mode'})
            self.assertEqual(result['transport'], 'streamable-http')
            denied = rpc('tools/call', {'name': 'atlas_lookup', 'arguments': {}})
            self.assertTrue('error' in denied or denied['result']['isError'])
