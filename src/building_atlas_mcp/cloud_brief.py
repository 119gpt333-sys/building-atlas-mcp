"""Stateless presentation of caller-supplied, source-checked public evidence."""
from datetime import date
from html import escape
import re
from typing import Annotated
from urllib.parse import parse_qs, quote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Basis(Input):
    as_of: date
    effective_from: date
    effective_until: date | None = Field(default=None, description='종료일(미포함). 확보한 경우에만 입력.')
    provision: Text
    excerpt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    url: Annotated[str, StringConstraints(max_length=480)]

    @field_validator('url')
    @classmethod
    def official_reference(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (not value.isascii() or re.search(r'[\x00-\x20\x7f\\]', value) or parsed.scheme != 'https'
                or parsed.netloc not in ('www.law.go.kr', 'law.go.kr') or parsed.fragment):
            raise ValueError('국가법령정보센터 공식 HTTPS 원문 URL만 허용합니다.')
        allowed = {'/LSW/flDownload.do': ('flSeq', {'flSeq','bylClsCd'}),
                   '/LSW/lsInfoR.do': ('lsiSeq', {'lsiSeq','efYd','lsId','chrClsCd','ancYnChk'}),
                   '/LSW/lsInfoP.do': ('lsiSeq', {'lsiSeq','efYd','lsId','chrClsCd','ancYnChk'})}
        keys = parse_qs(parsed.query, strict_parsing=True, max_num_fields=8)
        key, options = allowed.get(parsed.path, ('', set()))
        if key not in keys or not keys.keys() <= options or any(len(v) != 1 or not re.fullmatch(r'[0-9]+|[YN]', v[0]) for v in keys.values()) or not keys[key][0].isdigit():
            raise ValueError('개정 시행본 또는 별표를 식별하는 공식 링크가 필요합니다.')
        return value


class Equipment(Input):
    name: Text
    location: Text | None = None
    basis: Basis | None = None


class Roadview(Input):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    source: Text


ROUTE = (
    ('서류·입회 확인', '대장·원허가 및 소방동의 자료·완공도면·최근 점검기록을 대조하고 입회자와 조사 범위를 정합니다.'),
    ('공용부 우선', '대상 건물의 공용 피난·방화구획과 관리 구역을 먼저 확인하고 도면과 다른 지점을 표시합니다.'),
    ('설비·구역 대조', '설비별 표시 위치에서 설치 현황, 방호구역과 연동 범위를 도면·기록과 대조합니다.'),
    ('전유부 선별', '변경 이력이나 공용설비 연동이 있는 구역을 우선하고 관계인 입회와 출입 가능 범위에서만 확인합니다.'),
    ('조건부 기능시험', '권한·입회, 사전 고지와 영향 범위, 복구 담당이 확보된 경우만 실시하고 여건이 없으면 미시험 사유를 남깁니다.'),
    ('복구·후속 확인', '기능시험을 했다면 정상 복귀·이상 신호 해소를 확인한 뒤 미확인 항목, 증거, 재확인 일정을 정리합니다.'),
)


def create_brief(address: Text, equipment: Annotated[list[Equipment], Field(min_length=1, max_length=8)],
                 permit_date: date | None = None, permit_source: Text | None = None,
                 roadview: Roadview | None = None) -> dict[str, object]:
    """제공된 공개 대장·공식 원문으로 예비검토 카드와 HTML을 구성합니다. 주소만으로 조회하거나 의무를 확정하지 않습니다. 허가일과 대장 출처는 확인한 때만 입력하고, 설비당 당시 시행본 원문 한 개만 제공하세요. 검증된 주소 대조 좌표만 roadview에 넣으세요. 내부자료·연락처·키는 입력하지 마세요."""
    q = quote(address, safe='')
    maps = [{'name':'카카오맵', 'mode':'search', 'url':'https://map.kakao.com/link/search/'+q},
            {'name':'네이버지도', 'mode':'search', 'url':'https://map.naver.com/p/search/'+q}]
    if roadview:
        maps[0].update(mode='roadview', url=f'https://map.kakao.com/link/roadview/{roadview.latitude:.6f},{roadview.longitude:.6f}', source=roadview.source)
    rows, cards = [], []
    for eq in equipment:
        b = eq.basis
        why = '근거 미확보'
        if b and (not permit_date or not permit_source):
            why = '허가일 또는 대장 출처 미확보'
            b = None
        if b and (b.as_of != permit_date or b.effective_from > b.as_of or (b.effective_until and b.as_of >= b.effective_until)):
            why = '시점 불일치 — 시행본 재확인'
            b = None
        rows.append({'name':eq.name, 'location':eq.location, 'basis':b.model_dump(mode='json') if b else None,
                     'installation':'미확인', 'performance':'미시험'})
        legal = (f'<details><summary>제공 근거 · {escape(b.provision)}</summary><p>대조일 {b.as_of} · 시행 {b.effective_from}</p>'
                 f'<blockquote>{escape(b.excerpt)}</blockquote><a rel="noreferrer noopener" target="_blank" href="{escape(b.url)}">공식 원문</a></details>' if b else f'<p>{why}</p>')
        cards.append(f'<article><h3>{escape(eq.name)}</h3><p>현장 확인 위치: {escape(eq.location or "도면에서 확인")}</p>'
                     f'<p>설치 미확인 · 성능 미시험</p>{legal}</article>')
    route = [{'step': title, 'action': action} for title, action in ROUTE]
    locations = ' '.join(f'<a rel="noreferrer noopener" target="_blank" href="{escape(m["url"])}">{m["name"]} {"로드뷰" if m["mode"]=="roadview" else "검색"}</a>' for m in maps)
    coord_note = f'<p>로드뷰 좌표 출처(입력 자료): {escape(roadview.source)}</p>' if roadview else ''
    notice = '제공 자료를 정리한 예비검토이며 원문 자동 조회·진위 확인이나 설치 의무·실제 설치·성능 판정은 하지 않습니다. 허가신청일, 소방동의일, 경과조치, 예외 및 도면은 별도 대조가 필요합니다.'
    html = ('<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            '<meta name="referrer" content="no-referrer"><title>빌딩 아틀라스 · 사전검토</title>'
            '<style>*{box-sizing:border-box}body{margin:0;background:#edf5f7;color:#173242;font:16px/1.6 system-ui;overflow-wrap:anywhere}main{max-width:860px;margin:auto;padding:clamp(14px,4vw,36px)}header,section,article{padding:16px;background:white;border:1px solid #c5dbe4;border-radius:10px}header{border-top:6px solid #16527e}section,article{margin-top:12px}h1,h2,h3{color:#16527e;margin:.2em 0 .5em;line-height:1.25}a{color:#126651;margin-right:12px}blockquote{border-left:3px solid #6ab49b;margin:7px 0;padding-left:9px}li{margin:.5em 0}summary{cursor:pointer;color:#155879}@media print{body{background:white}main{padding:0}article{break-inside:avoid}details:not([open])::details-content{content-visibility:visible;height:auto}}</style>'
            f'<main><header><h1>빌딩 아틀라스 · 사전검토</h1><p>{escape(address)}</p><nav aria-label="외관 참고">{locations}</nav>{coord_note}'
            f'<p>허가일(입력 자료): {permit_date or "미확인"} · 출처: {escape(permit_source or "미확보")}</p><p>{notice}</p></header>'
            '<section><h2>현장 점검 순서</h2><ol>'+''.join(f'<li><strong>{t}</strong> — {a}</li>' for t,a in ROUTE)+'</ol></section>'
            '<section><h2>설비별 근거와 확인 위치</h2>'+''.join(cards)+'</section></main></html>')
    return {'address':address, 'permit_date':str(permit_date) if permit_date else None, 'permit_source':permit_source,
            'notice':notice, 'maps':maps, 'route':route, 'equipment':rows, 'html':html}
