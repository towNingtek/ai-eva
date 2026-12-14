"""媒合紀錄回看（ai-eva#313 第 2 件）：把一次媒合的紀錄組成「依序的階段」，給管理者回看頁用。

資料來源：
- AI-Eva 媒合紀錄（#198 matching schema，經 records.load_run，已檢查權限）：發起、候選、判斷、排序、建議卡、邀請。
- CMS 邀請時間軸（tplanet-multi-tenant /matching/invite_timeline，限總管理者／系統管理者）：
  邀請之後的回覆、三關確認、草稿編輯——用邀請事件上記下的 invite_id（#313 第 1 件）串起來。

本模組只做純函式的組裝與排版，不碰資料庫、不呼叫 CMS（呼叫端負責）。
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Optional, Sequence

# 階段順序（回看頁一步步往下看）
STAGES = ("run", "candidates", "judgements", "ranking", "cards", "invite", "cms")

CMS_ACTION = {
    "invite": "寄出站內邀請", "respond": "回覆邀請", "confirm": "確認合作關卡", "draft_edit": "編輯合作草稿",
    "favorite": "收藏", "skip": "略過", "request_info": "補資料",
}
CMS_NOTE = {
    "more_info": "想多了解", "accept": "願意", "decline": "不願意",
    "willing": "第 1 關 願意合作", "pilot": "第 2 關 試辦方案", "start": "第 3 關 正式開始",
    "goal": "合作目標", "indicators": "成效指標", "pilot_scope": "試辦方案", "next_steps": "正式合作的條件",
    "partners": "合作雙方與角色", "resources": "資源投入", "timeline": "時程與里程碑",
}
SIDE = {"initiator": "發起方", "invitee": "受邀方", "other": "其他"}
DIM = {"need_offer": "需要／能提供", "b1_b8": "B1–B8 能力",
       # #300 四維（只記依據在哪一邊，沒有分數）
       "topic": "議題與目標對象", "feasibility": "合作可執行性", "cross_border_cost": "跨國語境與成本",
       "stage_timeline": "階段與時程"}


def _j(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _t(v: Any) -> str:
    return str(v)[:19].replace("T", " ") if v else ""


def invite_ids(record: Mapping) -> list[int]:
    """紀錄裡成功寄出的邀請 id（#313 第 1 件寫入；舊紀錄沒有 → 空清單）。"""
    out = []
    for e in record.get("events") or []:
        if e.get("kind") != "invite":
            continue
        p = _j(e.get("payload")) or {}
        iid = p.get("invite_id") if isinstance(p, Mapping) else None
        if isinstance(iid, int) and not isinstance(iid, bool) and iid not in out:
            out.append(iid)
    return out


