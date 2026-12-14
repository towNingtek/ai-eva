"""媒合準備度（ai-eva EPIC #176 / #238；MVP 1.5 紅框 1、2：#294、#295）：選好 A 的當下先看資料夠不夠。

2026-12-14 yillkid（照 MVP 原文「不足 → 補問 → 回到判斷」）：
- 發起方的「需要」或「能提供」**沒有依據**（missing）時**不能開始**，要先回答補問並**同意寫回**計畫理念，
  重判後才放行；只是「不夠具體」（vague）提醒不擋。
- 「負責人齊全」＝擁有者帳號有效、屬於本站、有 email（CMS list_match_initiable_projects 的 owner_ok）；不齊全不能開始。
- 補問 3–5 題（依不足項目），新增第 5 題「議題與服務對象」。只擋發起方，比較對象不擋。
（以下為原說明）

- 四項：你能提供什麼（offer）、你需要什麼（need）、規模與時間（scale）、想怎麼合作（collab）。
- 狀態 ok（✅ 足夠）／vague（⚠ 不夠具體）／missing（？ 還沒寫），由既有的能力判斷結果
  （capability.judge / analyze 的 capabilities[Bk].direction）加上計畫理念原文推得，不另做判斷系統。
- 補問最多 3 題，每題 2–4 個選項（另有「其他（自己寫）」）；回答後問要不要補進計畫理念，
  只有使用者同意才走既有的寫回流程（flow.writeback_with_record → writeback.offer_writeback → append_philosophy）。
"""
from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Mapping, Optional

from app.matching import i18n as mi
from app.matching import pair

ITEMS = ("offer", "need", "scale", "collab", "issue")
OK, VAGUE, MISSING = "ok", "vague", "missing"
STATES = (OK, VAGUE, MISSING)
ICONS = {OK: "✅", VAGUE: "⚠", MISSING: "？"}
MAX_QUESTIONS = 5                                       # 原文「3–5 題」（#295）
ASK_ORDER = ("need", "offer", "scale", "collab", "issue")   # 補問先問最影響媒合的
GATE_ITEMS = ("need", "offer")                          # 沒有依據就不能開始（#294 K1）

# 議題與服務對象（六大核心 ③ 議題目標）
_ISSUE = re.compile(r"議題|問題|困境|挑戰|解決|改善|服務對象|對象|族群|居民|長者|高齡|青年|兒童|學童|婦女|弱勢|身心障礙|"
                    r"新住民|農民|小農|社區|偏鄉|部落|SDG|永續發展|環境|生態|減碳|淨零"
                    r"|\b(?:issue|problem|challenge|beneficiar\w*|community|elderly|youth|SDGs?)\b", re.I)

# 原文裡「需要」有細節的線索（說清楚缺什麼、找什麼）
_NEED_DETAIL = re.compile(r"需要|缺乏|缺少|欠缺|尋找|徵求|招募|希望(?:找|有|能有)|期待(?:找|有)|looking for|we need|seeking",
                          re.I)
# 規模與時間
_SCALE = re.compile(
    r"\d+\s*(?:人|位|名|場|次|個|組|年|月|週|周|天|日|小時|萬|元|戶|所|間|團隊|期|件|公頃|坪)"
    r"|規模|預計|期程|時程|為期|每年|每月|每週|每周|長期|短期|年度|季度|半年|今年|明年|20\d\d"
    r"|\b\d+\s*(?:people|participants|months?|weeks?|years?|days?|events?)\b|timeline|annual|monthly|weekly",
    re.I)
# 想怎麼合作
_COLLAB = re.compile(r"合作|共同|聯合|協力|夥伴|伙伴|串連|串聯|共創|共學|交流|協作|結盟|共辦|攜手|一起"
                     r"|partner|collaborat|together|joint", re.I)


def _directions(judged: Mapping | None) -> dict[str, str]:
    caps = (judged or {}).get("capabilities") or {}
    out = {}
    for k in pair.B_KEYS:
        d = (caps.get(k) or {}).get("direction")
        out[k] = d if d in (pair.NEED, pair.OFFER, pair.BOTH) else pair.NONE
    return out


# CMS 附加 AI-Eva 補問時的來源標註（tplanet-multi-tenant projects/services/philosophy_append.py source_note）
_SUPPLEMENT_HEAD = "【補充｜來源：AI-Eva 媒合補問"
BASIS_MAX = 40


