"""Isolated HTTP staging service; never loads the local Atlas workspace."""
import hmac
import os
import re

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from . import __version__
from .cloud_brief import create_brief

BRIEF_REVISION = 'permit-brief-1'


def create_app():
    token = os.environ.get('ATLAS_CLOUD_TOKEN', '')
    if not re.fullmatch(r'[A-Za-z0-9_+/-]{43,128}={0,2}', token):
        raise RuntimeError('ATLAS_CLOUD_TOKEN must be a random base64 or base64url secret (at least 256 bits).')
    expected = f'Bearer {token}'.encode('ascii')
    host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')
    hosts = ['127.0.0.1:*', '127.0.0.1', 'localhost:*', 'localhost']
    if host:
        hosts.append(host)
    atlas = FastMCP(
        'Building Atlas', stateless_http=True, json_response=True,
        max_request_body_size=16384, log_level='WARNING',
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts),
    )

    @atlas.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    def atlas_status() -> dict[str, str]:
        """Return basic cloud service status. No records or filesystem access."""
        return {'name': 'Building Atlas MCP', 'version': __version__, 'transport': 'streamable-http', 'mode': 'previsit-staging'}

    atlas.tool(name='atlas_previsit_brief', structured_output=True, annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))(create_brief)
    app = atlas.streamable_http_app()

    async def require_token(request, call_next):
        if request.url.path == '/healthz' and request.method in ('GET', 'HEAD'):
            return JSONResponse({'ok': True}, headers={'Cache-Control': 'no-store', 'X-Atlas-Revision': BRIEF_REVISION})
        if request.url.path != '/mcp':
            return JSONResponse({'error': 'not found'}, status_code=404)
        supplied = [value for name, value in request.scope['headers'] if name == b'authorization']
        if len(supplied) != 1 or not hmac.compare_digest(supplied[0], expected):
            return JSONResponse({'error': 'unauthorized'}, status_code=401, headers={'WWW-Authenticate': 'Bearer', 'Cache-Control': 'no-store'})
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=require_token)
    return app
