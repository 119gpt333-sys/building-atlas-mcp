import asyncio
from unittest.mock import patch

from app import create_app


def test_origin_and_protected_lookup():
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': 'synthetic-key-only-not-for-deployment-' * 2})
    with app.test_client() as client:
        assert client.get('/').status_code == 200
        assert client.get('/src/building_atlas_mcp/collector.py').status_code == 404
        assert client.post('/lookup', data={'address': '서울특별시 중구 태평로1가 31'}).status_code == 403
        assert client.post('/lookup', data={'candidate': 'invalid'}, headers={'Origin':'http://localhost'}).status_code == 400
        with patch('app.collector.lookup', side_effect=TimeoutError), patch('app.render') as render:
            response = client.post('/lookup', data={'address': '서울특별시 중구 태평로1가 31'}, headers={'Origin':'http://localhost'})
            assert response.status_code == 504
            render.assert_not_called()


def test_no_key_fails_closed():
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': ''})
    with app.test_client() as client:
        assert client.get('/').status_code == 503
