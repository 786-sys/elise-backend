"""Supabase-issued access-token verification and organization membership."""
from __future__ import annotations
import json
from contextvars import ContextVar
from functools import lru_cache
from typing import Any
import httpx
import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.config import get_settings
from app.services.db import database_auth_context, database_org_context

_bearer = HTTPBearer(auto_error=False)
_jwks_clients: dict[str, PyJWKClient] = {}

def _verify_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    if not settings.supabase_url:
        raise HTTPException(503, "Supabase Auth is not configured on the server")
    try:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if algorithm in {"ES256", "RS256", "EdDSA"}:
            jwks_url = settings.supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
            client = _jwks_clients.setdefault(jwks_url, PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=600))
            signing_key = client.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, signing_key.key, algorithms=[algorithm], audience=settings.supabase_jwt_audience, issuer=settings.supabase_url.rstrip("/") + "/auth/v1", options={"require": ["exp", "iat", "sub", "iss", "aud"]})
        elif algorithm == "HS256":
            # Legacy symmetric projects: ask Supabase Auth to validate the token; never invent/store a JWT secret.
            if not settings.supabase_publishable_key:
                raise HTTPException(503, "Set SUPABASE_PUBLISHABLE_KEY to verify legacy HS256 tokens")
            response = httpx.get(settings.supabase_url.rstrip("/") + "/auth/v1/user", headers={"apikey": settings.supabase_publishable_key, "Authorization": f"Bearer {token}"}, timeout=8)
            if response.status_code != 200:
                raise HTTPException(401, "Invalid or expired Supabase session")
            user = response.json()
            claims = {"sub": user["id"], "email": user.get("email"), "role": "authenticated", "iss": settings.supabase_url.rstrip("/") + "/auth/v1", "aud": settings.supabase_jwt_audience}
        else:
            raise HTTPException(401, "Unsupported Supabase token signing algorithm")
        if claims.get("role") != "authenticated":
            raise HTTPException(403, "A signed-in user session is required")
        return claims
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(401, "Invalid or expired Supabase access token") from exc

async def require_org_member(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    if credentials is None or not credentials.credentials:
        raise HTTPException(401, "Sign in is required", headers={"WWW-Authenticate": "Bearer"})
    claims = _verify_access_token(credentials.credentials)
    from app.main import database_engine
    if database_engine.dialect != "postgresql":
        raise HTTPException(503, "Organization authentication requires DATABASE_URL connected to Supabase PostgreSQL; SQLite is local-demo only")
    with database_engine.connect() as conn:
        membership = conn.execute(
            "SELECT om.organization_id, om.role, om.status, o.name AS organization_name "
            "FROM public.organization_members om JOIN public.organizations o ON o.id = om.organization_id "
            "WHERE om.user_id = ? AND om.status = 'active' ORDER BY om.created_at LIMIT 1",
            (claims["sub"],),
        ).fetchone()
    if not membership:
        raise HTTPException(403, "Your account is not a member of an active Elise organization. Ask an organization owner for an invitation.")
    context = {"sub": claims["sub"], "role": "authenticated", "organization_id": membership["organization_id"]}
    # Bind both the verified Supabase identity and the selected tenant to this request.
    # The database adapter applies these as transaction-local settings for every query.
    org_token = database_org_context.set(str(membership["organization_id"]))
    auth_token = database_auth_context.set(context)
    try:
        yield {**claims, "organization_id": membership["organization_id"], "organization_role": membership["role"], "organization_name": membership["organization_name"]}
    finally:
        database_auth_context.reset(auth_token)
        database_org_context.reset(org_token)



def require_roles(*allowed_roles: str):
    """Build a dependency that enforces organization-level write permissions."""
    async def _role_guard(member: dict = Depends(require_org_member)):
        if member.get("organization_role") not in allowed_roles:
            raise HTTPException(403, "Your organization role does not permit this action")
        return member
    return _role_guard
