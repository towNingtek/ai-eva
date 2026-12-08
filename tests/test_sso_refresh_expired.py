"""refresh token 過期／被拒時不要假裝自癒（2026-12-08：8 天前的 session 每次都 401）。"""
import asyncio
import base64
import json
import time
from types import SimpleNamespace

import pytest

from app.surfaces import sso


def _tok(exp):
    body = base64.urlsafe_b64encode(json.dumps({"exp": exp, "typ": "ai-eva-refresh"}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_refresh_expired_reads_exp():
    assert sso._refresh_expired(_tok(time.time() - 60))
    assert not sso._refresh_expired(_tok(time.time() + 3600))
    assert not sso._refresh_expired("garbage")


class Boom401(Exception):
    response = SimpleNamespace(status_code=401)


class Boom500(Exception):
    response = SimpleNamespace(status_code=500)


@pytest.fixture
def session(monkeypatch):
    state = {"executed": []}

    async def get_sso_session(sid, allow_expired=False):
        return {"session_id": sid, "identity": {"issuer": "tplanet-cms", "tenant_id": "dev"},
                "manifest": {"tools": []}, "refresh_token": state["rt"], "expired": True}

    class Conn:
        async def execute(self, *a):
            state["executed"].append(a)

        async def close(self):
            pass

    async def connect():
        return Conn()

    monkeypatch.setattr(sso, "get_sso_session", get_sso_session)
    monkeypatch.setattr(sso, "_connect", connect)
    monkeypatch.setattr(sso, "_DATABASE_URL", "postgresql://x")
    monkeypatch.setattr(sso, "ToolRuntime", lambda m: ("runtime", m))
    return state


def test_401_from_cms_means_reenter(session, monkeypatch):
    session["rt"] = _tok(time.time() + 3600)
    monkeypatch.setattr(sso.issuers, "refresh_manifest", lambda *a, **k: (_ for _ in ()).throw(Boom401()))
    assert asyncio.run(sso.refresh_sso_session("abc")) is None
    assert session["executed"] == []                       # 不延長過期 session


def test_expired_refresh_token_means_reenter(session, monkeypatch):
    session["rt"] = _tok(time.time() - 60)
    monkeypatch.setattr(sso.issuers, "refresh_manifest", lambda *a, **k: (_ for _ in ()).throw(Boom500()))
    assert asyncio.run(sso.refresh_sso_session("abc")) is None


def test_transient_error_still_degrades(session, monkeypatch):
    """CMS 暫時錯誤（非 401、refresh 未過期）→ 維持原本的降級行為（#100 B）。"""
    session["rt"] = _tok(time.time() + 3600)
    monkeypatch.setattr(sso.issuers, "refresh_manifest", lambda *a, **k: (_ for _ in ()).throw(Boom500()))
    out = asyncio.run(sso.refresh_sso_session("abc"))
    assert out and out["degraded"] is True


def test_expired_message_in_four_languages():
    from app.matching import i18n as mi
    assert "返回 Second Home" in mi.msg("sso.expired", "zh")
    for lang in ("en", "ja", "ko"):
        assert "Second Home" in mi.msg("sso.expired", lang)