def build(record: Mapping, cms: Optional[Mapping[int, Mapping]] = None,
          names: Optional[Mapping[str, str]] = None) -> list[dict]:
    """紀錄 → 依序的階段 [{stage, title, at, items:[str], detail?}]。

    cms：{invite_id: invite_timeline 回應}；拿不到的邀請標「CMS 紀錄讀不到」，不猜。
    names：{project uuid: 名稱}，有就顯示名稱，沒有顯示 uuid。"""
    names = dict(names or {})
    nm = lambda u: names.get(str(u)) or str(u)
    run = dict(record.get("run") or {})
    events = list(record.get("events") or [])
    stages: list[dict] = []
    targets = _j(run.get("targets")) or []
    stages.append({"stage": "run", "title": "發起媒合", "at": _t(run.get("created_at")), "items": [
        f"發起人：{run.get('initiator') or '—'}（站台 {run.get('tenant') or '—'}）",
        f"專案 A：{nm(run.get('project_a'))}",
        f"比較對象（{len(targets)}）：" + "、".join(nm(t) for t in targets),
        f"判斷標準 {run.get('standard_version') or '—'}・排序規則 {run.get('ranking_config_version') or '—'}",
    ]})
    cand = [e for e in events if e.get("kind") == "candidate"]
    stages.append({"stage": "candidates", "title": "候選", "at": _t(cand[0].get("created_at")) if cand else "",
                   "items": [nm(e.get("target")) for e in cand] or ["（沒有候選紀錄）"]})
    judg = sorted(record.get("judgements") or [], key=lambda j: (str(j.get("target")), str(j.get("dimension"))))
    items = []
    for j in judg:
        ev = _j(j.get("evidence")) or {}
        quotes = []
        if isinstance(ev, Mapping) and ("a_evidence" in ev or "target_evidence" in ev):
            qa, qt = (ev.get("a_evidence") or [""])[:1], (ev.get("target_evidence") or [""])[:1]
            if qa[0] or qt[0]:
                quotes.append(f"發起方「{qa[0] or '—'}」／對象「{qt[0] or '—'}」")
        if isinstance(ev, Mapping):
            for side in ("a_needs_target_offers", "target_needs_a_offers"):
                for x in ev.get(side) or []:
                    if isinstance(x, Mapping):
                        q = (x.get("need_evidence") or [""])[:1] + (x.get("offer_evidence") or [""])[:1]
                        quotes.append(f"{x.get('name') or x.get('key')}：「{q[0]}」／「{q[1] if len(q) > 1 else ''}」")
        items.append(f"{nm(j.get('target'))}・{DIM.get(j.get('dimension'), j.get('dimension'))}：{j.get('verdict')}"
                     + (f"（依據 {'；'.join(quotes[:2])}）" if quotes else ""))
    stages.append({"stage": "judgements", "title": "判斷（附原文依據）",
                   "at": _t(judg[0].get("created_at")) if judg else "", "items": items or ["（沒有判斷紀錄）"]})
    ranked = [e for e in events if e.get("kind") == "ranked"]
    if ranked:
        p = _j(ranked[-1].get("payload")) or {}
        order = p.get("order") or []
        stages.append({"stage": "ranking", "title": "排序", "at": _t(ranked[-1].get("created_at")),
                       "items": [f"{i}. {nm(t)}" for i, t in enumerate(order, 1)]})
    else:
        stages.append({"stage": "ranking", "title": "排序", "at": "", "items": ["（沒有排序紀錄）"]})
    cards = [e for e in events if e.get("kind") == "status" and (_j(e.get("payload")) or {}).get("type") == "cards"]
    if cards:
        p = _j(cards[-1].get("payload")) or {}
        ci = []
        for c in p.get("cards") or []:
            f = c.get("fields") or {}
            ci.append(f"{c.get('rank') or ''}. {c.get('name') or nm(c.get('target'))}：{str(f.get('為何推薦') or '—')[:80]}")
        stages.append({"stage": "cards", "title": "建議卡", "at": _t(cards[-1].get("created_at")), "items": ci or ["（無）"]})
    else:
        stages.append({"stage": "cards", "title": "建議卡", "at": "", "items": ["（沒有建議卡紀錄）"]})
    inv_events = [e for e in events if e.get("kind") in ("invite", "favorite", "skip")]
    ii = []
    for e in inv_events:
        p = _j(e.get("payload")) or {}
        if e.get("kind") == "invite":
            iid = p.get("invite_id")
            ii.append(f"寄站內邀請給 {nm(e.get('target'))}：{'成功' if p.get('result') == 'ok' else '沒有寄出（' + str(p.get('reason') or p.get('result')) + '）'}"
                      + (f"（邀請 #{iid}）" if iid else "（這筆紀錄沒有邀請編號，無法串 CMS 後續）"))
        else:
            ii.append(f"{'收藏' if e.get('kind') == 'favorite' else '略過'} {nm(e.get('target'))}")
    stages.append({"stage": "invite", "title": "邀請", "at": _t(inv_events[0].get("created_at")) if inv_events else "",
                   "items": ii or ["（沒有寄出邀請）"]})
    for iid in invite_ids(record):
        tl = (cms or {}).get(iid)
        if not tl:
            stages.append({"stage": "cms", "title": f"邀請 #{iid} 之後（CMS）", "at": "", "items": ["CMS 紀錄讀不到（權限或連線問題）"]})
            continue
        evs = list(tl.get("events") or [])
        rows = [f"{_t(e.get('created_at'))}　{SIDE.get(e.get('side'), e.get('side'))}　{CMS_ACTION.get(e.get('action'), e.get('action'))}"
                + (f"：{CMS_NOTE.get(e.get('note'), e.get('note'))}" if e.get("note") else "")
                for e in evs if e.get("action") != "invite"]
        stage = (tl.get("invite") or {}).get("status")
        stages.append({"stage": "cms", "title": f"邀請 #{iid} 之後（CMS）", "at": _t(evs[0].get("created_at")) if evs else "",
                       "items": rows or ["（對方尚未回覆）"], "detail": {"status": stage, "agreement_stage": tl.get("stage")}})
    return stages


def to_markdown(stages: Sequence[Mapping], run_id: Any) -> str:
    """回看頁的文字版（Chainlit 訊息用）：一階段一節，依序往下。"""
    out = [f"## 媒合紀錄 #{run_id} 回看"]
    for i, s in enumerate(stages, 1):
        out.append(f"\n### {i}. {s['title']}" + (f"　`{s['at']}`" if s.get("at") else ""))
        out.extend(f"- {x}" for x in s.get("items") or [])
    return "\n".join(out)
