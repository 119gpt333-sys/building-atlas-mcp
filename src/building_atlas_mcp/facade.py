"""Public address search; unverified Commons references only, never image bytes."""
import asyncio
from datetime import datetime, timezone
import json
import os
import re
import httpx


def parse(response):
    rows = response['query']['search']
    if not isinstance(rows, list):
        raise ValueError('Invalid Commons response')
    ids = []
    for row in rows:
        pk = row['pageid']
        if type(pk) is not int or not 0 < pk < 2**53:
            raise ValueError('Invalid Commons page')
        if re.fullmatch(r'File:.+\.(?:jpe?g|png|webp)', row['title'], re.I) and pk not in ids:
            ids.append(pk)
    return ids[:4]


async def fetch(term):
    params = dict(action='query', format='json', list='search', srnamespace=6,
                  srsearch='"'+term+'"', srlimit=8, srprop='')
    async with httpx.AsyncClient(timeout=4, headers={'User-Agent':'BuildingAtlas/0.3.30 (Korean building photo references)'}) as client:
        async with client.stream('GET', 'https://commons.wikimedia.org/w/api.php', params=params) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > 65536:
                    raise ValueError('Oversize search response')
            return parse(json.loads(body))


async def search(bundle, request=fetch):
    entries, cache = {}, {}
    rows = next(s['rows'] for s in bundle['sources'] if s['type']=='표제부')
    for row in rows:
        road = (row.get('도로명대지위치') or '').split('(')[0].strip()
        match = re.search(r'(?:^|\s)([가-힣0-9A-Za-z·.]+(?:로|길|대로)\s+[0-9]+(?:-[0-9]+)?)$', road)
        if not match or os.getenv('ATLAS_NO_PHOTO_SEARCH') == '1':
            continue
        term = match[1]
        if term not in cache:
            if len(cache) >= 2:
                continue
            try:
                ids = await asyncio.wait_for(request(term), timeout=5)
                cache[term] = dict(status='ok' if ids else 'empty', ids=ids)
            except Exception:
                cache[term] = dict(status='failed', ids=[])
        entries[row['관리건축물대장PK']] = cache[term]
    return dict(base=bundle['source_sha256'], checked=datetime.now(timezone.utc).isoformat(), entries=entries)
