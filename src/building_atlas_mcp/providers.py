"""Deployment-owned, read-only providers. Response data never selects commands.

Only explicit enrichment invokes these providers; no calls occur at construction.
"""
import json
from .enrichment import unavailable, validate_lane


def incident_lane(raw, year):
    lane = unavailable('fire-safety-bigdata', {'year': year})
    lane['queried_at'] = raw['queried_at']
    coverage = raw.get('coverage', {})
    unmatched = [u for u in raw.get('use_evidence', [])
                 if u.get('status') != 'mapped' or u.get('match_status') != 'matched']
    # Keep recorded use and floor limitations, never address/name fields from cases.
    scope = {'query_filters': raw.get('filters'), 'coverage': coverage,
             'unmatched_uses': unmatched, 'limitations': raw.get('limitations', []),
             'reason': raw.get('reason'), 'selection': 'clinical/vulnerable use first; maximum 100 cases and 100 checks; no building identity claim'}
    ranked = sorted(raw.get('candidates', []), key=lambda c: not any(
        u.get('use_key') in {'clinic', 'hospital', 'dental_hospital', 'nursing', 'social_welfare'}
        for u in c['matched_uses']))
    scope['matched_candidates'] = len(ranked)
    scope['omitted_candidates'] = max(0, len(ranked) - 100)
    scope['omitted_checks'] = max(0, sum(len(c['field_checks']) for c in ranked) - 100)
    # Scope can contain many floor rows: compact without pretending complete coverage.
    lane['scope'] = json.dumps(scope, ensure_ascii=False)
    if len(lane['scope']) > 12000:
        scope['unmatched_uses'] = unmatched[:10]
        scope['unmatched_display_limit'] = f'10 of {len(unmatched)} rows; remaining rows omitted'
        lane['scope'] = json.dumps(scope, ensure_ascii=False)
    if raw['status'] in ('failed', 'unsupported'):
        return lane
    fields = ('wrinvNo', 'rcptDt', 'ctpvNm', 'sggNm', 'fireTypeNm',
              'fcltPlcLclsfNm', 'fcltPlcMclsfNm', 'fcltPlcSclsfNm',
              'igtnDmntLclsfNm', 'igtnDmntSclsfNm', 'igtnIstrLclsfNm', 'igtnIstrSclsfNm')
    for item in ranked[:100]:
        record = item['record']
        identifier = record['wrinvNo']
        lane['candidates'].append({'id': identifier,
            'title': '유사 분류 화재 조사서 ' + identifier,
            'url': 'https://mcp.bigdata-119.kr/',
            'quote': json.dumps({k: record[k] for k in fields if k in record}, ensure_ascii=False),
            'identity_status': 'analogous',
            'differences': ' '.join(item['differences']) + ' 동일 건물 확인 아님. URL은 조회 서비스이며 조사서 식별자는 위 ID입니다.',
            'date': record['rcptDt'][:4] + '-' + record['rcptDt'][4:6] + '-' + record['rcptDt'][6:8]})
        for check in item['field_checks']:
            if len(lane['field_checks']) >= 100:
                break
            lane['field_checks'].append({'location': check['location'],
                'action': check['condition'] + ': ' + check['action'] + '. ' + check['safe_test'],
                'evidence': ' / '.join(check['collect']), 'source_ids': [identifier]})
    lane['status'] = ('partial' if raw['status'] == 'partial' or scope['omitted_candidates'] or scope['omitted_checks'] else 'available') if lane['candidates'] else 'no_verified_sources'
    validate_lane(lane, 'incidents')
    return lane


def _law_reply(reply):
    if reply.isError:
        raise ValueError('law_tool_error')
    if reply.structuredContent is not None:
        result = reply.structuredContent
    else:
        parts = [c.text for c in reply.content if c.type == 'text']
        if len(parts) != 1 or len(parts[0].encode()) > 1024 * 1024:
            raise ValueError('law_payload_limit')
        result = json.loads(parts[0])
    if not isinstance(result, dict):
        raise ValueError('law_response_shape')
    return result


