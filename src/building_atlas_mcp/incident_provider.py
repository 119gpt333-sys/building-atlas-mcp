"""Read-only official incident evidence; similarity is never building identity.

Importable inside building_atlas_mcp or as a sibling module with Atlas installed.
Observed taxonomy tuples and explicit recorded terms only. No fuzzy use joins.
"""
import asyncio
import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from building_atlas_mcp.validate_data import validate

PK = '관리건축물대장PK'
# Tuples verified in the genuine official 2025 Gangseo response. These are
# analogy mappings, NOT a legal occupancy crosswalk or current-business finding.
USE_MAP = {
    'clinic': (('의원',), ('의료,복지시설', '의료시설', '의원')),
    'hospital': (('병원',), ('의료,복지시설', '의료시설', '병원')),
    'dental_hospital': (('치과병원',), ('의료,복지시설', '의료시설', '치과병원')),
    'social_welfare': (('사회복지시설',), ('의료,복지시설', '노유자시설', '사회복지시설')),
    'nursing': (('요양시설', '노인요양시설'), ('의료,복지시설', '노유자시설', '요양시설')),
    'finance': (('금융업소',), ('판매,업무시설', '일반업무', '금융기관(농협 등)')),
    'detached_house': (('단독주택',), ('주거', '단독주택', '단독주택')),
    'apartment': (('아파트',), ('주거', '공동주택', '아파트')),
    'retail': (('소매점',), ('생활서비스', '일상서비스', '일반상점')),
}
CLASS_FIELDS = ('fcltPlcLclsfNm', 'fcltPlcMclsfNm', 'fcltPlcSclsfNm')
# Literal local comparisons, not guessed large/middle/small taxonomy tuples.
# A supported comparison can legitimately return zero records in the query.
LOCAL_USE_TERMS = {
    'church': ('교회',),
    'performance_venue': ('공연장', '기타공연장'),
    'cultural_assembly': ('문화및집회시설', '문화집회시설'),
    'religious_facility': ('종교시설',),
}


def _matches_use(use, record):
    if use['classification'] is not None:
        return use['classification'] == [record.get(k) for k in CLASS_FIELDS]
    comparison = use.get('local_comparison')
    return bool(comparison and any(
        isinstance(record.get(field), str) and re.sub(r'\s+', '', record[field]) in comparison['terms']
        for field in comparison['fields']))

def _tokens(value):
    return {t.strip() for t in re.split(r'[(),，、/·]|\s+및\s+', value) if t.strip()}

def build_use_evidence(bundle, building_pk):
    """Revalidate raw ledger before using only the selected PK's use fields.

    Floor indices refer to the original full 층별개요 source, not a filtered list.
    Ancillary/ambiguous and unsupported rows remain explicit, not silently matched.
    """
    if (not isinstance(bundle, dict) or type(bundle.get('schema_version')) is not int
            or bundle['schema_version'] != 1):
        raise ValueError('invalid_source_bundle')
    try:
        valid = validate(bundle)['passed']
    except (KeyError, TypeError, AttributeError):
        raise ValueError('invalid_source_bundle') from None
    if not valid:
        raise ValueError('invalid_source_bundle')
    sources = {s['type']: s['rows'] for s in bundle['sources']}
    titles = [r for r in sources['표제부'] if r.get(PK) == building_pk]
    if not isinstance(building_pk, str) or len(titles) != 1:
        raise ValueError('invalid_building_pk')
    floors = [(i, r) for i, r in enumerate(sources['층별개요']) if r.get(PK) == building_pk]
    rows = [('층별개요', i, r) for i, r in floors]
    if not floors:
        rows = [('표제부', None, titles[0])]
    result = []
    for source_type, index, row in rows:
        fields = {k: row.get(k, '') for k in ('주용도코드명', '기타용도')}
        tokens = set().union(*(_tokens(v) for v in fields.values()))
        ancillary = any(t in fields['기타용도'] for t in ('주차장', '계단실', '기계실', '보일러실'))
        keys = [] if ancillary else [key for key, (aliases, _) in USE_MAP.items() if tokens.intersection(aliases)]
        if not ancillary:
            local_tokens = set().union(*(_tokens(re.sub(r'\s+', '', v)) for v in fields.values()))
            local_keys = [key for key, terms in LOCAL_USE_TERMS.items() if local_tokens.intersection(terms)]
            # Parent labels must not broaden a known subtype to other facilities.
            if 'church' in local_keys and 'religious_facility' in local_keys:
                local_keys.remove('religious_facility')
            if 'performance_venue' in local_keys and 'cultural_assembly' in local_keys:
                local_keys.remove('cultural_assembly')
            keys.extend(local_keys)
        medical = set(keys).intersection({'clinic', 'hospital', 'dental_hospital'})
        conflict = bool(medical and (len(medical) > 1 or any(t in tokens for t in ('동물병원', '요양병원', '정신병원', '치과의원', '한의원', '한방병원'))))
        if conflict:
            keys = []
        for key in keys or [None]:
            result.append({'source_type': source_type, 'floor_row': index,
                           'floor_label': row.get('층번호명', ''), 'use_key': key,
                           'source_fields': fields.copy(),
                           'classification': list(USE_MAP[key][1]) if key in USE_MAP else None,
                           'status': 'mapped' if key else 'unsupported_use',
                           'reason': 'explicit_recorded_term_analogy' if key in LOCAL_USE_TERMS else 'explicit_taxonomy_analogy' if key else ('conflicting_medical_labels' if conflict else 'ancillary_or_mixed_space' if ancillary else 'no_validated_crosswalk')})
            if key in LOCAL_USE_TERMS:
                result[-1]['local_comparison'] = {
                    'fields': list(CLASS_FIELDS[1:]) if key in ('cultural_assembly', 'religious_facility') else ['fcltPlcSclsfNm'],
                    'terms': list(LOCAL_USE_TERMS[key]), 'operator': 'exact_without_whitespace',
                }
    return result

