"""Explicit evidence enrichment; independent of authored fire packs and observations.

Providers are trusted, injected async callables, not names loaded from response data.
Their responses are untrusted data. Missing providers never fabricate evidence.
"""
import asyncio
import copy
import json
import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

SOURCES = {'incidents': 'fire-safety-bigdata', 'regulations': 'fire-regulations'}
LIMIT = 1024 * 1024


def text(value, limit=12000):
    if not isinstance(value, str) or not value.strip(' \t\n\r\v\f\u001c\u001d\u001e\u001f\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff') or len(value) > limit:
        raise ValueError('Invalid enrichment text')
    if any(ord(c) < 32 and c not in '\n\r\t' for c in value):
        raise ValueError('Invalid enrichment control character')


def timestamp(value):
    text(value, 64)
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', value):
        raise ValueError('Invalid enrichment timestamp')
    if datetime.fromisoformat(value.replace('Z', '+00:00')).tzinfo is None:
        raise ValueError('Missing timezone')


def request(bundle, snapshot_id, pk, year, as_of):
    text(snapshot_id, 200)
    text(pk, 200)
    if pk not in {r['관리건축물대장PK'] for s in bundle['sources'] if s['type'] == '표제부' for r in s['rows']}:
        raise ValueError('Enrichment building PK mismatch')
    if not re.fullmatch('[0-9a-f]{64}', bundle['source_sha256']):
        raise ValueError('Invalid source hash')
    if type(year) is not int or not 1900 <= year <= 9999:
        raise ValueError('Incident year must be an integer, 1900..9999')
    if not isinstance(as_of, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', as_of):
        raise ValueError('Law date must be literal YYYY-MM-DD')
    date.fromisoformat(as_of)


def keys(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError('Invalid enrichment fields')


def validate_lane(lane, kind):
    keys(lane, ['status', 'source', 'filters', 'queried_at', 'scope', 'candidates', 'field_checks'])
    if lane['source'] != SOURCES[kind] or lane['status'] not in ('available', 'partial', 'unavailable', 'no_verified_sources'):
        raise ValueError('Invalid enrichment source/status')
    timestamp(lane['queried_at']); text(lane['scope'])
    keys(lane['filters'], ['year'] if kind == 'incidents' else ['as_of'])
    if kind == 'incidents':
        if type(lane['filters']['year']) is not int or not 1900 <= lane['filters']['year'] <= 9999:
            raise ValueError('Invalid year filter')
    else:
        d = lane['filters']['as_of']
        if not isinstance(d, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', d):
            raise ValueError('Invalid law date filter')
        date.fromisoformat(d)
    for key in ('candidates', 'field_checks'):
        if not isinstance(lane[key], list) or len(lane[key]) > 100:
            raise ValueError('Invalid enrichment array')
    if (lane['status'] in ('available', 'partial')) != bool(lane['candidates']):
        raise ValueError('Evidence status contradicts candidates')
    ids = set()
    for c in lane['candidates']:
        keys(c, ['id', 'title', 'url', 'quote', 'identity_status', 'differences'],
             ['date', 'publication_date', 'provision', 'effective_date', 'version'])
        for value in c.values(): text(value)
        if c['id'] in ids: raise ValueError('Duplicate source ID')
        ids.add(c['id'])
        u = urlsplit(c['url'])
        if u.scheme != 'https' or not u.hostname or u.username or u.password or any(ch.isspace() for ch in c['url']) or '\\' in c['url']:
            raise ValueError('Unsafe enrichment source URL')
        if c['identity_status'] not in ('analogous', 'unresolved', 'same_building', 'not_applicable'):
            raise ValueError('Invalid candidate identity status')
    for check in lane['field_checks']:
        keys(check, ['location', 'action', 'evidence', 'source_ids'])
        for key in ('location', 'action', 'evidence'): text(check[key])
        refs = check['source_ids']
        if not isinstance(refs, list) or not refs or any(not isinstance(x, str) or x not in ids for x in refs):
            raise ValueError('Field check requires candidate evidence')


def validate_enrichment(value, bundle, snapshot_id, building_pk):
    keys(value, ['schema_version', 'snapshot_id', 'source_sha256', 'building_pk', 'queried_at', 'legal_status', 'lanes'])
    if type(value['schema_version']) is not int or value['schema_version'] != 1 or value['legal_status'] != 'not_determined':
        raise ValueError('Invalid enrichment schema/legal status')
    if (value['snapshot_id'], value['source_sha256'], value['building_pk']) != (snapshot_id, bundle['source_sha256'], building_pk):
        raise ValueError('Enrichment snapshot/source/PK mismatch')
    keys(value['lanes'], SOURCES)
    for kind, lane in value['lanes'].items(): validate_lane(lane, kind)
    request(bundle, snapshot_id, building_pk, value['lanes']['incidents']['filters']['year'], value['lanes']['regulations']['filters']['as_of'])
    timestamp(value['queried_at'])
    if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > LIMIT:
        raise ValueError('Enrichment size limit exceeded')
    return value


def now():
    return datetime.now(timezone.utc).isoformat()


def unavailable(source, filters, reason='provider_not_configured'):
    return {'status': 'unavailable', 'source': source, 'filters': filters,
            'queried_at': now(), 'scope': reason, 'candidates': [], 'field_checks': []}


async def collect(bundle, snapshot_id, building_pk, incident_year, law_as_of,
                  *, incident_provider=None, law_provider=None):
    request(bundle, snapshot_id, building_pk, incident_year, law_as_of)

    async def fetch(kind, provider, argument, filters):
        if provider is None:
            return unavailable(SOURCES[kind], filters)
        try:
            value = await asyncio.wait_for(provider(copy.deepcopy(bundle), building_pk, argument), timeout=240)
            # Roundtrip freezes provider-owned objects and rejects non-JSON values.
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False)
            if len(raw.encode()) > LIMIT: raise ValueError('Oversized provider response')
            value = json.loads(raw)
            validate_lane(value, kind)
            if value['filters'] != filters: raise ValueError('Provider query filters mismatch')
            return value
        except Exception:
            # Do not leak response bodies, secrets or exceptions into reports.
            return unavailable(SOURCES[kind], filters, 'provider_failed_or_invalid_response')

    incidents, regulations = await asyncio.gather(
        fetch('incidents', incident_provider, incident_year, {'year': incident_year}),
        fetch('regulations', law_provider, law_as_of, {'as_of': law_as_of}))
    result = {'schema_version': 1, 'snapshot_id': snapshot_id,
              'source_sha256': bundle['source_sha256'], 'building_pk': building_pk,
              'queried_at': now(), 'legal_status': 'not_determined',
              'lanes': {'incidents': incidents, 'regulations': regulations}}
    return validate_enrichment(result, bundle, snapshot_id, building_pk)


def storage_dir(root, bundle, snapshot_id, building_pk):
    import hashlib
    from pathlib import Path
    request(bundle, snapshot_id, building_pk, 2000, '2000-01-01')
    binding = json.dumps([snapshot_id, bundle['source_sha256'], building_pk], ensure_ascii=False).encode()
    base = Path(root) / 'enrichment'
    target = base / hashlib.sha256(binding).hexdigest()
    if base.is_symlink() or target.is_symlink():
        raise ValueError('Unsafe enrichment directory')
    return target


def read_enrichment(root, bundle, snapshot_id, building_pk):
    path = storage_dir(root, bundle, snapshot_id, building_pk) / 'latest.json'
    if path.is_symlink(): raise ValueError('Unsafe enrichment file')
    if not path.exists(): return None
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError('Invalid enrichment file')
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return validate_enrichment(value, bundle, snapshot_id, building_pk)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('Invalid enrichment contract') from exc


def save_enrichment(root, value, bundle, snapshot_id, building_pk):
    import os
    import uuid
    validate_enrichment(value, bundle, snapshot_id, building_pk)
    directory = storage_dir(root, bundle, snapshot_id, building_pk)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / 'latest.json'
    if target.is_symlink(): raise ValueError('Unsafe enrichment file')
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    history = directory / ('history-' + uuid.uuid4().hex + '.json')
    pending = directory / (uuid.uuid4().hex + '.pending')
    try:
        with history.open('x', encoding='utf-8') as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        with pending.open('x', encoding='utf-8') as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    if read_enrichment(root, bundle, snapshot_id, building_pk) != value:
        raise ValueError('Enrichment persistence readback mismatch')
