import asyncio
import pytest
from fastapi import HTTPException
from app.auth import _verify_access_token, require_org_member, require_roles


def test_missing_supabase_bearer_token_is_rejected():
    async def run():
        with pytest.raises(HTTPException) as exc:
            async for _ in require_org_member(None):
                pass
        assert exc.value.status_code == 401
    asyncio.run(run())


def test_unsupported_jwt_algorithm_is_rejected(monkeypatch):
    import app.auth as auth
    class Settings:
        supabase_url = "https://example.supabase.co"
        supabase_publishable_key = None
        supabase_jwt_audience = "authenticated"
    monkeypatch.setattr(auth, "get_settings", lambda: Settings())
    token = "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.eyJzdWIiOiJ1c2VyIn0."
    with pytest.raises(HTTPException) as exc:
        _verify_access_token(token)
    assert exc.value.status_code == 401


def test_viewer_cannot_use_write_role_guard():
    dependency = require_roles("owner", "admin", "manager", "agent")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dependency({"organization_role": "viewer"}))
    assert exc.value.status_code == 403
