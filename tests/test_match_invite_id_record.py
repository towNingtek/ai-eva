"""#313 第 1 件：寄出邀請時，媒合紀錄的 invite 事件記下 CMS 邀請 id（讓 CMS 之後的紀錄串得起來）。"""
import asyncio

import pytest

from app.matching import flow
from app.apps.match_analysis import task


CMS_OK = {"status": "ok", "result": {"data": {"record": {"id": 9}, "invite": {"id": 27, "status": "pending"}}}}


@pytest.mark.parametrize("res, want", [
    (CMS_OK, 27),
    ({"status": "ok", "result": {"record": {}, "invite": {"id": "31"}}}, 31),   # 沒有 data 包一層也認得
    ({"status": "ok", "result": {"data": {"record": {}, "invite": None}}}, None),  # CMS 沒建邀請（例如重複）
    ({"status": "error", "reason": "x"}, None),
    ({"status": "ok", "result": {"data": {"invite": {"id": True}}}}, None),
    (None, None),
])
def test_invite_id_of(res, want):
    assert flow.invite_id_of(res) == want


def _task():
    return {"task_id": "t", "status": "done", "run_id": 120, "a": "A", "scope": {"initiator": "u1"},
            "result": {"cards": [{"target": "B", "name": "B 專案", "fields": {}, "invite_card": {"reason": "r", "pitch": "p"}}]}}


def _run(monkeypatch, cms_res):
    recorded = []

    async def send_invite(runtime, **kw):
        return cms_res

    async def record_action(run_id, action, **kw):
        recorded.append((run_id, action, kw))

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(flow, "send_invite", send_invite)
    monkeypatch.setattr(flow, "record_action", record_action)
    monkeypatch.setattr(task, "_card", lambda t, target: t["result"]["cards"][0])
    monkeypatch.setattr(task, "_say", noop)
    monkeypatch.setattr(task, "_save", lambda *a, **k: None)
    monkeypatch.setattr(task, "_publish", noop)
    t = _task()
    asyncio.run(task.on_card(None, t, object(), {"action": "invite", "target": "B", "confirmed": True, "message": "你好"}))
    return t, recorded


def test_sent_invite_records_cms_invite_id(monkeypatch):
    t, recorded = _run(monkeypatch, CMS_OK)
    run_id, action, kw = recorded[-1]
    assert (run_id, action) == (120, "invite")
    assert kw["payload"]["invite_id"] == 27 and kw["payload"]["result"] == "ok"
    assert t["card_state"]["B"]["invite_id"] == 27


def test_failed_invite_records_no_invite_id(monkeypatch):
    t, recorded = _run(monkeypatch, {"status": "error", "reason": "FORBIDDEN"})
    kw = recorded[-1][2]
    assert "invite_id" not in kw["payload"] and kw["payload"]["result"] == "error"
