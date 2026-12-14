"""#313 第 2 件：管理者回看頁（match_replay app）的權限與內容。"""
import asyncio

import pytest

from app.apps import _registry
from app.apps.match_replay import handler as H
from app.matching import records as R


class Msg:
    sent = []

    def __init__(self, content="", actions=None, **_):
        self.content, self.actions = content, actions or []

    async def send(self):
        Msg.sent.append(self)
        return self


RUN = {"id": 120, "tenant": "sechome", "initiator": "1515", "project_a": "A", "targets": ["B"],
       "standard_version": "0.1.1", "ranking_config_version": "r1", "created_at": "2026-12-14T11:31:17"}
REC = {"run": RUN, "judgements": [], "answers": [], "events": [
    {"kind": "candidate", "target": "B", "created_at": "2026-12-14T11:31:17"},
    {"kind": "invite", "target": "B", "payload": {"result": "ok", "invite_id": 27}, "created_at": "2026-12-14T11:32:00"}]}


class Runtime:
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []
        self._tools = {"get_match_invite_timeline": {"endpoint": "/matching/invite_timeline"}}

    def is_allowed(self, name):
        return name in self._tools

    async def execute(self, name, args, **kw):
        self.calls.append((name, args))
        if not self.ok:
            return {"status": "error", "reason": "FORBIDDEN"}
        return {"status": "ok", "result": {"data": {"invite": {"id": 27, "status": "accepted"}, "stage": "started",
                "events": [{"action": "respond", "note": "accept", "side": "invitee", "created_at": "2026-12-14T11:34:00"}]}}}


@pytest.fixture
def env(monkeypatch):
    Msg.sent = []
    session = {}
    monkeypatch.setattr(H.cl, "Message", Msg)
    monkeypatch.setattr(H.cl, "user_session", type("S", (), {"get": staticmethod(lambda k, d=None: session.get(k, d))})())

    class Conn:
        pass

    async def connect():
        return Conn()

    async def close(c):
        return None

    async def load_run(conn, run_id, viewer):
        R._require(viewer, RUN["tenant"])
        if run_id != 120:
            raise KeyError(run_id)
        return REC

    async def list_runs(conn, tenant, viewer, limit=100):
        R._require(viewer, tenant)
        return [RUN] if tenant == "sechome" else []

    async def names(runtime, uuids):
        return {"A": "新竹金", "B": "職人雞"}

    monkeypatch.setattr(H.flow, "connect", connect)
    monkeypatch.setattr(H.flow, "_close", close)
    monkeypatch.setattr(H.R, "load_run", load_run)
    monkeypatch.setattr(H.R, "list_runs", list_runs)
    monkeypatch.setattr(H, "_names", names)
    return session


def login(session, role, tenant="sechome", runtime=None):
    session.update({"law_task_identity": {"project": tenant, "user_id": "9"}, "cms_role": role, "cms_runtime": runtime})


def test_normal_user_is_refused_list_and_open(env):
    login(env, "一般使用者")
    asyncio.run(H.handle("", None))
    asyncio.run(H.open_run(120))
    assert all("只限總管理者" in m.content for m in Msg.sent) and len(Msg.sent) == 2


def test_no_sso_identity_is_refused(env):
    asyncio.run(H.handle("", None))
    assert "只限總管理者" in Msg.sent[0].content


def test_sysadmin_lists_runs_with_open_buttons(env):
    login(env, "系統管理者")
    asyncio.run(H.handle("", None))
    m = Msg.sent[0]
    assert "媒合紀錄回看" in m.content and m.actions and m.actions[0].payload == {"run_id": 120}


def test_sysadmin_of_other_site_cannot_open(env):
    login(env, "一般使用者", tenant="yunlin")
    asyncio.run(H.open_run(120))
    assert "只限總管理者" in Msg.sent[0].content


def test_open_run_shows_every_stage_including_cms_follow_ups(env):
    rt = Runtime()
    login(env, "系統管理者", runtime=rt)
    text = asyncio.run(H.open_run(120))
    assert rt.calls == [("get_match_invite_timeline", {"invite_id": 27})]
    for title in ("1. 發起媒合", "2. 候選", "3. 判斷", "4. 排序", "5. 建議卡", "6. 邀請", "7. 邀請 #27 之後（CMS）"):
        assert f"### {title}" in text, title
    assert "受邀方　回覆邀請：願意" in text and "新竹金" in text


def test_cms_refusal_is_shown_not_hidden(env):
    login(env, "系統管理者", runtime=Runtime(ok=False))
    text = asyncio.run(H.open_run(120))
    assert "CMS 紀錄讀不到" in text


def test_missing_run(env):
    login(env, "總管理者")
    asyncio.run(H.open_run(999))
    assert "找不到媒合紀錄 #999" in Msg.sent[0].content


def test_menu_only_for_admins():
    _registry.discover()
    app = _registry.get_by_id("match_replay")
    assert app.admin_only is True
    assert _registry.role_allows(app, {"__admin__": True}) is True
    assert _registry.role_allows(app, {"__admin__": False}) is False
    assert _registry.role_allows(app, None) is False                       # 非 SSO／沒有角色 → 不顯示
    assert _registry.role_allows(_registry.get_by_id("match_analysis"), {"__admin__": False}) is True   # 其他 app 不受影響


def test_set_role_apps_records_role_and_admin_flag(monkeypatch):
    import app.main as M
    store = {}
    monkeypatch.setattr(M.cl, "user_session", type("S", (), {"set": staticmethod(lambda k, v: store.__setitem__(k, v)),
                                                            "get": staticmethod(lambda k, d=None: store.get(k, d))})())
    M._set_role_apps({"role": "系統管理者", "apps": {"regulation_check": True}})
    assert store["cms_role"] == "系統管理者" and store["role_apps"] == {"regulation_check": True, "__admin__": True}
    M._set_role_apps({"role": "一般使用者"})
    assert store["role_apps"] == {"__admin__": False}
    M._set_role_apps(None)                      # 非 SSO：維持原本「不限制」
    assert store["role_apps"] is None and store["cms_role"] is None
