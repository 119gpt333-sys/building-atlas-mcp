# Render 시험 서버

이 배포는 Streamable HTTP로 `atlas_status` 하나만 제공합니다. 기존 로컬 STDIO, SQLite, 건축 조회, HTML 생성과는 분리됩니다. 운영 DB·분석 결과·건축 API 키는 배포하지 않습니다.

1. [Render Blueprints](https://dashboard.render.com/blueprints)에서 New Blueprint를 선택하고 GitHub를 연결합니다. 자동 배포가 필요하면 공개 저장소 URL 붙여넣기 대신 GitHub 계정 연동을 사용합니다.
2. `119gpt333-sys/building-atlas-mcp`와 `cloud/render-status` 브랜치, 루트 `render.yaml`을 선택합니다. Free 시험판이고 데이터 디스크는 필요 없습니다. `ATLAS_CLOUD_TOKEN`은 Render에서 자동 생성하며 채팅·Git에 붙여넣지 않습니다.
3. Deploys에서 빌드·테스트 통과와 Live 상태를 확인합니다. Render가 발급한 서비스 주소에 `/healthz`는 200, 인증 없는 `/mcp`는 401이어야 합니다. HTTPS `/mcp`에서 발급된 토큰을 `Authorization: Bearer …` 헤더로 보내 MCP 초기화 → 도구 목록 → `atlas_status` 순으로 확인합니다.
4. 같은 브랜치에 커밋을 푸시하면 Render가 빌드와 테스트를 다시 실행합니다. 성공한 배포부터 같은 URL에 반영됩니다. 로컬 파일 저장 또는 다른 브랜치 변경만으로는 반영되지 않습니다.

이 단계의 고정 Bearer는 직접 HTTP 통신 검증용이며 OAuth 서버가 아닙니다. ChatGPT에서 사용할 인증형 MCP는 [공식 OAuth 요구사항](https://developers.openai.com/plugins/build/auth)에 맞는 인증 제공자 연결이 필요합니다. Claude는 [API key 인증](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) 설정으로 시험할 수 있으나 계정에서 실제 호출을 검증하기 전에는 연결 완료로 보지 않습니다. Free 인스턴스는 유휴 상태에서 내려가 첫 호출이 늦거나 클라이언트가 시간 초과할 수 있습니다.
