"""媒合入口（ai-eva#237）：改名「尋找媒合夥伴」排第一、舊版「即將下線」排最後；
CMS 帶 /sso/handoff?open=<app_id>[&a=<uuid>] → eva_open cookie → 開場自動開啟並預選 A（只生效一次）。
"""
import asyncio
import importlib
import json
import re
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.apps import _registry
from app.apps.match_analysis import handler, task
from app.auth import issuers
from app.i18n import app_label
from app.surfaces import sso

# ── (a) 四語名稱 ────────────────────────────────────────────────

LABELS = {
    "match_analysis": {"zh": "尋找媒合夥伴", "en": "Find matching partners",
                       "ja": "マッチング相手を探す", "ko": "매칭 파트너 찾기"},
    "project_match": {"zh": "舊版媒合（即將下線）", "en": "Legacy matching (retiring)",
                      "ja": "旧マッチング（終了予定）", "ko": "이전 매칭(종료 예정)"},
}


@pytest.mark.parametrize("app_id", sorted(LABELS))
@pytest.mark.parametrize("lang", ["zh", "en", "ja", "ko"])
def test_app_label_four_languages(app_id, lang):
    assert app_label(app_id, lang=lang) == LABELS[app_id][lang]


def test_meta_badges():
    assert _registry.get_by_id("match_analysis").badge == "new"
    assert _registry.get_by_id("project_match").badge == "legacy"


# ── (b) 工具列順序 ──────────────────────────────────────────────

def test_toolbar_order_new_first_legacy_last():
    ids = [a.id for a in _registry.menu_apps()]
    assert ids[0] == "match_analysis"
    assert ids[-1] == "project_match"
    # 啟用矩陣過濾後順序不變
    enabled = set(ids)
    assert [a.id for a in _registry.filter_enabled(_registry.menu_apps(), enabled)
            ][0] == "match_analysis"


def test_toolbar_actions_carry_css_hook_ids(monkeypatch):
    """按鈕 DOM id＝eva-app-<app_id>-…（public/custom.css 靠它掛「新」徽章／弱化舊版）。"""
    from app import main
    a = _registry.get_by_id("match_analysis")
    assert main._action_id(a).startswith("eva-app-match_analysis-")
    css = open("public/custom.css", encoding="utf-8").read()
    assert 'button[id^="eva-app-match_analysis-"]::after' in css and 'content: "新"' in css
    assert re.search(r'button\[id\^="eva-app-project_match-"\]\s*\{[^}]*dashed', css)


# ── (c) handoff 帶 open／a → cookie；未註冊或沒權限 → 忽略 ─────────

ISSUER_ID = "tplanet-cms"
KID = "test-kid-237"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def jwks():
    url = issuers.ISSUERS[ISSUER_ID]["jwks_url"]
    saved = issuers._JWKS_CACHE.get(url)
    issuers._JWKS_CACHE[url] = {"keys": {KID: _KEY.public_key()}, "exp": time.time() + 3600}
    yield
    if saved is None:
        issuers._JWKS_CACHE.pop(url, None)
    else:
        issuers._JWKS_CACHE[url] = saved


def _token() -> str:
    claims = {"iss": ISSUER_ID, "aud": "ai-eva", "exp": int(time.time()) + 300,
              "tenant_id": "nantou-gov", "user_id": 7, "email": "u@example.com"}
    return jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": KID})


class _FakeConn:
    async def execute(self, *a):
        return "OK"

    async def close(self):
        pass


def _client(monkeypatch, manifest, enabled=None):
    mod = importlib.import_module("app.surfaces.sso")
    monkeypatch.setenv("CHAINLIT_AUTH_SECRET", "test-secret-237-" + "x" * 32)

    async def _connect():
        return _FakeConn()

    async def _enabled(project):
        return enabled

    from app.projects import registry as project_registry
    monkeypatch.setattr(mod, "_DATABASE_URL", "postgresql://fake/db")
    monkeypatch.setattr(mod, "_connect", _connect)
    monkeypatch.setattr(mod.issuers, "fetch_manifest", lambda *a, **k: manifest)
    monkeypatch.setattr(project_registry, "get_enabled_apps", _enabled)
    from fastapi.testclient import TestClient
    return TestClient(mod.fastapi_app)


def _set_cookie(resp, name):
    for h in resp.headers.get_list("set-cookie"):
        if h.startswith(name + "="):
            return h
    return None


