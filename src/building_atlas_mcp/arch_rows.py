"""Independent, optional, non-authoritative JSON cross-check.

Official operation names/base/JSON parameters verified against:
https://www.data.go.kr/data/15134735/openapi.do
https://www.data.go.kr/catalog/15134735/openapi.json
Only ordinary lots, exact PKs, title area and floor identity/area are checked.
No PK migration, fuzzy address matching, source replacement or raw row output.
Limits: 100 rows/page, 10 pages/type, 1 MiB/response, 8s socket timeout.
ATLAS_DATA_GO_KR_KEY must be the decoded key; never logged or returned.
"""
import asyncio
import copy
import http.client
import json
import os
import re
from collections import Counter
from decimal import Decimal
from urllib.parse import urlencode

from .validate_data import validate

OPERATIONS = {'표제부': 'getBrTitleInfo', '층별개요': 'getBrFlrOulnInfo'}
LIMIT = 1024 * 1024


def _result(status, reason):
    return {'tool': '구조화 원천 대조', 'status': status,
            'text': '표제부 연면적·층별 구분/번호/면적 제한 대조. 원천 대체·최신성 보증 아님.',
            'reason': reason}


def _request(operation, params):
    if operation not in OPERATIONS.values():
        raise ValueError('operation')
    # Direct TLS: no environment proxies, HTTP logging, redirects, or URL overrides.
    connection = http.client.HTTPSConnection('apis.data.go.kr', timeout=8)
    try:
        connection.request('GET', '/1613000/BldRgstHubService/' + operation + '?' + urlencode(params),
                           headers={'Accept': 'application/json'})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError('http_status')
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('response_limit')
        return json.loads(raw)
    finally:
        connection.close()


def _integer(value):
    if type(value) not in (str, int) or not re.fullmatch('[0-9]{1,7}', str(value)):
        raise ValueError('integer')
    return int(value)


def _number(value):
    if type(value) not in (str, int, float) or not re.fullmatch(r'-?[0-9]{1,15}(?:\.[0-9]{1,10})?', str(value)):
        raise ValueError('number')
    return Decimal(str(value))


class _Conflict(Exception):
    pass


def _signature(row, typ, remote=False):
    names = ('mgmBldrgstPk', 'totArea') if typ == '표제부' else ('mgmBldrgstPk', 'flrGbCd', 'flrNo', 'area')
    local = ('관리건축물대장PK', '연면적') if typ == '표제부' else ('관리건축물대장PK', '층구분코드', '층번호', '면적')
    values = [row[k] for k in (names if remote else local)]
    pk = str(values[0])
    if not re.fullmatch('[0-9]{1,100}', pk):
        raise ValueError('pk')
    return (pk, *(_number(x) for x in values[1:]))


async def title_probe(region, expected):
    """One diagnostic page only; never substitute these rows for a snapshot."""
    key = os.environ.get('ATLAS_DATA_GO_KR_KEY')
    if not key:
        return 'not_configured'
    try:
        lot = dict(sigunguCd=region['sigungu_code'], bjdongCd=region['bdong_code'],
                   platGbCd='0', bun=region['bun'].zfill(4), ji=(region['ji'] or '0').zfill(4))
        if not all(re.fullmatch('[0-9]{5}', lot[x]) for x in ('sigunguCd','bjdongCd')) or not all(re.fullmatch('[0-9]{4}', lot[x]) for x in ('bun','ji')):
            return 'invalid_request'
        params = dict(lot, serviceKey=key, _type='json', numOfRows=100, pageNo=1)
        data = await asyncio.wait_for(asyncio.to_thread(_request, OPERATIONS['표제부'], params), 12)
        response = data['response']
        if response['header']['resultCode'] != '00':
            return 'api_error'
        body = response['body']
        total = _integer(body['totalCount'])
        if _integer(body['pageNo']) != 1 or _integer(body['numOfRows']) != 100:
            return 'invalid_response'
        items = body['items']
        rows = [] if items in ('', None, {}) else items['item']
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list) or len(rows) != min(total, 100):
            return 'invalid_response'
        seen = set()
        for row in rows:
            if row['platPlc'] != expected or any(str(row[k]) != v for k,v in lot.items()):
                return 'address_conflict'
            pk = str(row['mgmBldrgstPk'])
            if not re.fullmatch('[0-9]{1,100}', pk) or pk in seen:
                return 'invalid_response'
            seen.add(pk)
        return 'limit' if total > 100 else 'same_lot_rows' if total else 'empty'
    except (OSError, http.client.HTTPException):
        return 'network'
    except Exception:
        return 'invalid_response'


