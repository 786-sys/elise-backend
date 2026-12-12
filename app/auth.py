"""Supabase-issued access-token verification and organization membership."""
from __future__ import annotations
import json
from contextvars import ContextVar
from functools import lru_cache
from typing import Any
import httpx
import jwt
from jwt import PyJWKClient
from fastapi import Depends, Header, HTTPException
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

async def require_authenticated_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    if credentials is None or not credentials.credentials:
        raise HTTPException(401, "Sign in is required", headers={"WWW-Authenticate": "Bearer"})
    return _verify_access_token(credentials.credentials)


async def require_org_member(
    claims: dict = Depends(require_authenticated_user),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-ID"),
):
    # This guard also makes direct unit invocation fail closed without depending on FastAPI injection.
    if not claims or not claims.get("sub"):
        raise HTTPException(401, "Sign in is required", headers={"WWW-Authenticate": "Bearer"})
    from app.main import database_engine
    if database_engine.dialect != "postgresql":
        raise HTTPException(503, "Organization authentication requires DATABASE_URL connected to Supabase PostgreSQL; SQLite is local-demo only")

    # Establish the verified user identity before reading memberships. The RLS policy
    # on organization_members intentionally permits a user to read their own memberships.
    auth_context = {"sub": claims["sub"], "role": "authenticated"}
    auth_token = database_auth_context.set(auth_context)
    org_token = None
    try:
        with database_engine.connect() as conn:
            memberships = conn.execute(
                "SELECT om.organization_id, om.role, om.status, o.name AS organization_name, o.slug "
                "FROM public.organization_members om "
                "JOIN public.organizations o ON o.id = om.organization_id "
                "WHERE om.user_id = ? AND om.status = 'active' ORDER BY om.created_at",
                (claims["sub"],),
            ).fetchall()

        if not memberships:
            raise HTTPException(403, "Your account is not a member of an active Elise organization. Ask an organization owner for an invitation.")

        if x_organization_id:
            membership = next(
                (item for item in memberships if str(item["organization_id"]) == x_organization_id),
                None,
            )
            if membership is None:
                raise HTTPException(403, "You are not an active member of the selected organization.")
        elif len(memberships) == 1:
            membership = memberships[0]
        else:
            raise HTTPException(
                409,
                "Your account belongs to multiple organizations. Select one and send its ID in the X-Organization-ID header.",
            )

        org_token = database_org_context.set(str(membership["organization_id"]))
        yield {
            **claims,
            "organization_id": membership["organization_id"],
            "organization_role": membership["role"],
            "organization_name": membership["organization_name"],
            "organization_slug": membership["slug"],
        }
    finally:
        if org_token is not None:
            database_org_context.reset(org_token)
        database_auth_context.reset(auth_token)



def require_roles(*allowed_roles: str):
    """Build a dependency that enforces organization-level write permissions."""
    async def _role_guard(member: dict = Depends(require_org_member)):
        if member.get("organization_role") not in allowed_roles:
            raise HTTPException(403, "Your organization role does not permit this action")
        return member
    return _role_guard
