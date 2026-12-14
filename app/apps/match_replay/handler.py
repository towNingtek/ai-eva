"""媒合紀錄回看（ai-eva#313）。

權限：CMS manifest 帶的角色（總管理者／系統管理者）→ records.Viewer；records.load_run／list_runs 再檢查一次
（hosters[0] 規則也在那裡）。一般使用者看不到選單（registry admin_only），直接叫也會被拒。
CMS 後續紀錄：用邀請事件上的 invite_id 呼叫 CMS 工具 get_match_invite_timeline（同樣限管理者）。
"""
from __future__ import annotations

import logging
from typing import Any, Mapping, Optional

import chainlit as cl

from app.matching import flow
from app.matching import records as R
from app.matching import replay

logger = logging.getLogger(__name__)

ACTION_OPEN = "mr_open"
TIMELINE_ENDPOINT = "/matching/invite_timeline"
LIST_LIMIT = 15


def viewer() -> Optional[R.Viewer]:
    """目前登入者 → 紀錄查詢身分（角色來自 CMS manifest；沒有就 None＝不能查）。"""
    idn = cl.user_session.get("law_task_identity") or {}
    role = cl.user_session.get("cms_role")
    if not idn or not role:
        return None
    tenant = idn.get("project") or idn.get("tenant_id")
    return R.Viewer(user_id=str(idn.get("user_id") or ""), roles=(str(role),), tenant=str(tenant) if tenant else None)


def is_admin(role: Any) -> bool:
    return str(role or "") in R.ADMIN_ROLES


async def _cms_timeline(runtime, iid: int) -> Optional[dict]:
    if runtime is None:
        return None
    name = flow.tool_name(runtime, TIMELINE_ENDPOINT)
    if hasattr(runtime, "is_allowed") and not runtime.is_allowed(name):
        return None
    try:
        res = await runtime.execute(name, {"invite_id": iid})
    except Exception:  # noqa: BLE001
        logger.exception("match replay: CMS 時間軸讀取失敗 %s", iid)
        return None
    if not isinstance(res, Mapping) or res.get("status") != "ok":
        return None
    inner = res.get("result")
    data = inner.get("data", inner) if isinstance(inner, Mapping) else None
    return data if isinstance(data, Mapping) else None


async def _names(runtime, uuids) -> dict:
    """專案 uuid → 名稱（讀不到就不給，畫面顯示 uuid）。"""
    out = {}
    try:
        from app.apps.match_analysis import handler as mh
        for u in uuids:
            info = await mh.fetch_info(runtime, u) if runtime is not None else None
            if info and info.get("name"):
                out[str(u)] = info["name"]
    except Exception:  # noqa: BLE001
        logger.debug("match replay: 名稱讀取失敗", exc_info=True)
    return out


async def _deny() -> None:
    await cl.Message(content="媒合紀錄回看只限總管理者、系統管理者（或站台擁有者）使用。").send()


async def handle(payload: str, msg) -> None:
    v = viewer()
    if v is None or not R.can_query(v, v.tenant):
        await _deny()
        return
    conn = await flow.connect()
    if conn is None:
        await cl.Message(content="媒合紀錄資料庫沒有連線，暫時無法回看。").send()
        return
    try:
        runs = await R.list_runs(conn, v.tenant, v, limit=LIST_LIMIT)
    except R.PermissionDenied:
        await _deny()
        return
    finally:
        await flow._close(conn)
    if not runs:
        await cl.Message(content="這個站還沒有媒合紀錄。").send()
        return
    lines = ["## 媒合紀錄回看", f"最近 {len(runs)} 次媒合（新到舊）。按一筆就依序看每個階段。"]
    actions = []
    for r in runs:
        tg = r.get("targets") or []
        label = f"#{r['id']}　{str(r.get('created_at'))[:16]}　A {r.get('project_a')} × {len(tg)} 案"
        actions.append(cl.Action(name=ACTION_OPEN, label=label, payload={"run_id": int(r["id"])}))
    await cl.Message(content="\n".join(lines), actions=actions).send()


async def open_run(run_id: Any) -> Optional[str]:
    """回看一次媒合；回傳送出的文字（測試用）。"""
    v = viewer()
    if v is None or not str(run_id or "").isdigit():
        await _deny()
        return None
    conn = await flow.connect()
    if conn is None:
        await cl.Message(content="媒合紀錄資料庫沒有連線，暫時無法回看。").send()
        return None
    try:
        rec = await R.load_run(conn, int(run_id), v)
    except R.PermissionDenied:
        await _deny()
        return None
    except LookupError:
        await cl.Message(content=f"找不到媒合紀錄 #{run_id}。").send()
        return None
    finally:
        await flow._close(conn)
    runtime = cl.user_session.get("cms_runtime")
    cms = {}
    for iid in replay.invite_ids(rec):
        tl = await _cms_timeline(runtime, iid)
        if tl:
            cms[iid] = tl
    run = rec.get("run") or {}
    names = await _names(runtime, [run.get("project_a"), *(run.get("targets") or [])])
    text = replay.to_markdown(replay.build(rec, cms, names), run_id)
    await cl.Message(content=text).send()
    return text


@cl.action_callback(ACTION_OPEN)
async def _on_open(action):
    await open_run((getattr(action, "payload", None) or {}).get("run_id"))