async def fetch_rows(bundle):
    """Return only a bounded status; missing credentials make no network call."""
    key = os.environ.get('ATLAS_DATA_GO_KR_KEY')
    if not key:
        return _result('not_configured', 'optional_key_absent')
    try:
        bundle = copy.deepcopy(bundle)
        if not validate(bundle)['passed']:
            raise ValueError('validation')
        region = bundle['region']
        for name in ('sigungu_code', 'bdong_code'):
            if not re.fullmatch('[0-9]{5}', region[name]):
                raise ValueError('region')
        params = {'sigunguCd': region['sigungu_code'], 'bjdongCd': region['bdong_code'],
                  'platGbCd': '0', 'bun': region['bun'].zfill(4), 'ji': (region['ji'] or '0').zfill(4),
                  'serviceKey': key, '_type': 'json', 'numOfRows': 100}
        groups = {s['type']: s['rows'] for s in bundle['sources']}
        expected = {typ: Counter(_signature(r, typ) for r in groups[typ]) for typ in OPERATIONS}
        if any(sum(rows.values()) > 1000 for rows in expected.values()):
            raise ValueError('snapshot_limit')
    except Exception:
        return _result('invalid_snapshot', 'snapshot_invalid_or_unsupported')
    try:
        for typ, operation in OPERATIONS.items():
            actual = Counter()
            total = None
            seen = set()
            for page in range(1, 11):
                data = await asyncio.to_thread(_request, operation, dict(params, pageNo=page))
                response = data['response']
                if response['header']['resultCode'] != '00':
                    raise ValueError('api_status')
                body = response['body']
                count = _integer(body['totalCount'])
                if count > 1000 or (total is not None and count != total):
                    raise ValueError('total')
                total = count
                if _integer(body['pageNo']) != page or _integer(body['numOfRows']) != 100:
                    raise ValueError('page')
                items = body['items']
                rows = items.get('item', []) if isinstance(items, dict) else [] if items in ('', None) else None
                if isinstance(rows, dict):
                    rows = [rows]
                if not isinstance(rows, list) or len(rows) != min(100, max(0, total - (page - 1) * 100)):
                    raise ValueError('coverage')
                for row in rows:
                    if row['platPlc'] != bundle['resolved_address']:
                        raise _Conflict()
                    for name in ('sigunguCd', 'bjdongCd', 'platGbCd', 'bun', 'ji'):
                        if str(row[name]) != params[name]:
                            raise _Conflict()
                    signature = _signature(row, typ, True)
                    if signature not in expected[typ]:
                        raise _Conflict()
                    fingerprint = json.dumps(row, sort_keys=True, ensure_ascii=False)
                    if fingerprint in seen:
                        raise ValueError('duplicate_row')
                    seen.add(fingerprint)
                    actual[signature] += 1
                    if actual[signature] > expected[typ][signature]:
                        raise _Conflict()
                if page * 100 >= total:
                    break
            if actual != expected[typ]:
                raise _Conflict()
        return _result('matched', 'limited_fields_match_verified_snapshot')
    except _Conflict:
        return _result('conflict', 'source_disagreement_stop')
    except Exception:
        # Never include URLs, keys, exception strings, or response content.
        return _result('unavailable', 'request_failed_or_incomplete_response')
