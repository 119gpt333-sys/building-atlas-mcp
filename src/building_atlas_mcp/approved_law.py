"""Narrow official-edition trust anchor. Not an installation-duty engine.

Candidate 1244: 7e03baf8d363131908ed63fde826ba2bf8031729587548d650564808c2f76c69.
All public MCP document fields reconciled against independently frozen normalized
official text, annex and addenda. Full-document hash includes every provision's
path, text, kind and date, plus metadata/URLs; no same-ID mutation is accepted.
"""
import hashlib
import json
from .enrichment import unavailable

AS_OF = '2026-03-01'
DOCUMENT_SHA256 = '1440a9255d90679db994762c44065009b7256892be1b5ef41dae10a8f82295d9'
LIMITATIONS = ('NFPC 103A 2026-03-01 시행본의 부분 기술성능 근거만 확인했습니다. '
    '설치의무·설치대상 판정 아님. 건물별 적용·허가 당시 기준·용도변경·소급 적용·부칙 및 경과조치·예외는 미판정입니다. '
    '제14조 특례도 개별 적용 승인 아님. NFTC·시행령 별표 및 다중이용업소 기준의 별도 검토가 필요합니다. '
    '실제 설치·성능 확인 아님. 별표 표 해석과 부칙은 현장 적용 전 원문 별도 확인. 기준일 이후 최신성 보장 없음.')

def exact_lane(result, as_of):
    lane = unavailable('fire-regulations', {'as_of': as_of})
    lane.update(status='no_verified_sources', scope='SOURCE_EDITION_VERIFICATION_PENDING; '+LIMITATIONS)
    if as_of != AS_OF or result.get('official_id') != '31177' or result.get('as_of') != AS_OF or result.get('found') is not True:
        return lane
    doc = result.get('document')
    digest = hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    if digest != DOCUMENT_SHA256:
        return lane
    lane.update(status='partial', scope=json.dumps({'readiness':'EXACT_EDITION_VERIFIED_TECHNICAL_ONLY',
        'official_id':'31177','version_id':'2100000273566','as_of':AS_OF,
        'document_sha256':digest,'transport':'connected','limitations':LIMITATIONS},ensure_ascii=False))
    for p in doc['provisions']:
        if p['provision_path'] not in {f'제{i}조' for i in range(4,15)}:
            continue
        sid = '31177/2100000273566@2026-03-01/'+p['provision_path']
        lane['candidates'].append({'id':sid,'title':doc['title'], 'url':doc['official_url'],
            'quote':p['text'],'identity_status':'unresolved','differences':LIMITATIONS,
            'provision':p['provision_path'],'effective_date':doc['effective_date'],
            'publication_date':doc['promulgation_date'],'version':doc['version_id']})
    lane['field_checks'].append({'location':'간이스프링클러설비 관련 도면·현장 위치 확인 후 지정',
        'action':'설치대상과 부칙 적용을 먼저 별도 검토한 뒤, 승인도면·수원·가압송수장치·배관·헤드 사양을 기술성능 원문과 대조. 무단 작동·차단 금지; 시험은 관리자 협의 및 복구계획 후 실시.',
        'evidence':'허가·용도변경 서류, 소방 동의·완공 도면, 계산서, 점검기록 및 현장 사진. 미확인 상태를 유지.',
        'source_ids':[c['id'] for c in lane['candidates'] if c['provision'] in ('제4조','제5조','제8조','제9조')]})
    return lane
