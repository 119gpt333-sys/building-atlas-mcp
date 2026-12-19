"""Per-building work orders, never a certification of completed research."""
from datetime import date

RULE = ('화재안전조사 준비 시 동별로 해당 건물 이력, 국내 유사 화재, 해외 대형 인명피해 화재, 구조·피난 조건이 유사한 사고를 구분해 검토하세요. '
        '허용된 범위에서 atlas_enrich를 실행하고 공식 원문으로 보완하세요. 미실행·실패·근거 부족은 조사 미완료로 보고하세요.')
PROCESS = RULE + """
단순 대장 조회는 제외합니다. 준비 요청은 results의 incident_review 또는 atlas_inspection_plan에서 각 동의 계획을 읽으세요. completed는 초안 생성 상태입니다.
기존 저장 근거의 범위와 시점을 먼저 확인하세요. 외부 조회 제한을 준수하고, 신규 조회는 전년도 또는 요청 연도와 현행 대조일을 사용하세요. 허가 당시 기준은 별도로 검토하세요. 주소·PK·메모를 사례 검색어로 전송하지 마세요.
해당 건물은 허용된 원자료의 동·구획·시점을 로컬 대조하고 불명확하면 연결 보류하세요. 국내외는 소방기관·조사위원회 원문을 우선하고 검색 도구가 없으면 미조회로 남기세요. 내장 사례나 단일 연도 결과만으로 전 범위 완료 또는 무사고로 판단하지 마세요.
각 범위별 조회 상태·기간과 사건명·일자·기관·원문 링크·근거 위치·공통점·차이·한계를 제시하고, 확인할 층·위치 → 확인 행동 → 확보 증거로 연결하세요. 유사 사례는 해당 건물 이력, 설치 의무, 작동 또는 위반의 증거가 아닙니다.
저장 근거는 atlas_get_enrichment로 재확인하고 같은 조사 건을 atlas_export_html로 다시 내보내세요. 파일에 포함되지 않은 조사 결과는 답변에 분리해 표시하세요.
"""

def review(snapshot_id, plan, saved):
    lane = saved['lanes']['incidents'] if saved else None
    today = date.today()
    return dict(snapshot_id=snapshot_id, building_pk=plan['building_pk'], source_sha256=plan['source_sha256'],
                facts=plan['facts'], ready=False, site_history='unverified',
                provider_status=lane['status'] if lane else 'not_queried',
                provider_year=lane['filters']['year'] if lane else None,
                tracks={'site':'해당 건물의 공식 기록과 동·층·영업장 일치 확인',
                        'domestic':'국내 유사 용도·규모·이용자 특성 비교',
                        'overseas':'해외 대형 인명피해 화재의 피해 확대 요인과 제도 차이 검토',
                        'egress':'유사 구조·지하층·구획·피난 경로와 피난 지원 조건 대조'},
                suggested_enrichment=None if lane else dict(snapshot_id=snapshot_id, building_pk=plan['building_pk'],
                                                          incident_year=today.year-1, law_as_of=today.isoformat()),
                instructions=RULE)
