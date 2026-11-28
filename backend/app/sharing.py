"""Optional invitation gate for temporary laptop demos.

The invite is independent of provider keys and session ownership. Browser clients
read it from a URL fragment and attach a header; it is never a query parameter.
"""
import hmac

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import settings


async def demo_access_guard(request: Request, call_next):
    expected = settings.demo_access_token
    path = request.url.path
    if expected:
        if path in {"/docs", "/docs/", "/redoc", "/redoc/", "/openapi.json"}:
            return JSONResponse({"detail": "Not found"}, status_code=404, headers={"Cache-Control": "no-store"})
        if path.startswith("/api/") and path != "/api/health":
            supplied = request.headers.get("X-Demo-Access", "")
            if not hmac.compare_digest(supplied.encode(), expected.encode()):
                return JSONResponse({"detail": "Open the complete invitation link to access this demo."},
                                    status_code=403, headers={"Cache-Control": "no-store"})
    return await call_next(request)
