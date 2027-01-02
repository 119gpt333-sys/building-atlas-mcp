"""Stateless web entrypoint; production access is restricted by Vercel Deployment Protection."""
import asyncio
import os
import re
from pathlib import Path
import sys
from secrets import token_urlsafe

import httpx
from flask import Flask, Response, abort, render_template, request

# Vercel bundles the source tree even when the project is not installed as a wheel.
sys.path.insert(0, str(Path(__file__).with_name('src')))

from building_atlas_mcp import collector
from building_atlas_mcp.lookup_errors import LookupFailure
from building_atlas_mcp.render import render


def normalize_address(value):
    aliases = dict(서울='서울특별시', 부산='부산광역시', 대구='대구광역시', 인천='인천광역시', 광주='광주광역시', 대전='대전광역시', 울산='울산광역시', 세종='세종특별자치시', 경기='경기도', 강원='강원특별자치도', 충북='충청북도', 충남='충청남도', 전북='전북특별자치도', 전남='전라남도', 경북='경상북도', 경남='경상남도', 제주='제주특별자치도')
    parts = value.split()
    if parts:
        parts[0] = aliases.get(parts[0], parts[0])
    return ' '.join(parts)


def valid_address(address):
    return re.fullmatch(r'[가-힣a-zA-Z0-9 .()·&-]{2,100}', address) and re.search('[가-힣]', address)


def create_app(overrides=None):
    app = Flask(__name__, static_folder=None, template_folder=str(Path(__file__).with_name('templates')))
    app.config.update(MAX_CONTENT_LENGTH=4096, MAX_FORM_MEMORY_SIZE=4096,
                      ATLAS_WEB_SIGNING_KEY=os.environ.get('ATLAS_WEB_SIGNING_KEY', ''))
    app.config.update(overrides or {})

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control': 'private, no-store', 'Referrer-Policy': 'same-origin',
                                 'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex, nofollow',
                                 'X-Frame-Options': 'DENY'})
        response.headers.setdefault('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        return response

    def home(error='', status=200, query='', guide=''):
        nonce = token_urlsafe(24)
        return render_template('atlas_search.html', error=error, query=query, guide=guide, nonce=nonce), status, {
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; "
            f"script-src 'nonce-{nonce}' https://t1.kakaocdn.net/mapjsapi/bundle/postcode/prod/postcode.v2.js; "
            "frame-src https://postcode.map.kakao.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}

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

    async def collect(address, road, region_code):
        async with asyncio.timeout(42):
            bundle = await collector.lookup(address, photos=False)
            if road:
                region = bundle['region']
                titles = next((s['rows'] for s in bundle['sources'] if s['type'] == '표제부'), [])
                normalized = [{**t, '도로명대지위치': normalize_address(t.get('도로명대지위치') or '')} for t in titles]
                if region['sigungu_code'] + region['bdong_code'] != region_code or not collector.match_titles(normalized, road, None):
                    return None
            return bundle

    @app.post('/lookup')
    def lookup():
        fields = set(request.form)
        if any(len(request.form.getlist(k)) != 1 or len(request.form[k]) > 100 for k in fields):
            return home('주소 입력 형식이 올바르지 않습니다.', 400)
        road = region_code = ''
        if fields == {'address'}:
            address = normalize_address(request.form['address'])
        elif fields == {'lot', 'road', 'region_code'}:
            address = normalize_address(request.form['lot'])
            road = normalize_address(request.form['road'])
            region_code = request.form['region_code']
            if not valid_address(road) or not re.fullmatch(r'.+(?:로|길) [1-9][0-9]*(?:-[1-9][0-9]*)?', road) or not re.fullmatch(r'[0-9]{10}', region_code):
                return home('검색 결과의 도로명주소 또는 법정동 코드가 올바르지 않습니다.', 400)
        else:
            return home('주소를 하나만 입력하세요.', 400)
        if not valid_address(address):
            return home('공개 건물명 또는 주소를 2~100자로 입력하세요.', 400)
        try:
            collector.address_parts(address)
        except ValueError:
            if road:
                return home('검색 결과에 일반 지번주소가 없습니다. 대표 지번을 확인하세요.', 422, query=road)
            return home(query=address, guide='도로명주소나 건물명은 아래 주소 검색에서 결과를 선택하세요.')
        try:
            data = asyncio.run(collect(address, road, region_code))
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
        if data is None:
            return home('검색 주소와 건축물대장 표제부가 일치하지 않습니다. 대표 지번을 확인하세요.', 409, query=road)
        try:
            report = render(data, compact=True)
        except ValueError:
            return home('원천자료가 검증을 통과하지 못해 보고서를 만들지 않았습니다.', 422)
        if len(report.encode('utf-8')) > 4_000_000:
            return home('보고서가 웹 출력 한도를 초과했습니다. Windows판에서 조회하세요.', 422)
        return Response(report, mimetype='text/html', headers={'Content-Security-Policy':
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"})

    return app


app = create_app()