def windows_law_command(env):
    """Deployment-owned opt-in; fixed distro, executable, data and script.

    Trust boundary is OS-local owner of this launcher/service. No shell string,
    caller-supplied executable, arbitrary WSL args or bundle-selected command.
    """
    if env.get('BUILDING_ATLAS_TRUSTED_WINDOWS_LAW_BRIDGE') != 'ubuntu-fire-regulations-v1':
        return None
    return (r'C:\Windows\System32\wsl.exe', [
        '--distribution', 'Ubuntu', '--cd', '/home/user', '--exec', '/usr/bin/env', '-i',
        'HOME=/home/user', 'PATH=/home/user/.local/bin:/usr/bin:/bin', 'LANG=C.UTF-8',
        'FIRE_MCP_DATA_DIR=/mnt/c/Users/USER/Documents/fire-inspection-mcp/data',
        'PYTHONDONTWRITEBYTECODE=1',
        '/mnt/c/Users/USER/Documents/fire-inspection-mcp/.venv/bin/python', '-B', '-m', 'fire_mcp.server'])


async def fetch_law_lane(bundle, building_pk, as_of, *, call=None):
    """Explicit trusted OS-local launcher or fixed opt-in Windows/WSL bridge.

    Only the pinned 103A edition at its exact reviewed date can promote text.
    Other approved search hits remain unverified and are never promoted.
    No executable path or tool name is ever obtained from bundle/response data.
    """
    import asyncio
    import os
    from pathlib import Path
    lane = unavailable('fire-regulations', {'as_of': as_of})

    async def query(caller):
        from .approved_law import AS_OF, exact_lane
        if as_of == AS_OF:
            result = await caller('get_rule_as_of', {'official_id': '31177', 'as_of': as_of})
            lane.update(exact_lane(result, as_of))
            return
        status = await caller('get_source_status', {})
        count = status.get('approved_documents')
        if type(count) is not int or count < 0:
            raise ValueError('invalid_approved_count')
        result = await caller('search_current_rules', {'query': '소방', 'as_of': as_of, 'limit': 3})
        if result.get('query') != '소방' or result.get('as_of') != as_of or not isinstance(result.get('results'), list):
            raise ValueError('law_scope_mismatch')
        reason = ('BLOCKED_EMPTY_APPROVED_CORPUS' if count == 0 else
                  'SOURCE_EDITION_VERIFICATION_PENDING' if result['results'] else 'NO_SEARCH_RESULTS')
        lane.update(status='no_verified_sources', scope=json.dumps({
            'readiness': reason, 'approved_documents': count, 'query': '소방', 'as_of': as_of,
            'search_result_count': len(result['results']), 'transport': 'connected',
            'limitations': '승인 코퍼스 검색과 공식 원문·시행본 대조 및 개별 적용 판단은 별개입니다. 자동 법적 판정 없음. 빈 결과는 의무 없음이 아닙니다. 조회 후보를 검증된 근거로 승격하지 않습니다.'}, ensure_ascii=False))

    async def live():
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        launcher = os.environ.get('BUILDING_ATLAS_TRUSTED_LAW_LAUNCHER')
        data = os.environ.get('BUILDING_ATLAS_TRUSTED_LAW_DATA_DIR')
        env = {k: os.environ[k] for k in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'WINDIR') if k in os.environ}
        args = []
        if os.name == 'nt':
            bridge = windows_law_command(os.environ)
            if bridge is None:
                lane['scope'] = 'trusted_windows_wsl_bridge_not_configured'
                return
            launcher, args = bridge
            if not Path(launcher).is_file():
                raise ValueError('missing_fixed_wsl_executable')
        else:
            if not launcher or not data:
                lane['scope'] = 'trusted_law_launcher_or_data_dir_not_configured'
                return
            if not Path(launcher).is_absolute() or not Path(launcher).is_file() or not Path(data).is_absolute() or not Path(data).is_dir():
                raise ValueError('invalid_trusted_configuration')
            env.update(FIRE_MCP_DATA_DIR=data, PYTHONDONTWRITEBYTECODE='1')
        async with stdio_client(StdioServerParameters(command=launcher, args=args, env=env)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                async def allowed(name, args):
                    if name not in ('get_source_status', 'search_current_rules', 'get_rule_as_of'):
                        raise ValueError('forbidden_law_tool')
                    return _law_reply(await session.call_tool(name, args))
                await query(allowed)
    try:
        await asyncio.wait_for(query(call) if call is not None else live(), timeout=210 if as_of == '2026-03-01' else 180)
        validate_lane(lane, 'regulations')
    except Exception:
        return unavailable('fire-regulations', {'as_of': as_of}, 'law_transport_or_response_failed')
    return lane


async def fetch_incident_lane(bundle, building_pk, year):
    from .incident_provider import fetch_incidents
    return incident_lane(await fetch_incidents(bundle, building_pk, year), year)
