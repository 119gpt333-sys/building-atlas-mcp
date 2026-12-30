"""Keep source context through nested MCP transport exception groups."""
import asyncio
import ssl
from anyio import EndOfStream, BrokenResourceError
import httpx

class LookupFailure(ValueError):
    def __init__(self, source, page, code, reason, attempts=1):
        self.source, self.page, self.code = source, page, code
        self.retryable = code == 'network'
        self.attempts = attempts
        action = (f'통신 {attempts}회 시도 · 잠시 후 다시 조회하세요.' if self.retryable
                  else '자동 재시도 안 함 · 입력 주소와 건축HUB 원문을 확인하세요.')
        if code=='rate_limit':action='자동으로 다시 요청하지 않습니다.'
        where = source + (f' {page}페이지' if page else '')
        super().__init__(f'새 조회 실패 | {where} | {reason} | {action} 저장본으로 대체하지 않았습니다.')

    def details(self):
        return dict(source=self.source,page=self.page,code=self.code,retryable=self.retryable,
                    attempts=self.attempts,status='failed',cached_result_substituted=False)

def leaves(exc):
    if isinstance(exc, BaseExceptionGroup):
        for child in exc.exceptions:
            yield from leaves(child)
    else:
        yield exc

def transient(e):
    if isinstance(e, LookupFailure):
        return e.retryable
    if isinstance(e,httpx.HTTPStatusError):
        return e.response.status_code in (408,502,503,504)
    if isinstance(e,httpx.ConnectError) and ('CERTIFICATE_VERIFY_FAILED' in str(e) or isinstance(e.__cause__,ssl.SSLError)):
        return False
    return isinstance(e,(TimeoutError,ConnectionError,EndOfStream,BrokenResourceError,httpx.NetworkError,httpx.TimeoutException,httpx.RemoteProtocolError))

def classify(exc,source,page,attempts=1):
    errors=list(leaves(exc))
    for e in errors:
        if isinstance(e,LookupFailure) and not e.retryable:
            return e
    if all(transient(e) for e in errors):
        return next((e for e in errors if isinstance(e,LookupFailure)),None) or LookupFailure(source,page,'network','통신 장애 또는 시간 초과',attempts)
    return LookupFailure(source,page,'response','응답 형식 또는 요청 처리 오류',attempts)

async def retry_call(work,source,page):
    for attempt in range(1,4):
        try:
            return await work()
        except Exception as e:
            failure=classify(e,source,page,attempt)
            if not failure.retryable or attempt==3 or isinstance(e,LookupFailure):
                raise failure from None
            await asyncio.sleep(attempt)