ENDPOINT = 'https://mcp.bigdata-119.kr/'
TOOL = 'query_fire_safety_platform'
PAGE_SIZE = 100
MAX_RECORDS = 1000
MAX_BYTES = 8 * 1024 * 1024
# Deliberately bounded to the jurisdiction validated against the live service.
# Never substitute a broader geography or silently fall back to Gangseo.
JURISDICTIONS = {'11500': ('서울특별시', '강서구')}
LIMITS = [
    '동일 건물·사업장 화재이력이 아니라 지역·기간 내 기록분류가 유사한 사례입니다.',
    '대장 용도와 화재 시설분류의 명시적 대조이며 현 영업·법정 용도 확정이 아닙니다.',
    '규모·층수·구조·재실자 조건은 별도 대조 필요하며 통계적 위험도나 대표성을 뜻하지 않습니다.',
    '발화기기·진압시간으로 소방시설 설치·작동·법적 의무를 추론하지 않습니다.',
    '무일치는 조회범위·대조 가능한 분류에 한정되며 화재이력 없음 또는 안전을 뜻하지 않습니다.',
]


def _candidate(record, uses):
    matches = [u for u in uses if _matches_use(u, record)]
    if not matches:
        return None
    checks = []
    for use in matches:
        checks.append({
            'condition': '대장상 해당 용도가 현재도 유지되는 경우에 한하여 확인',
            'location': use['floor_label'] or '표제부 용도에 해당하는 구역(위치 확인 필요)',
            'floor_row': use['floor_row'],
            'action': '현 용도·구획·피난동선을 도면과 현장에서 대조하고 경보 전달 및 피난지원 계획의 적용 구역을 확인',
            'collect': ['현황도·용도변경 자료', '해당 구역 피난동선·경보 전달 확인 기록'],
            'evidence': {'wrinvNo': record['wrinvNo'], 'rcptDt': record.get('rcptDt'),
                         'fields': {k: record.get(k) for k in CLASS_FIELDS}},
            'installation': 'unknown', 'operation': 'unknown', 'legal_applicability': 'not_determined',
            'safe_test': '관리자 승인·전문인력·대체감시·복구계획 없이 작동시험·전원차단·실제 신고를 하지 않음',
        })
        cause = None
        if record.get('igtnDmntLclsfNm') == '전기적 요인':
            cause = ('recorded_electrical_cause', '유사한 전기 사용·배선 조건이 있는 경우',
                     '전문인력과 회로·접속부·부하 관리 및 점검 이력을 확인하고 무승인 분전반 개방·전원차단은 하지 않음',
                     ['회로도·전기점검 이력', '안전하게 관찰 가능한 접속부·주변 가연물 기록'])
        elif record.get('igtnDmntSclsfNm') == '담배꽁초':
            cause = ('recorded_cigarette_cause', '흡연·담배꽁초 유입 또는 폐기물 적치 가능 구역이 있는 경우',
                     '흡연·폐기 동선과 가연물 적치를 확인하고 해당 구역에서 피난로로 연기가 유입될 경로를 대조',
                     ['흡연·폐기물 관리 기록', '가연물 적치·개구부 현장 사진'])
        elif record.get('igtnDmntSclsfNm') == '음식물 조리중':
            cause = ('recorded_cooking_cause', '현재 조리 구역이 있는 경우',
                     '조리 중 감시·종료 확인 절차와 주변 가연물·피난동선을 확인',
                     ['조리 종료·관리 절차', '조리 구역 및 주변 현장 기록'])
        elif record.get('igtnDmntSclsfNm') == '기기(전기, 기계 등) 사용.설치부주의':
            cause = ('recorded_device_handling_cause', '동일한 종류의 기기 또는 유사한 사용 조건이 확인되는 경우',
                     '실제 기기 목록과 사용·설치·종료 관리 절차를 확인하고 발화기기 기록을 소방시설 작동정보로 해석하지 않음',
                     ['실제 기기 목록·관리 절차', '설치 주변 및 종료 점검 기록'])
        if cause:
            trigger, condition, action, collect = cause
            check = copy.deepcopy(checks[-1])
            check.update(trigger=trigger, condition=condition, action=action, collect=collect)
            check['evidence']['fields'].update({k: record.get(k) for k in ('igtnDmntLclsfNm', 'igtnDmntSclsfNm', 'igtnIstrLclsfNm', 'igtnIstrSclsfNm')})
            checks.append(check)
    return {'record': copy.deepcopy(record), 'matched_uses': copy.deepcopy(matches),
            'match_kind': 'explicit_recorded_use_analogy', 'identity_status': 'not_established',
            'field_checks': checks, 'differences': LIMITS[1:4]}