def _supplement_spans(text: str) -> list[tuple[int, int]]:
    """原文中由 AI-Eva 補問附加的段落範圍：從來源標註那一行到下一個空行（或結尾）。"""
    spans, i = [], 0
    while True:
        start = text.find(_SUPPLEMENT_HEAD, i)
        if start < 0:
            return spans
        end = text.find("\n\n", start)
        end = len(text) if end < 0 else end
        spans.append((start, end))
        i = end


def _basis(text: str, spans, pos: int, length: int) -> dict:
    """原文第 pos 起 length 字的依據 → {"quote", "source": "philosophy"|"supplement"}。

    supplement＝這段文字落在先前 AI-Eva 補問附加的段落裡（面板會標「來自先前的補問」）。"""
    line_start = text.rfind("\n", 0, pos) + 1
    line_end = text.find("\n", pos)
    line_end = len(text) if line_end < 0 else line_end
    quote = text[line_start:line_end].strip()
    if len(quote) > BASIS_MAX:   # 太長就截一段讓命中處在中間（只在同一行內）
        a = max(line_start, pos + length // 2 - BASIS_MAX // 2)
        b = min(line_end, a + BASIS_MAX)
        a = max(line_start, b - BASIS_MAX)
        quote = ("…" if a > line_start else "") + text[a:b].strip() + ("…" if b < line_end else "")
    source = "supplement" if any(s <= pos < e for s, e in spans) else "philosophy"
    return {"quote": quote, "source": source}


def _blank_source_lines(text: str) -> str:
    """把每個來源標註行換成等長空白（長度與換行位置不變）。"""
    out, i = [], 0
    while True:
        start = text.find(_SUPPLEMENT_HEAD, i)
        if start < 0:
            out.append(text[i:])
            return "".join(out)
        end = text.find("\n", start)
        end = len(text) if end < 0 else end
        out.append(text[i:start])
        out.append(" " * (end - start))
        i = end


def _evidence_pos(judged: Mapping | None, keys, text: str):
    caps = (judged or {}).get("capabilities") or {}
    for k in keys:
        for ev in (caps.get(k) or {}).get("evidence") or []:
            q = ev.get("quote") if isinstance(ev, dict) else ev
            if isinstance(q, str) and q.strip() and q in text:
                return text.find(q), len(q)
    return None


def assess(judged: Mapping | None, philosophy: str = "") -> dict:
    """能力判斷結果＋原文 → {"items": [{"key","state","basis"?}…], "complete": bool}。

    basis：判定依據的一小段原文（足夠／不夠具體時才有），附 source 標出是不是先前補問寫進去的。"""
    text = philosophy or ""
    # 來源標註行（「【補充｜來源：AI-Eva 媒合補問，誰 於 2026-11-24 20:43 確認附加】」）不是計畫內容：
    # 裡面的日期時間會被當成「規模與時間」。判定時換成等長空白（位置不變，依據仍指回原文）。
    scan = _blank_source_lines(text)
    dirs = _directions(judged)
    offers = [k for k, d in dirs.items() if d in (pair.OFFER, pair.BOTH)]
    needs = [k for k, d in dirs.items() if d in (pair.NEED, pair.BOTH)]
    spans = _supplement_spans(text)
    hit = {}

    offer = OK if offers else MISSING
    if offers:
        hit["offer"] = _evidence_pos(judged, offers, text)
    need_detail = _NEED_DETAIL.search(scan)
    if not needs:
        need = MISSING
    elif len(needs) >= 2 or need_detail:
        need = OK
    else:
        need = VAGUE
    if needs:
        hit["need"] = _evidence_pos(judged, needs, text) or (
            (need_detail.start(), len(need_detail.group(0))) if need_detail else None)
    m_scale, m_collab, m_issue = _SCALE.search(scan), _COLLAB.search(scan), _ISSUE.search(scan)
    scale = OK if m_scale else MISSING
    collab = OK if m_collab else MISSING
    issue = OK if m_issue else MISSING
    if m_issue:
        hit["issue"] = (m_issue.start(), len(m_issue.group(0)))
    if m_scale:
        hit["scale"] = (m_scale.start(), len(m_scale.group(0)))
    if m_collab:
        hit["collab"] = (m_collab.start(), len(m_collab.group(0)))
    states = {"offer": offer, "need": need, "scale": scale, "collab": collab, "issue": issue}
    items = []
    for k in ITEMS:
        item = {"key": k, "state": states[k]}
        if states[k] != MISSING and hit.get(k):
            item["basis"] = _basis(text, spans, *hit[k])
        items.append(item)
    return {"items": items, "complete": all(i["state"] == OK for i in items)}


def labels(items, lang: Any = None) -> list[dict]:
    """每項加上顯示文字（依語言）與圖示。"""
    return [{**i, "label": mi.msg(f"readiness.item.{i['key']}", lang), "icon": ICONS[i["state"]],
             "state_text": mi.msg(f"readiness.state.{i['state']}", lang)} for i in items]


def question(key: str, lang: Any = None) -> dict:
    options = [o for o in mi.msg(f"readiness.opt.{key}", lang).split("|") if o]
    # write_label：寫回計畫理念時固定用中文項目名（writeback_text），面板預覽據此顯示實際會寫入的字。
    return {"key": key, "text": mi.msg(f"readiness.q.{key}", lang), "options": options,
            "write_label": mi.msg(f"readiness.item.{key}", "zh")}


def questions(items, lang: Any = None) -> list[dict]:
    """不足的項目 → 最多 5 題（每題 2–4 個選項；依不足項目，不湊數）；全部足夠 → []。"""
    weak = {i["key"] for i in items if i.get("state") != OK}
    return [question(k, lang) for k in ASK_ORDER if k in weak][:MAX_QUESTIONS]


def texts(lang: Any = None) -> dict:
    """面板用的固定文字（伺服器依語言給，面板沒有時用自己的四語表）。"""
    return {k: mi.msg(f"readiness.{k}", lang) for k in ("hint", "complete", "ask", "skip", "other", "stop", "consent")}


def gate(items, owner: Mapping | None = None) -> dict:
    """能不能開始媒合（#294）：{"blocked": bool, "reasons": [...]}。

    reasons：need_missing／offer_missing（沒有依據；要先補問並同意寫回）、owner（擁有者帳號不齊全，附 owner_issues）。
    owner 為 None（CMS 沒給檢查結果，例如舊版 CMS）→ 不以負責人擋。"""
    reasons = [f"{i['key']}_missing" for i in items if i.get("key") in GATE_ITEMS and i.get("state") == MISSING]
    out = {"blocked": False, "reasons": reasons}
    if owner is not None and not owner.get("owner_ok", True):
        reasons.append("owner")
        out["owner_issues"] = list(owner.get("owner_issues") or [])
    out["blocked"] = bool(reasons)
    return out


def build(judged: Mapping | None, philosophy: str, *, a: str, lang: Any = None, owner: Mapping | None = None) -> dict:
    """面板快照用的準備度：五項＋（不足時）補問題目＋能不能開始（gate）。"""
    res = assess(judged, philosophy)
    g = gate(res["items"], owner)
    return {"a": a, "state": "ready", "complete": res["complete"] and not g["blocked"], "items": labels(res["items"], lang),
            "questions": [] if res["complete"] else questions(res["items"], lang), "texts": texts(lang), "gate": g}


def writeback_text(key: str, answer: str) -> str:
    """寫回計畫理念的內容（不翻：項目名稱用中文）。"""
    return f"{mi.msg(f'readiness.item.{key}', 'zh')}：{(answer or '').strip()}"


Writeback = Callable[..., Awaitable[dict]]


async def answer(runtime, *, uuid: str, key: str, answer: str, consent: bool,
                 writeback: Optional[Writeback] = None, run_id: Optional[int] = None) -> dict:
    """補問的一個回答。沒同意 → 什麼都不寫；同意 → 走既有寫回流程（使用者已在面板按了同意）。"""
    if key not in ITEMS or not (answer or "").strip():
        return {"result": "invalid", "uuid": uuid}
    if consent is not True:
        return {"result": "declined", "asked": True, "uuid": uuid}
    if writeback is None:
        from app.matching import flow

        writeback = flow.writeback_with_record
    return await writeback(runtime, run_id, uuid=uuid, question=mi.msg(f"readiness.q.{key}", "zh"),
                           answer=writeback_text(key, answer), ask=lambda _prompt: True)


__all__ = ["ITEMS", "OK", "VAGUE", "MISSING", "MAX_QUESTIONS", "assess", "labels", "question", "questions",
           "texts", "build", "writeback_text", "answer"]
