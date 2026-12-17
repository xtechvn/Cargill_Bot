"""Auth endpoints: CMS SSO, me, logout, optional dev-login."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from cuong_agent.auth.nonces import MemoryNonceStore, MongoNonceStore
from cuong_agent.auth.session import (
    ANON_COOKIE,
    ANON_MAX_AGE_S,
    STAFF_COOKIE,
    STAFF_MAX_AGE_S,
    SessionUser,
    load_anon_id,
    load_staff_session,
    safe_next_path,
    sign_anon_id,
    sign_staff_session,
)
from cuong_agent.auth.sso import SsoError, verify_token
from cuong_agent.config import Settings
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.auth")


class MeResponse(BaseModel):
    authenticated: bool
    owner_id: str | None = None
    owner_kind: str | None = None
    name: str | None = None
    uname: str | None = None
    roles: list[str] = Field(default_factory=list)
    mode: str
    cms_login_url: str | None = None


class DevLoginRequest(BaseModel):
    sub: str = "dev-user"
    name: str = "Dev User"
    uname: str = "dev"
    roles: list[str] = Field(default_factory=lambda: ["ADMIN"])


def _is_localhost(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    return host in {"127.0.0.1", "::1", "localhost"} or host.startswith("127.")


def create_auth_router(
    settings: Settings,
    *,
    nonce_store: MemoryNonceStore | MongoNonceStore,
    app_state: dict[str, Any] | None = None,
) -> APIRouter:
    router = APIRouter(tags=["auth"])
    state = app_state if app_state is not None else {}

    def session_secret() -> str:
        return settings.resolve_session_secret()

    def _wants_html(request: Request) -> bool:
        accept = (request.headers.get("accept") or "").lower()
        return "text/html" in accept

    def _sso_fail_html(message: str, login_url: str) -> Any:
        from fastapi.responses import HTMLResponse

        safe_msg = (
            message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        safe_url = login_url.replace('"', "&quot;")
        html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>Đăng nhập CMS thất bại</title>
  <style>
    body {{
      margin: 0; min-height: 100dvh; display: grid; place-items: center;
      font-family: "Be Vietnam Pro", system-ui, sans-serif;
      background: linear-gradient(160deg, #f0f7f3, #e8eef0);
      color: #1f2937; padding: 1.25rem;
    }}
    .card {{
      width: min(28rem, 100%); background: #fff; border-radius: 1rem;
      padding: 1.5rem 1.25rem; box-shadow: 0 12px 32px rgba(15,23,42,.08);
      border: 1px solid #d1d5db;
    }}
    h1 {{ font-size: 1.15rem; margin: 0 0 .5rem; color: #0f3d2e; }}
    p {{ margin: 0 0 1.25rem; line-height: 1.45; color: #4b5563; }}
    a.btn {{
      display: inline-block; text-decoration: none; background: #0f3d2e; color: #fff;
      padding: .7rem 1rem; border-radius: .65rem; font-weight: 600;
    }}
  </style>
</head>
<body>
  <main class="card">
    <h1>Không đăng nhập được</h1>
    <p>{safe_msg}</p>
    <a class="btn" href="{safe_url}">Đăng nhập bằng tài khoản CMS</a>
  </main>
</body>
</html>"""
        return HTMLResponse(html, status_code=401)

    @router.get("/auth/cms")
    async def auth_cms(
        request: Request,
        response: Response,
        token: str = "",
        next: str = "/",
    ) -> Any:
        secret = settings.resolve_sso_secret()
        cms_login = f"{settings.resolve_cms_base_url()}/chatbot/sso?next=/"
        fail_msg = "Đăng nhập CMS không hợp lệ hoặc đã hết hạn"
        if not secret:
            if _wants_html(request):
                return _sso_fail_html("SSO chưa được cấu hình trên chatbot.", cms_login)
            raise HTTPException(503, "SSO chưa cấu hình")
        try:
            claims = await verify_token(token, secret=secret, nonce_store=nonce_store)
        except SsoError as exc:
            log.warning("sso_rejected", code=exc.code)
            if _wants_html(request):
                return _sso_fail_html(fail_msg, cms_login)
            raise HTTPException(401, fail_msg) from exc
        cookie = sign_staff_session(
            session_secret(),
            sub=claims.sub,
            name=claims.name,
            roles=list(claims.roles),
            uname=claims.uname,
        )
        dest = safe_next_path(next)
        redirect = RedirectResponse(url=dest, status_code=302)
        redirect.set_cookie(
            STAFF_COOKIE,
            cookie,
            httponly=True,
            samesite="lax",
            max_age=STAFF_MAX_AGE_S,
            path="/",
        )
        log.info("sso_ok", roles_count=len(claims.roles))
        return redirect

    @router.get("/auth/me", response_model=MeResponse)
    async def auth_me(request: Request, response: Response) -> MeResponse | JSONResponse:
        mode = settings.chat_mode
        cms_login = f"{settings.resolve_cms_base_url()}/chatbot/sso?next=/"
        if mode == "staff":
            user = load_staff_session(
                session_secret(), request.cookies.get(STAFF_COOKIE)
            )
            if user is None:
                # SSO configured → require CMS login; else local/dev open
                if settings.resolve_sso_secret():
                    return MeResponse(
                        authenticated=False,
                        mode=mode,
                        cms_login_url=cms_login,
                    )
                return MeResponse(
                    authenticated=True,
                    owner_id="local-staff",
                    owner_kind="cms",
                    name="Local",
                    roles=[],
                    mode=mode,
                    cms_login_url=cms_login,
                )
            return MeResponse(
                authenticated=True,
                owner_id=user.owner_id,
                owner_kind=user.owner_kind,
                name=user.name,
                uname=user.uname,
                roles=list(user.roles),
                mode=mode,
                cms_login_url=cms_login,
            )
        # driver: ensure anon cookie
        anon = load_anon_id(session_secret(), request.cookies.get(ANON_COOKIE))
        if anon is None:
            anon, signed = sign_anon_id(session_secret())
            resp = JSONResponse(
                content=MeResponse(
                    authenticated=True,
                    owner_id=anon,
                    owner_kind="anon",
                    name="Khách",
                    roles=[],
                    mode=mode,
                ).model_dump()
            )
            resp.set_cookie(
                ANON_COOKIE,
                signed,
                httponly=True,
                samesite="lax",
                max_age=ANON_MAX_AGE_S,
                path="/",
            )
            return resp
        return MeResponse(
            authenticated=True,
            owner_id=anon,
            owner_kind="anon",
            name="Khách",
            roles=[],
            mode=mode,
        )

    @router.post("/auth/logout")
    async def auth_logout(response: Response) -> dict[str, str]:
        response.delete_cookie(STAFF_COOKIE, path="/")
        return {"status": "ok"}

    @router.post("/auth/dev-login")
    async def auth_dev_login(
        request: Request, body: DevLoginRequest, response: Response
    ) -> dict[str, Any]:
        if not settings.chatbot_dev_login:
            raise HTTPException(404, "Not found")
        if not _is_localhost(request):
            raise HTTPException(403, "dev-login chỉ từ localhost")
        cookie = sign_staff_session(
            session_secret(),
            sub=body.sub,
            name=body.name,
            roles=body.roles,
            uname=body.uname,
        )
        response.set_cookie(
            STAFF_COOKIE,
            cookie,
            httponly=True,
            samesite="lax",
            max_age=STAFF_MAX_AGE_S,
            path="/",
        )
        log.info("dev_login_ok")
        return {"status": "ok", "owner_id": body.sub, "name": body.name, "roles": body.roles}

    # stash for tests
    state["nonce_store"] = nonce_store
    return router


def resolve_request_user(request: Request, settings: Settings) -> SessionUser | None:
    secret = settings.resolve_session_secret()
    if settings.chat_mode == "staff":
        return load_staff_session(secret, request.cookies.get(STAFF_COOKIE))
    anon = load_anon_id(secret, request.cookies.get(ANON_COOKIE))
    if anon is None:
        return None
    return SessionUser(owner_id=anon, owner_kind="anon", name="Khách", roles=())
