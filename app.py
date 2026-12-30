"""Stateless web entrypoint; production access is restricted by Vercel Deployment Protection."""
import asyncio
import os
import re
from pathlib import Path
import sys

import httpx
from flask import Flask, Response, abort, render_template, request
from itsdangerous import BadData, URLSafeTimedSerializer

# Vercel bundles the source tree even when the project is not installed as a wheel.
sys.path.insert(0, str(Path(__file__).with_name('src')))

from building_atlas_mcp import address_candidates, collector
from building_atlas_mcp.lookup_errors import LookupFailure
from building_atlas_mcp.render import render


def create_app(overrides=None):
    app = Flask(__name__, static_folder=None, template_folder=str(Path(__file__).with_name('templates')))
    app.config.update(MAX_CONTENT_LENGTH=4096, MAX_FORM_MEMORY_SIZE=4096,
                      ATLAS_WEB_SIGNING_KEY=os.environ.get('ATLAS_WEB_SIGNING_KEY', ''))
    app.config.update(overrides or {})

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer',
                                 'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex, nofollow',
                                 'X-Frame-Options': 'DENY'})
        response.headers.setdefault('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        return response

    def home(error='', status=200, candidates=()):
        return render_template('atlas_search.html', error=error, candidates=candidates), status

    @app.before_request
    def guard():
        if request.endpoint is None:
            return None
        key = app.config['ATLAS_WEB_SIGNING_KEY']
        if not re.fullmatch(r'[A-Za-z0-9_-]{43,128}', key):
            return home('조회 서비스가 아직 설정되지 않았습니다.', 503)
        if request.method == 'POST':
            # Vercel serves HTTPS externally; require the POST to match the current host exactly.
            scheme = 'https' if os.environ.get('VERCEL') == '1' else request.scheme
            if request.headers.get('Origin') != f'{scheme}://{request.host}':
                abort(403)
            if request.mimetype != 'application/x-www-form-urlencoded' or request.args:
                abort(400)
        return None

    @app.get('/')
    def index():
        return home()

    async def collect(address, candidate):
        async with asyncio.timeout(42):
            if candidate is None:
                try:
                    collector.address_parts(address)
                except ValueError:
                    return 'candidates', (await address_candidates.search(address))['candidates']
            bundle = await collector.lookup(candidate['lot'] if candidate else address, photos=False)
            if candidate:
                region = bundle['region']
                titles = next(s['rows'] for s in bundle['sources'] if s['type'] == '표제부')
                keys = collector.match_titles(titles, candidate['road'], candidate.get('name') if address == candidate.get('name') else None)
                if not keys or region['sigungu_code'] + region['bdong_code'] != candidate['region_code']:
                    return 'conflict', None
            return 'report', bundle

    @app.post('/lookup')
    def lookup():
        serializer = URLSafeTimedSerializer(app.config['ATLAS_WEB_SIGNING_KEY'], salt='atlas-web-address-candidate-v1')
        if set(request.form) == {'candidate'} and len(request.form.getlist('candidate')) == 1:
            try:
                address, candidate = serializer.loads(request.form['candidate'], max_age=600)
            except (BadData, ValueError):
                return home('주소 선택이 만료되었습니다. 주소를 다시 검색하세요.', 400)
        elif set(request.form) == {'address'} and len(request.form.getlist('address')) == 1:
            address = ' '.join(request.form['address'].split())
            candidate = None
        else:
            return home('주소를 하나만 입력하세요.', 400)
        if not re.fullmatch(r'[가-힣a-zA-Z0-9 .()·&-]{2,100}', address) or not re.search('[가-힣]', address):
            return home('공개 건물명 또는 주소를 2~100자로 입력하세요.', 400)
        try:
            mode, data = asyncio.run(collect(address, candidate))
        except TimeoutError:
            return home('조회 시간이 초과되었습니다. 잠시 후 다시 시도하세요.', 504)
        except LookupFailure as exc:
            code = exc.details().get('code')
            if code == 'deadline':
                return home('조회 시간이 초과되었습니다. 잠시 후 다시 시도하세요.', 504)
            if code == 'rate_limit':
                return home('조회처 요청 한도에 도달했습니다. 잠시 후 다시 시도하세요.', 429)
            if code in ('empty', 'address'):
                return home('표제부를 확인하지 못했습니다. 시·군·구·동 또는 대표 지번을 확인하세요.', 422)
            return home('건축물대장 조회 또는 원천 검증에 실패했습니다. 이전 자료로 대체하지 않았습니다.', 502)
        except (httpx.HTTPError, ValueError, OSError):
            return home('주소 검색 또는 원천 조회에 실패했습니다. 잠시 후 다시 시도하세요.', 502)
        if mode == 'conflict':
            return home('검색 주소와 건축물대장 표제부가 일치하지 않습니다.', 409)
        if mode == 'candidates':
            if not data:
                return home('주소 후보가 없습니다. 시·군·구를 포함하거나 일반 지번주소를 입력하세요.', 422)
            return home(candidates=[{**c, 'selection': serializer.dumps([address, c])} for c in data])
        try:
            report = render(data)
        except ValueError:
            return home('원천자료가 검증을 통과하지 못해 보고서를 만들지 않았습니다.', 422)
        if len(report.encode('utf-8')) > 4_000_000:
            return home('보고서가 웹 출력 한도를 초과했습니다. Windows판에서 조회하세요.', 422)
        return Response(report, mimetype='text/html', headers={'Content-Security-Policy':
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"})

    return app


app = create_app()