def decode_mcp_reply(reply):
    """Decode SDK 1.x or 2.x tool results without mistaking errors for no-match."""
    if getattr(reply, 'isError', False) or getattr(reply, 'is_error', False):
        raise ValueError('mcp_tool_error')
    data = getattr(reply, 'structuredContent', None)
    if data is None:
        data = getattr(reply, 'structured_content', None)
    if data is None:
        texts = [x.text for x in reply.content if getattr(x, 'type', '') == 'text']
        if len(texts) != 1 or len(texts[0].encode()) > MAX_BYTES:
            raise ValueError('mcp_payload_format')
        data = json.loads(texts[0])
    for _ in range(3):
        if isinstance(data, dict) and 'answerable' in data:
            return data
        if isinstance(data, dict) and isinstance(data.get('result'), str):
            if len(data['result'].encode()) > MAX_BYTES:
                raise ValueError('mcp_payload_size')
            data = json.loads(data['result'])
        else:
            break
    raise ValueError('mcp_payload_format')


async def fetch_incidents(bundle, building_pk, year: int, *, call=None, max_records=MAX_RECORDS):
    """Fetch exact bounded scope, reconcile every page, then match locally.

    Optional call(name, args) is for replay testing only. Default always uses the
    fixed official endpoint. Never sends bundle, PK, lot, street, or author data.
    Invalid source/input raises ValueError; upstream failures return failed status.
    """
    uses = build_use_evidence(bundle, building_pk)
    if type(year) is not int or not 1900 <= year <= 9998:
        raise ValueError('invalid_year')
    if type(max_records) is not int or not PAGE_SIZE <= max_records <= MAX_RECORDS or max_records % PAGE_SIZE:
        raise ValueError('invalid_record_cap')
    result = {'schema_version': 1, 'status': 'pending', 'reason': None,
              'source': {'name': '소방안전 빅데이터 플랫폼', 'endpoint': ENDPOINT, 'tool': TOOL,
                         'service': '전국 화재 현황', 'purpose': '기록', 'pages': []},
              'filters': {}, 'queried_at': datetime.now(timezone.utc).isoformat(),
              'scope': {'building_pk': building_pk, 'source_sha256': bundle['source_sha256'],
                        'snapshot_id': bundle.get('atlas_snapshot_id'), 'year': year,
                        'identity_status': 'not_established', 'use_filter': 'local_only'},
              'use_evidence': uses, 'candidates': [], 'limitations': LIMITS.copy(),
              'coverage': {'complete': False, 'pages': 0, 'total_count': None, 'unique_records': 0,
                           'max_records': max_records}}
    jurisdiction = JURISDICTIONS.get(bundle['region']['sigungu_code'])
    if not jurisdiction:
        result.update(status='unsupported', reason='unsupported_jurisdiction')
        return result
    if not any(u['status'] == 'mapped' for u in uses):
        result.update(status='unsupported', reason='unsupported_use')
        return result
    province, district = jurisdiction
    filters = dict(ctpvNmIn=province, sggNmIn=district, fireTypeNm='건축,구조물',
                   rcptDtFrom=f'{year:04}0101000000', rcptDtTo=f'{year:04}1231235959')
    result['filters'] = filters
    question = f'{year}년 {province} {district} 건축·구조물 화재 기록 조회'

    async def collect(caller):
        records, seen, total, size = [], set(), None, 0
        for page in range(1, max_records // PAGE_SIZE + 1):
            args = dict(question=question, service='전국 화재 현황', purpose='기록',
                        fire_incidents_filters=filters.copy(), page=page, page_size=PAGE_SIZE, sort='rcptDt,desc')
            data = await asyncio.wait_for(caller(TOOL, args), 100)
            encoded = json.dumps(data, ensure_ascii=False).encode()
            size += len(encoded)
            if size > MAX_BYTES:
                raise ValueError('response_size_limit')
            if data.get('answerable') is not True or data.get('service') != '전국 화재 현황' or data.get('purpose') != '기록':
                raise ValueError('upstream_not_answerable')
            payload = data['result']
            for key in ('page', 'size', 'total_count', 'total_pages', 'returned_count'):
                if type(payload.get(key)) is not int or payload[key] < 0:
                    raise ValueError('invalid_page_metadata')
            if type(payload.get('has_more')) is not bool or type(payload.get('has_previous')) is not bool:
                raise ValueError('invalid_page_flags')
            if (payload['filters'] != filters or payload['page'] != page or payload['size'] != PAGE_SIZE
                    or payload['sort'] != 'rcptDt,desc' or payload['has_previous'] != (page > 1)
                    or payload['total_pages'] != (payload['total_count'] + PAGE_SIZE - 1) // PAGE_SIZE):
                raise ValueError('response_scope_mismatch')
            if total is None:
                total = payload['total_count']
            if type(total) is not int or total < 0 or payload['total_count'] != total:
                raise ValueError('unstable_total')
            items = payload['items']
            if (not isinstance(items, list) or len(items) != payload['returned_count']
                    or len(items) != min(PAGE_SIZE, max(0, total - (page - 1) * PAGE_SIZE))):
                raise ValueError('returned_count_mismatch')
            for row in items:
                if (row.get('ctpvNm') != province or row.get('sggNm') != district
                        or row.get('fireTypeNm') != filters['fireTypeNm']):
                    raise ValueError('record_scope_mismatch')
                receipt = row.get('rcptDt')
                if not isinstance(receipt, str) or not re.fullmatch(r'[0-9]{14}', receipt):
                    raise ValueError('invalid_receipt_datetime')
                datetime.strptime(receipt, '%Y%m%d%H%M%S')
                if not filters['rcptDtFrom'] <= receipt <= filters['rcptDtTo']:
                    raise ValueError('record_date_out_of_scope')
                if any(k not in row or not isinstance(row[k], (str, type(None))) for k in CLASS_FIELDS):
                    raise ValueError('classification_schema_changed')
                identifier = row.get('wrinvNo')
                if not isinstance(identifier, str) or not identifier or identifier in seen:
                    raise ValueError('missing_or_duplicate_record_id')
                seen.add(identifier)
                records.append(row)
            result['source']['pages'].append({'page': page, 'returned_count': len(items),
                'total_count': total, 'sha256': hashlib.sha256(encoded).hexdigest(),
                'server_date': data.get('server_date'), 'applied_filters': copy.deepcopy(data.get('applied_filters', []))})
            result['coverage'].update(pages=page, total_count=total, unique_records=len(seen))
            if payload['has_more'] is False:
                if len(records) != total:
                    raise ValueError('incomplete_total')
                result['coverage']['complete'] = True
                break
            if not items or len(records) >= total:
                raise ValueError('inconsistent_pagination')
        result['candidates'] = [c for row in records if (c := _candidate(row, uses)) is not None]
        if not result['coverage']['complete']:
            result.update(status='partial', reason='record_cap_reached')
        else:
            result['status'] = 'ok' if result['candidates'] else 'no_match'
        for use in uses:
            if use['status'] == 'mapped':
                count = sum(_matches_use(use, r) for r in records)
                use.update(match_count=count, match_status=('matched' if count else ('no_match' if result['coverage']['complete'] else 'incomplete')))

    try:
        if call is not None:
            await collect(call)
        else:
            from mcp import ClientSession
            from mcp.client.streamable_http import streamable_http_client
            import httpx
            async with httpx.AsyncClient(timeout=httpx.Timeout(90, read=120), follow_redirects=True) as http:
                async with streamable_http_client(ENDPOINT, http_client=http) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await asyncio.wait_for(session.initialize(), 30)
                        async def live_call(name, args):
                            reply = await session.call_tool(name, args)
                            return decode_mcp_reply(reply)
                        await collect(live_call)
    except Exception:
        # Do not leak upstream HTML, echoed request data or transport internals.
        result.update(status='failed', reason='upstream_query_or_validation_failed', candidates=[])
        result['coverage']['complete'] = False
    return result
