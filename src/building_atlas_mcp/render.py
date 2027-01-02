"""Render verified source evidence as the standalone, offline Building Atlas."""
import json
import base64
import re
from pathlib import Path

from .validate_data import validate

ASSETS = Path(__file__).with_name('assets')


def _json(value):
    return (json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            .replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
            .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


def render(bundle: dict, case: dict | None = None, fire_packs: list | None = None, *, snapshot_id: str | None = None, enrichments: list | None = None, compact=False) -> str:
    """Return an HTML snapshot; never query, mutate evidence, or trust cached validation."""
    if not isinstance(bundle, dict) or not bundle.get('sources'):
        raise ValueError('원천자료 묶음이 필요합니다.')
    result = validate(bundle)
    cached = bundle.get('validation', {})
    if (result.get('passed') is not True or result.get('errors') != []
            or cached.get('passed') is not True or cached.get('errors') != []):
        raise ValueError('원천자료 검증 실패: ' + str(result.get('errors', [])))
    if case is not None:
        pks = {r['관리건축물대장PK'] for s in bundle['sources']
               if s['type'] == '표제부' for r in s['rows']}
        if (not isinstance(case, dict) or case.get('source_sha256') != bundle['source_sha256']
                or case.get('building_pk') not in pks):
            raise ValueError('조사기록 원천 해시 또는 건축물 PK 불일치')
    from .fire import default_pack, validate_pack
    fire_packs = list(fire_packs or [])
    pks = [r['관리건축물대장PK'] for s in bundle['sources'] if s['type']=='표제부' for r in s['rows']]
    expected = snapshot_id or bundle.get('atlas_snapshot_id') or (case or {}).get('snapshot_id') or 'file-local'
    if not isinstance(expected,str) or not expected.strip():raise ValueError('Invalid snapshot identity')
    if bundle.get('atlas_snapshot_id',expected)!=expected or (case and case.get('snapshot_id',expected)!=expected):raise ValueError('Conflicting snapshot identity')
    if expected != 'file-local' or 'atlas_snapshot_id' in bundle:
        bundle = {**bundle,'atlas_snapshot_id':expected}
    for pack in fire_packs:validate_pack(pack,bundle,expected)
    seen = [p['building_pk'] for p in fire_packs]
    if len(set(seen)) != len(seen):raise ValueError('Duplicate fire pack binding')
    fire_packs.extend(default_pack(bundle,expected,pk) for pk in pks if pk not in seen)
    from .enrichment import validate_enrichment
    enrichments = [] if enrichments is None else enrichments
    if not isinstance(enrichments,list) or len(enrichments)>len(pks):raise ValueError('Invalid enrichment list')
    enrichment_seen=set()
    for value in enrichments:
        if not isinstance(value,dict) or value.get('building_pk') not in pks or value['building_pk'] in enrichment_seen:raise ValueError('Duplicate or invalid enrichment binding')
        validate_enrichment(value,bundle,expected,value['building_pk'])
        enrichment_seen.add(value['building_pk'])
    template = (ASSETS / 'studio.html').read_text(encoding='utf-8')
    icon_uri='data:image/svg+xml;base64,'+base64.b64encode((ASSETS/'atlas-icon.svg').read_bytes()).decode('ascii')
    values = {'__ATLAS_LIBRARY_JSON__': _json([bundle]),
              '__ATLAS_BRAND_ICON__': icon_uri,
              '__ATLAS_FAVICON__': icon_uri,
              '__ATLAS_FIRE_JSON__': _json(fire_packs),
              '__ATLAS_ENRICHMENT_JSON__': _json(enrichments),
              '__ATLAS_ENRICHMENT_SCRIPT__': (ASSETS / 'enrichment.js').read_text(encoding='utf-8'),
              '__ATLAS_FIRE_CATALOG__': _json(default_pack({'source_sha256':'0'*64,'queried_at':'1970-01-01','sources':[]},'file-local','candidate')['equipment']),
              '__ATLAS_WORKSPACE_CSS__': (ASSETS / 'workspace.css').read_text(encoding='utf-8') + (ASSETS / 'lessons.css').read_text(encoding='utf-8') + (ASSETS / 'public.css').read_text(encoding='utf-8') + (ASSETS / 'facade.css').read_text(encoding='utf-8'),
              '__ATLAS_FIRE_SCRIPT__': (ASSETS / 'facade.js').read_text(encoding='utf-8') + '\n' + (ASSETS / 'public.js').read_text(encoding='utf-8') + '\n' + (ASSETS / 'lessons.js').read_text(encoding='utf-8') + '\n' + (ASSETS / 'fire.js').read_text(encoding='utf-8'),
              '__ATLAS_CASE_JSON__': _json(case),
              '__ATLAS_VALIDATOR_SCRIPT__': (ASSETS / 'studio_data.js').read_text(encoding='utf-8')}
    for key in values:
        if template.count(key) != 1:
            raise ValueError('템플릿 삽입점 불일치: ' + key)
    if compact:
        template = template.replace('<body>', '<body class="atlas-compact">', 1)
        template = template.replace('</head>', '<style>' + (ASSETS / 'compact.css').read_text(encoding='utf-8') + '</style></head>', 1)
        template = template.replace('</body>', '<script>' + (ASSETS / 'compact.js').read_text(encoding='utf-8') + '</script></body>', 1)
    return re.sub('|'.join(map(re.escape, values)), lambda m: values[m[0]], template)
