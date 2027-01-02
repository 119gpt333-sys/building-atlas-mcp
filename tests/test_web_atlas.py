import pytest
from unittest.mock import patch

from app import create_app


def test_origin_and_protected_lookup():
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': 'synthetic-key-only-not-for-deployment-' * 2})
    with app.test_client() as client:
        home = client.get('/')
        assert home.status_code == 200
        # Native POST forms must send the same-origin Origin header, not null.
        assert home.headers['Referrer-Policy'] == 'same-origin'
        assert client.post('/lookup', data={'address': '서울 중구 세종대로 110'}, headers={'Origin': 'null'}).status_code == 403
        assert client.get('/src/building_atlas_mcp/collector.py').status_code == 404
        assert client.post('/lookup', data={'address': '서울특별시 중구 태평로1가 31'}).status_code == 403
        assert client.post('/lookup', data={'candidate': 'invalid'}, headers={'Origin':'http://localhost'}).status_code == 400
        with patch('app.collector.lookup', side_effect=TimeoutError), patch('app.render') as render:
            response = client.post('/lookup', data={'address': '서울특별시 중구 태평로1가 31'}, headers={'Origin':'http://localhost'})
            assert response.status_code == 504
            render.assert_not_called()


def test_road_input_offers_browser_search_not_server_scrape():
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': 'fixture-' * 8})
    with app.test_client() as client, patch('building_atlas_mcp.address_candidates.search', side_effect=RuntimeError('server scraper must not run')):
        r = client.post('/lookup', headers={'Origin': 'http://localhost'}, data={'address': '서울특별시 중구 세종대로 110'})
        assert r.status_code == 200 and 'id="postcode-open"' in r.text
        assert 'value="서울특별시 중구 세종대로 110"' in r.text


@pytest.mark.parametrize('road,code,status', [('서울특별시 중구 세종대로 110','1114010300',200), ('서울특별시 중구 세종대로 120','1114010300',409), ('서울특별시 중구 세종대로 110','1114010400',409)])
def test_selected_road_must_match_ledger(road,code,status):
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': 'fixture-' * 8})
    bundle = {'region': {'sigungu_code':'11140','bdong_code':'10300'}, 'sources':[{'type':'표제부','rows':[{'관리건축물대장PK':'fixture','도로명대지위치':'서울특별시 중구 세종대로 110'}]}]}
    with app.test_client() as client, patch('app.collector.lookup', return_value=bundle) as lookup, patch('app.render', return_value='<html>fixture</html>') as render:
        r = client.post('/lookup', headers={'Origin': 'http://localhost'}, data={'lot':'서울 중구 태평로1가 31','road':road,'region_code':code})
        assert r.status_code == status
        lookup.assert_awaited_once_with('서울특별시 중구 태평로1가 31', photos=False)
        assert render.called == (status == 200)


def test_no_key_fails_closed():
    app = create_app({'TESTING': True, 'ATLAS_WEB_SIGNING_KEY': ''})
    with app.test_client() as client:
        assert client.get('/').status_code == 503