def _open_value(resp):
    raw = _set_cookie(resp, sso.OPEN_COOKIE)
    assert raw is not None
    m = re.match(r"eva_open=([^;]*)", raw)
    value = m.group(1)
    if not value or value == '""' or "Max-Age=0" in raw:
        return None
    if value.startswith('"'):
        value = json.loads(value)
    return json.loads(unquote(value))


UUID_A = "11111111-2222-3333-4444-555555555555"


def test_handoff_with_open_and_a_sets_cookie(monkeypatch, jwks):
    c = _client(monkeypatch, {"tools": []})
    resp = c.get("/sso/handoff", params={"token": _token(), "open": "match_analysis", "a": UUID_A},
                 follow_redirects=False)
    assert resp.status_code == 303
    raw = _set_cookie(resp, sso.OPEN_COOKIE)
    assert "HttpOnly" in raw and "Max-Age" in raw
    data = _open_value(resp)
    assert data["app"] == "match_analysis" and data["a"] == UUID_A and data["n"]


def test_handoff_html_interstitial_keeps_open_and_a(monkeypatch, jwks):
    c = _client(monkeypatch, {"tools": []})
    resp = c.get("/sso/handoff", params={"token": _token(), "open": "match_analysis", "a": UUID_A},
                 headers={"accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 200
    assert "open=match_analysis" in resp.text and UUID_A in resp.text


def test_handoff_without_open_clears_cookie(monkeypatch, jwks):
    c = _client(monkeypatch, {"tools": []})
    resp = c.get("/sso/handoff", params={"token": _token()}, follow_redirects=False)
    assert resp.status_code == 303
    assert _open_value(resp) is None


@pytest.mark.parametrize("open_id", ["no_such_app", "../etc", "<script>", "x" * 200])
def test_handoff_unknown_app_is_ignored(monkeypatch, jwks, open_id):
    c = _client(monkeypatch, {"tools": []})
    resp = c.get("/sso/handoff", params={"token": _token(), "open": open_id}, follow_redirects=False)
    assert resp.status_code == 303                     # 轉址照常
    assert _open_value(resp) is None


def test_handoff_role_denied_app_is_ignored(monkeypatch, jwks):
    c = _client(monkeypatch, {"tools": [], "apps": {"match_analysis": False}})
    resp = c.get("/sso/handoff", params={"token": _token(), "open": "match_analysis", "a": UUID_A},
                 follow_redirects=False)
    assert resp.status_code == 303
    assert _open_value(resp) is None


def test_handoff_app_not_enabled_for_project_is_ignored(monkeypatch, jwks):
    c = _client(monkeypatch, {"tools": []}, enabled={"project_match"})
    resp = c.get("/sso/handoff", params={"token": _token(), "open": "match_analysis"}, follow_redirects=False)
    assert _open_value(resp) is None


def test_resolve_open_rules():
    assert sso.resolve_open("match_analysis", UUID_A, {}, None) == {"app": "match_analysis", "a": UUID_A}
    assert sso.resolve_open("project_match", UUID_A, {}, None) == {"app": "project_match"}   # a 只給新版媒合
    assert sso.resolve_open("match_analysis", "bad uuid!", {}, None) == {"app": "match_analysis"}
    assert sso.resolve_open("no_such_app", None, {}, None) is None
    assert sso.resolve_open(None, None, {}, None) is None
    assert sso.resolve_open("match_analysis", None, {"apps": {"match_analysis": False}}, None) is None
    assert sso.resolve_open("match_analysis", None, {"apps": {"match_analysis": True}}, None) == {"app": "match_analysis"}


# ── (d) 開場讀 open → 開啟該工具；讀 a → 只在 A 可發起時預選 ──────────

def _cookie_header(intent):
    return f"other=1; {sso.OPEN_COOKIE}={sso.encode_open(intent)}"


def test_opening_reads_cookie_and_opens_that_app(monkeypatch):
    from app import main
    opened = []

    async def fake_open(app_id, preselect_a=None):
        opened.append((app_id, preselect_a))

    monkeypatch.setattr(main, "_open_app_by_id", fake_open)
    monkeypatch.setattr(main, "_session_cookie", lambda: _cookie_header({"app": "match_analysis", "a": UUID_A}))
    got = asyncio.run(main._auto_open_from_cookie())
    assert got == {"app": "match_analysis", "a": UUID_A}
    assert opened == [("match_analysis", UUID_A)]


def test_opening_without_cookie_opens_nothing(monkeypatch):
    from app import main
    opened = []

    async def fake_open(app_id, preselect_a=None):
        opened.append(app_id)

    monkeypatch.setattr(main, "_open_app_by_id", fake_open)
    monkeypatch.setattr(main, "_session_cookie", lambda: "foo=bar")
    assert asyncio.run(main._auto_open_from_cookie()) is None
    assert opened == []


def test_open_app_by_id_passes_preselect_only_to_match(monkeypatch):
    """_open_app_by_id 等同按工具鈕；預選 A 放進 session 給 match_analysis 的面板。"""
    from app import main
    store, handled = {}, []

    class Msg:
        def __init__(self, content="", **_):
            self.content = content

        async def send(self):
            return self

    async def guard(app):
        return True

    async def handle(app, text, anchor):
        handled.append((app.id, store.get(main.MATCH_PRESELECT_KEY)))

    monkeypatch.setattr(main.cl, "Message", Msg)
    monkeypatch.setattr(main.cl, "user_session", SimpleNamespace(set=store.__setitem__, get=store.get))
    monkeypatch.setattr(main, "_guard_app", guard)
    monkeypatch.setattr(main, "_handle_app", handle)
    asyncio.run(main._open_app_by_id("match_analysis", preselect_a=UUID_A))
    asyncio.run(main._open_app_by_id("project_match", preselect_a=UUID_A))
    assert handled == [("match_analysis", UUID_A), ("project_match", None)]
    assert main.MATCH_PRESELECT_KEY == task.PRESELECT_KEY


class CMS:
    """假 CMS（有 manifest）：mine＝我的案，initiable＝本站可發起。"""

    def __init__(self, mine, initiable):
        self.mine, self.initiable = list(mine), list(initiable)

    def is_allowed(self, name):
        return True

    async def execute(self, name, args, confirmed=False):
        if name == "list_my_projects":
            return {"status": "ok", "result": {"data": {"projects": self.mine}}}
        if name == handler.INITIABLE_TOOL:
            items = [{"uuid": u, "name": f"本站 {u}"} for u in self.initiable]
            return {"status": "ok", "result": {"data": {"count": len(items), "items": items}}}
        return {"status": "ok", "result": {"data": {"name": f"專案 {args['uuid']}", "philosophy": ""}}}


@pytest.fixture
def tenv(monkeypatch, tmp_path):
    monkeypatch.setattr(task, "TASK_DIR", tmp_path)
    task._ACTIVE.clear()
    pushes = []

    async def acall(args):
        pushes.append(args)

    monkeypatch.setattr(task.cl, "CopilotFunction",
                        lambda name, args: SimpleNamespace(acall=lambda: acall(args)))
    path = task.scope_path({"issuer": "cms", "project": "dev", "user_id": 1}, "thread-237")
    return SimpleNamespace(path=path, pushes=pushes)


async def _settle(path):
    for _ in range(50):
        worker = task._ACTIVE.get(path)
        if worker is None:
            return
        await worker


def _open(tenv, cms, pre):
    async def go():
        await task.open_task(tenv.path, cms, preselect_a=pre)
        await _settle(tenv.path)
        return task._load(tenv.path)
    return asyncio.run(go())


def test_preselect_a_when_initiable(tenv):
    t = _open(tenv, CMS(mine=["x", "y"], initiable=["a1", "a2"]), "a2")
    assert t["status"] == "select"
    assert t["a"] == "a2"
    assert tenv.pushes[-1]["matchTask"]["a"] == "a2"      # 推給面板的快照帶 a → 面板預選


def test_preselect_ignored_when_not_initiable(tenv):
    t = _open(tenv, CMS(mine=["x", "y"], initiable=["a1", "a2"]), "x")   # 我的案，但本站不可發起
    assert t["status"] == "select"
    assert t["a"] is None


def test_preselect_applies_to_resumed_select_task(tenv):
    cms = CMS(mine=["x"], initiable=["a1", "a2"])
    assert _open(tenv, cms, None)["a"] is None
    assert _open(tenv, cms, "a1")["a"] == "a1"
    assert _open(tenv, cms, "zzz")["a"] == "a1"             # 不合格的 a 不覆蓋


def test_open_from_tool_takes_preselect_once(monkeypatch):
    store = {task.PRESELECT_KEY: UUID_A}
    monkeypatch.setattr(task, "_session_get", store.get)
    monkeypatch.setattr(task.cl, "user_session", SimpleNamespace(set=store.__setitem__, get=store.get))
    assert task.take_preselect() == UUID_A
    assert task.take_preselect() is None


# ── (e) open 只生效一次 ─────────────────────────────────────────

def test_open_cookie_consumed_only_once():
    header = _cookie_header({"app": "match_analysis", "a": UUID_A})
    assert sso.consume_open(header) == {"app": "match_analysis", "a": UUID_A}
    assert sso.consume_open(header) is None             # 同一 cookie 重整／重連不再開
    assert sso.consume_open(_cookie_header({"app": "match_analysis"})) == {"app": "match_analysis"}  # 新 handoff 新 nonce


def test_auto_open_runs_once_per_cookie(monkeypatch):
    from app import main
    opened = []

    async def fake_open(app_id, preselect_a=None):
        opened.append(app_id)

    header = _cookie_header({"app": "match_analysis"})
    monkeypatch.setattr(main, "_open_app_by_id", fake_open)
    monkeypatch.setattr(main, "_session_cookie", lambda: header)
    asyncio.run(main._auto_open_from_cookie())
    asyncio.run(main._auto_open_from_cookie())
    assert opened == ["match_analysis"]


def test_bad_cookie_values_ignored():
    for bad in ["", "eva_open=", "eva_open=%7Bnot-json", 'eva_open=%5B1%2C2%5D', "eva_open=%7B%22app%22%3A1%7D"]:
        assert sso.consume_open(bad) is None


# ── (f) 工具選單送出的標籤字＝點工具（不是回答） ─────────────────────

def test_tool_menu_label_opens_task_like_button(monkeypatch):
    """custom.js 把選單項目的標籤（各語言）當訊息送出；要和按鈕一樣開星球，不能掉進舊選案流程。"""
    from app.apps.match_analysis import handler
    opened, texts = [], []

    async def fake_open():
        opened.append(True)
        return True

    async def fake_on_text(text):
        texts.append(text)
        return True

    monkeypatch.setattr(task, "open_from_tool", fake_open)
    monkeypatch.setattr(task, "on_text", fake_on_text)
    for label in ("尋找媒合夥伴", "Find matching partners", "マッチング相手を探す", "매칭 파트너 찾기", ""):
        asyncio.run(handler.handle(label, None))
    assert len(opened) == 5 and texts == []
    asyncio.run(handler.handle("我們有竹編老師", None))      # 真正的回答照舊交給 on_text
    assert texts == ["我們有竹編老師"] and len(opened) == 5


# ── (g) 補問寫回後的專案頁連結：只用通行證驗過的返回網址 ─────────────────────

def test_project_page_url_from_verified_return(monkeypatch):
    ident = {"return": {"url": "https://dev.sechome.cc/backend/cms_agent", "label": "Second Home"}}
    monkeypatch.setattr(task, "_session_get", lambda k: ident if k == "law_task_identity" else None)
    assert task.project_page_url("75850710") == "https://dev.sechome.cc/backend/cms_plan_info/75850710"
    assert task.project_page_url("a/b?c") == "https://dev.sechome.cc/backend/cms_plan_info/a%2Fb%3Fc"
    snap = task.snapshot({"readiness": {"a": "75850710", "state": "ready"}})
    assert snap["readiness"]["page"] == "https://dev.sechome.cc/backend/cms_plan_info/75850710"


def test_project_page_url_absent_without_return(monkeypatch):
    for ident in (None, {}, {"return": None}, {"return": {"url": "http://insecure.example/x"}}):
        monkeypatch.setattr(task, "_session_get", lambda k, i=ident: i if k == "law_task_identity" else None)
        assert task.project_page_url("75850710") is None
        assert "page" not in task.snapshot({"readiness": {"a": "75850710"}})["readiness"]


# ── (h) 補問寫回：留撤回資料、寫入／撤回後重判四項 ─────────────────────

class PhilCMS:
    """假 CMS：記住計畫理念，append／undo 照 CMS 規則（來源標註＋補充，只撤最後那段）。"""
    NOTE = "【補充｜來源：AI-Eva 媒合補問，u 於 2026-11-24 23:00 確認附加】"

    def __init__(self, phil=""):
        self.phil, self.calls = phil, []

    def is_allowed(self, name):
        return True

    async def execute(self, name, args, confirmed=False):
        self.calls.append(name)
        if name == "list_my_projects":
            return {"status": "ok", "result": {"data": {"projects": [{"uuid": "a1", "name": "A"}]}}}
        if name == "get_project_info":
            return {"status": "ok", "result": {"data": {"uuid": args["uuid"], "name": "A", "philosophy": self.phil}}}
        if name == "append_philosophy":
            block = f"{self.NOTE}\n{args['supplement']}"
            self.phil = f"{self.phil}\n\n{block}" if self.phil else block
            return {"status": "ok", "result": {"data": {"uuid": args["uuid"], "philosophy": self.phil,
                                                        "note": self.NOTE, "supplement": args["supplement"]}}}
        if name == "undo_philosophy_append":
            block = f"{args['note']}\n{args['supplement']}"
            if self.phil.endswith("\n\n" + block):
                self.phil = self.phil[: -len("\n\n" + block)]
            elif self.phil == block:
                self.phil = ""
            else:
                return {"status": "error", "reason": "HTTP 409: {\"code\": \"NOT_LAST_APPEND\"}"}
            return {"status": "ok", "result": {"data": {"philosophy": self.phil}}}
        return {"status": "ok", "result": {"data": {}}}


def _ready_task(tenv, readiness):
    t = task._new_task()
    t.update({"status": "select", "projects": [{"uuid": "a1", "name": "A"}], "initiable": ["a1"], "readiness": readiness})
    task._save(tenv.path, t)
    return t


def test_answer_keeps_undo_and_rechecks(tenv, monkeypatch):
    monkeypatch.setattr(task.handler, "judge_project", lambda info, llm: {"capabilities": {}})
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("原本的理念")
    t = _ready_task(tenv, {"a": "a1", "state": "ready", "complete": False,
                           "items": [{"key": "scale", "state": "missing"}], "questions": []})
    data = {"a": "a1", "key": "scale", "answer": "一年期計畫", "consent": True, "task_id": t["task_id"]}
    asyncio.run(task._ready_answer_and_report(tenv.path, t, cms, data))
    r = task._load(tenv.path)["readiness"]
    assert r["saved"] == {"scale": "ok"} and r["saved_text"]["scale"] == "規模與時間：一年期計畫"
    assert r["undo"]["scale"] == {"note": PhilCMS.NOTE, "supplement": "規模與時間：一年期計畫"}
    assert r.get("rechecked") is True                                   # 寫入後用新理念重判
    assert {i["key"]: i["state"] for i in r["items"]}["scale"] == "ok"  # 「一年期」→ 規模與時間足夠
    assert cms.phil.startswith("原本的理念\n\n")

    # 撤回 → CMS 回到原文、清掉寫回紀錄、再重判
    asyncio.run(task._ready_undo(tenv.path, t, cms, {"a": "a1", "key": "scale", "task_id": t["task_id"]}))
    r = task._load(tenv.path)["readiness"]
    assert cms.phil == "原本的理念"
    assert "scale" not in (r.get("saved") or {}) and "scale" not in (r.get("undo") or {})
    assert r["undone"] == {"scale": "ok"}
    assert {i["key"]: i["state"] for i in r["items"]}["scale"] == "missing"


def test_undo_refused_when_not_last(tenv, monkeypatch):
    monkeypatch.setattr(task.handler, "judge_project", lambda info, llm: {"capabilities": {}})
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("原文")
    t = _ready_task(tenv, {"a": "a1", "state": "ready", "complete": False, "items": [], "questions": []})
    for key, ans in (("scale", "一年期計畫"), ("collab", "共同辦活動")):
        asyncio.run(task._ready_answer_and_report(tenv.path, t, cms,
                                                  {"a": "a1", "key": key, "answer": ans, "consent": True, "task_id": t["task_id"]}))
    before = cms.phil
    asyncio.run(task._ready_undo(tenv.path, t, cms, {"a": "a1", "key": "scale", "task_id": t["task_id"]}))
    r = task._load(tenv.path)["readiness"]
    assert cms.phil == before                                            # 不是最後一段 → 什麼都不動
    assert r["undone"] == {"scale": "not_last"} and r["saved"]["scale"] == "ok"


def test_ready_undo_is_a_known_action():
    assert "ready_undo" in task.ACTIONS


def test_rechecking_flag_cleared_even_when_judge_fails(tenv, monkeypatch):
    def boom(info, llm):
        raise RuntimeError("LLM down")
    monkeypatch.setattr(task.handler, "judge_project", boom)
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("原文")
    t = _ready_task(tenv, {"a": "a1", "state": "ready", "complete": False,
                           "items": [{"key": "scale", "state": "missing"}], "questions": []})
    asyncio.run(task._ready_answer_and_report(tenv.path, t, cms,
                                              {"a": "a1", "key": "scale", "answer": "一年期計畫", "consent": True, "task_id": t["task_id"]}))
    r = task._load(tenv.path)["readiness"]
    assert r["saved"] == {"scale": "ok"} and r["rechecking"] is False      # 重判失敗也不會卡在「重新檢查中」
    assert {i["key"]: i["state"] for i in r["items"]}["scale"] == "missing"  # 維持原本的四項
    pushed = [p["matchTask"]["readiness"].get("rechecking") for p in tenv.pushes if p["matchTask"].get("readiness")]
    assert True in pushed and pushed[-1] is False


# ── (i) 接回同一個對話：計畫理念改過就重判，沒改就沿用（yillkid 2026-11-30） ──────────

def _wait_ready(path):
    async def go():
        for _ in range(100):
            r = (task._load(path) or {}).get("readiness") or {}
            if r.get("state") == "ready" and not task._BACKGROUND:
                return r
            await asyncio.sleep(0.01)
        return r
    return go


def test_resumed_readiness_rechecks_when_philosophy_changed(tenv, monkeypatch):
    calls = []
    monkeypatch.setattr(task.handler, "judge_project", lambda info, llm: calls.append(info["philosophy_text"]) or {"capabilities": {}})
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("我們需要專業人才，預計長期經營。")
    t = _ready_task(tenv, None)
    t["readiness"] = None
    task._save(tenv.path, t)
    task._READY_CACHE.clear()

    async def first():
        await task.check_readiness(tenv.path, task._load(tenv.path), cms, "a1")
        return await _wait_ready(tenv.path)()
    r1 = asyncio.run(first())
    assert {i["key"]: i["state"] for i in r1["items"]}["scale"] == "ok" and r1.get("fp")
    assert len(calls) == 1

    # 同一對話、理念沒改 → 沿用，不再呼叫判斷
    task._READY_CACHE.clear()          # 模擬服務重啟（只剩對話裡存的結果）
    async def again():
        await task.check_readiness(tenv.path, task._load(tenv.path), cms, "a1")
        return await _wait_ready(tenv.path)()
    asyncio.run(again())
    assert len(calls) == 1

    # 理念被清空（CMS 端改了）→ 接回時重判，不顯示舊的「足夠」
    cms.phil = ""
    task._READY_CACHE.clear()
    r3 = asyncio.run(again())
    assert len(calls) == 2
    assert {i["key"]: i["state"] for i in r3["items"]} == {"offer": "missing", "need": "missing", "scale": "missing", "collab": "missing", "issue": "missing"}


def test_resumed_readiness_without_fingerprint_is_rechecked(tenv, monkeypatch):
    """舊版存下的結果沒有指紋 → 一律重判一次。"""
    calls = []
    monkeypatch.setattr(task.handler, "judge_project", lambda info, llm: calls.append(1) or {"capabilities": {}})
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("")
    _ready_task(tenv, {"a": "a1", "state": "ready", "complete": False,
                       "items": [{"key": "need", "state": "ok"}, {"key": "scale", "state": "ok"}], "questions": []})
    task._READY_CACHE.clear()

    async def go():
        await task.check_readiness(tenv.path, task._load(tenv.path), cms, "a1")
        return await _wait_ready(tenv.path)()
    r = asyncio.run(go())
    assert calls == [1] and {i["key"]: i["state"] for i in r["items"]}["need"] == "missing"


def test_open_task_rechecks_stale_readiness_on_resume(tenv, monkeypatch):
    """重新整理同一個對話：面板不會再問 readiness，伺服器接回時要自己發現理念改了並重判。"""
    calls = []
    monkeypatch.setattr(task.handler, "judge_project", lambda info, llm: calls.append(1) or {"capabilities": {}})
    monkeypatch.setattr(task.handler, "_default_llm", lambda: None)
    cms = PhilCMS("我們預計長期經營。")
    old = {"a": "a1", "state": "ready", "complete": False, "fp": task._phil_fp(""),
           "items": [{"key": "scale", "state": "missing"}], "questions": []}
    _ready_task(tenv, old)
    task._READY_CACHE.clear()

    async def go():
        await task.open_task(tenv.path, cms)
        return await _wait_ready(tenv.path)()
    r = asyncio.run(go())
    assert calls == [1] and r["fp"] == task._phil_fp("我們預計長期經營。")
    assert {i["key"]: i["state"] for i in r["items"]}["scale"] == "ok"

    # 理念沒變 → 接回不再重判
    async def again():
        await task.open_task(tenv.path, cms)
        for _ in range(50):
            if not task._BACKGROUND:
                break
            await asyncio.sleep(0.01)
    asyncio.run(again())
    assert calls == [1]
