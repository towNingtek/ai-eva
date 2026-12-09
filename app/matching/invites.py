"""進入 AI 秘書時提醒媒合邀請（ai-eva#213，EPIC #176）。

開啟對話時呼叫 CMS 工具 `list_my_match_invites`（tplanet-multi-tenant#505）：
- 有未回覆邀請 → 回一段「你有 N 個媒合邀請」＋列出發起專案與時間，讓 Eva 第一則訊息帶上。
- 0 個 → 回 None（不說）。
- 工具不存在 / 呼叫失敗 / 回傳格式看不懂 → 回 None，只記 log，不拋例外。

邀請資料只存在 CMS：這裡不寫檔、不寫表、不寫 session，每次開對話重新讀。
本模組不 import chainlit，方便以假 runtime 測試；按鈕由 main.py 依 `ACTION_NAME` 組。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

TOOL_NAME = "list_my_match_invites"
SEEN_TOOL = "mark_match_replies_seen"   # CMS：記下已看過寄出邀請的回覆
ACTION_NAME = "match_invites"
MAX_LISTED = 5

# 視為「已回覆／已結束」的狀態；其餘（含沒帶 status）都當未回覆。
_DONE_STATUSES = {
    "accepted", "declined", "rejected", "replied", "responded", "cancelled", "canceled",
    "expired", "closed", "done", "withdrawn",
    "已接受", "已婉拒", "已拒絕", "已回覆", "已取消", "已過期",
}
_LIST_KEYS = ("invites", "items", "results", "data", "list")
_PROJECT_KEYS = (
    "from_project_name", "initiator_project_name", "source_project_name", "inviter_project_name",
    "project_name", "from_project", "initiator_project", "source_project", "project", "name", "title",
)
_TIME_KEYS = ("created_at", "invited_at", "sent_at", "time", "date", "created")
_URL_KEYS = ("url", "link", "reply_url", "view_url")

_TEXT = {
    "zh": {
        "header": "📬 你有 {n} 個媒合邀請待回覆：",
        "more": "…還有 {n} 個",
        "unknown_project": "（未命名專案）",
        "view": "查看",
        "action": "📬 查看／回覆媒合邀請",
        "ask": "請列出我的媒合邀請，並告訴我怎麼回覆。",
        "replies_header": "📮 你寄出的媒合邀請有新的回覆：",
        "reply_line": "- **{to}** 回覆「{status}」（{when}）",
        "status_accepted": "願意合作",
        "status_declined": "不願意",
        "replies_hint": "願意合作的，請到 CMS 後台「媒合合作確認」接著確認；完整清單在後台「我寄出的媒合邀請」。",
    },
    "en": {
        "header": "📬 You have {n} match invitation(s) awaiting your reply:",
        "more": "…and {n} more",
        "unknown_project": "(unnamed project)",
        "view": "View",
        "action": "📬 View / reply to match invitations",
        "ask": "Please list my match invitations and tell me how to reply.",
        "replies_header": "📮 New replies to match invitations you sent:",
        "reply_line": "- **{to}** replied \"{status}\" ({when})",
        "status_accepted": "willing to work together",
        "status_declined": "not willing",
        "replies_hint": "For willing ones, continue in \"Match confirmation\" in the CMS; the full list is under \"Match invitations I sent\".",
    },
    "ja": {
        "header": "📬 未回答のマッチング招待が {n} 件あります：",
        "more": "…ほか {n} 件",
        "unknown_project": "（名称未設定のプロジェクト）",
        "view": "表示",
        "action": "📬 マッチング招待を確認／回答",
        "ask": "私のマッチング招待を一覧表示して、回答方法を教えてください。",
        "replies_header": "📮 送ったマッチング招待に新しい返信があります：",
        "reply_line": "- **{to}** の返信「{status}」（{when}）",
        "status_accepted": "協力したい",
        "status_declined": "見送り",
        "replies_hint": "「協力したい」の場合は CMS 管理画面の「マッチング協力の確認」へ。一覧は「送ったマッチングの招待」にあります。",
    },
    "ko": {
        "header": "📬 답변을 기다리는 매칭 초대가 {n}개 있습니다:",
        "more": "…외 {n}개",
        "unknown_project": "(이름 없는 프로젝트)",
        "view": "보기",
        "action": "📬 매칭 초대 보기／답변",
        "ask": "내 매칭 초대를 보여 주고 답변 방법을 알려 주세요.",
        "replies_header": "📮 보낸 매칭 초대에 새 답변이 있습니다:",
        "reply_line": "- **{to}** 답변 \"{status}\" ({when})",
        "status_accepted": "협력 희망",
        "status_declined": "거절",
        "replies_hint": "협력 희망이면 CMS 관리 화면의 \"매칭 협력 확인\"에서 이어서 확인하세요. 전체 목록은 \"보낸 매칭 초대\"에 있습니다.",
    },
}


def normalize_lang(lang: Optional[str]) -> str:
    s = (lang or "").strip().lower().replace("_", "-")
    if s.startswith("ja") or s == "jp":
        return "ja"
    if s.startswith("en"):
        return "en"
    if s.startswith("ko"):
        return "ko"
    return "zh"


def current_lang() -> str:
    """使用者語言（外文通道）。有共用 `current_lang()` 就用它，否則讀 chainlit session / user metadata。"""
    for mod_name in ("app.i18n", "app.core.i18n", "app.core.lang"):
        try:
            mod = __import__(mod_name, fromlist=["current_lang"])
            fn: Callable[[], Any] = getattr(mod, "current_lang")
            return normalize_lang(fn())
        except Exception:  # noqa: BLE001
            continue
    try:
        import chainlit as cl

        lang = cl.user_session.get("lang")
        if not lang:
            user = cl.user_session.get("user")
            lang = (getattr(user, "metadata", None) or {}).get("lang")
        return normalize_lang(lang)
    except Exception:  # noqa: BLE001
        return "zh"


def text(key: str, lang: Optional[str] = None) -> str:
    return _TEXT[normalize_lang(lang)][key]


def local_time(value: Any) -> str:
    """CMS 回 UTC ISO 時間 → 台北時間 'YYYY-MM-DD HH:MM'（2026-12-08：13:42 顯示成 05:42、或整串 ISO）。"""
    from datetime import datetime, timedelta, timezone
    s = str(value or "").strip()
    if not s:
        return ""
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s
    if dt.tzinfo is None:
        return dt.strftime("%Y-%m-%d %H:%M")
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def format_replies(replies: list[dict], lang: Optional[str] = None) -> str:
    """我寄出的邀請最近的回覆（含不願意）。"""
    lang = normalize_lang(lang)
    t = _TEXT[lang]
    lines = [t["replies_header"]]
    for r in replies[:MAX_LISTED]:
        status = t.get(f"status_{r.get('status')}") or str(r.get("status") or "")
        to = r.get("target_project_name") or r.get("project_name") or t["unknown_project"]
        when = local_time(r.get("responded_at"))
        lines.append(t["reply_line"].format(to=to, status=status, when=when))
    if len(replies) > MAX_LISTED:
        lines.append(t["more"].format(n=len(replies) - MAX_LISTED))
    lines.append(t["replies_hint"])
    return "\n".join(lines)


@dataclass
class InviteReminder:
    count: int
    content: str
    lang: str
    invites: list[dict] = field(default_factory=list)


def _extract_list(raw: Any) -> Optional[list]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for k in _LIST_KEYS:
            if k in raw:
                inner = _extract_list(raw[k])
                if inner is not None:
                    return inner
    return None


def _extract_replies(raw: Any) -> list:
    """CMS 回的是 {"success", "data": {count, items, replies}}；也接受直接 {replies}。"""
    if isinstance(raw, dict):
        if isinstance(raw.get("replies"), list):
            return raw["replies"]
        for k in ("data", "result"):
            if isinstance(raw.get(k), dict):
                return _extract_replies(raw[k])
    return []


def _first(d: dict, keys: tuple[str, ...]) -> Any:
    for k in keys:
        v = d.get(k)
        if isinstance(v, dict):
            v = v.get("name") or v.get("title")
        if v not in (None, ""):
            return v
    return None


def _is_pending(inv: dict) -> bool:
    if inv.get("replied") is True or inv.get("responded") is True:
        return False
    status = str(inv.get("status") or "").strip().lower()
    return status not in _DONE_STATUSES


def format_reminder(invites: list[dict], lang: Optional[str] = None) -> str:
    lang = normalize_lang(lang)
    t = _TEXT[lang]
    lines = [t["header"].format(n=len(invites))]
    for inv in invites[:MAX_LISTED]:
        project = _first(inv, _PROJECT_KEYS) or t["unknown_project"]
        when = local_time(_first(inv, _TIME_KEYS))
        url = _first(inv, _URL_KEYS)
        line = f"- **{project}**"
        if when:
            line += f"（{when}）" if lang != "en" else f" ({when})"
        if url:
            line += f" [{t['view']}]({url})"
        lines.append(line)
    if len(invites) > MAX_LISTED:
        lines.append(t["more"].format(n=len(invites) - MAX_LISTED))
    return "\n".join(lines)


async def build_invite_reminder(runtime: Any, lang: Optional[str] = None) -> Optional[InviteReminder]:
    """讀 CMS 的未回覆媒合邀請，組成提醒；不該說話時回 None。永不拋例外。"""
    try:
        if runtime is None:
            return None
        is_allowed = getattr(runtime, "is_allowed", None)
        if callable(is_allowed) and not is_allowed(TOOL_NAME):
            logger.info("match invite reminder skipped: %s not in manifest", TOOL_NAME)
            return None
        result = await runtime.execute(TOOL_NAME, {})
        if not isinstance(result, dict) or result.get("status") != "ok":
            logger.warning("match invite reminder: %s failed: %r", TOOL_NAME,
                           (result or {}).get("reason") if isinstance(result, dict) else result)
            return None
        payload = result.get("result")
        items = _extract_list(payload)
        if items is None:
            logger.warning("match invite reminder: unexpected %s payload shape", TOOL_NAME)
            return None
        pending = [i for i in items if isinstance(i, dict) and _is_pending(i)]
        replies = [r for r in _extract_replies(payload)
                   if isinstance(r, dict) and r.get("status") in ("accepted", "declined")]
        if not pending and not replies:
            return None
        lang = normalize_lang(lang if lang is not None else current_lang())
        parts = []
        if pending:
            parts.append(format_reminder(pending, lang))
        if replies:   # yillkid 2026-12-08：發起人一進來就知道對方回覆了（含被婉拒）
            parts.append(format_replies(replies, lang))
        if replies:
            # 提醒過了 → 記為已看，下次開場只提之後的新回覆（Lani 2026-12-09）；失敗不影響提醒
            try:
                if not callable(is_allowed) or is_allowed(SEEN_TOOL):
                    await runtime.execute(SEEN_TOOL, {})
            except Exception:  # noqa: BLE001
                logger.warning("match invite reminder: %s failed", SEEN_TOOL, exc_info=True)
        return InviteReminder(count=len(pending), content="\n\n".join(parts), lang=lang, invites=pending)
    except Exception:  # noqa: BLE001
        logger.exception("match invite reminder failed")
        return None
