"""補問答案 → 需要／能提供（yillkid 2026-12-08）。

使用者在媒合補問選的「你需要什麼：專業人才」是明確選項，不再交給 AI 猜（實測 AI 會漏判，
甚至把「需要專業人才」判成能提供）。寫回計畫理念的格式固定是中文項目名＋答案（readiness.writeback_text），
答案可能是任一語言的選項字（使用者用外文介面時）。

只對應得上的選項才加；「資金或資源」在 B1–B8 沒有對應類別（待 yillkid 決定），不加、不猜。
依據 quote 是計畫理念裡逐字存在的那一行，和 AI 判斷的依據同一格式（kind：need→aim、offer→concrete）。
"""
from __future__ import annotations

import re
from typing import Mapping

from app.matching import capability

# 選項字（四語）→ B 類別。對應不到的不列（不猜）。
NEED_MAP = {
    "專業人才": "B5", "Skilled people": "B5", "専門人材": "B5", "전문 인력": "B5",
    "行銷與通路": "B7", "Marketing and channels": "B7", "マーケティングと販路": "B7", "마케팅과 유통": "B7",
    "場地": "B1", "Venues": "B1", "場所": "B1", "장소": "B1",
}
OFFER_MAP = {
    "場地與空間": "B1", "Venues and space": "B1", "場所とスペース": "B1", "장소와 공간": "B1",
    "專業與人力": "B5", "Expertise and people": "B5", "専門性と人手": "B5", "전문성과 인력": "B5",
    "產品或在地素材": "B2", "Products or local materials": "B2", "製品や地域の素材": "B2", "제품 또는 지역 소재": "B2",
    "社群與通路": "B6", "Community and channels": "B6", "コミュニティと販路": "B6", "커뮤니티와 유통": "B6",
}
_LINE = re.compile(r"^(你需要什麼|你能提供什麼)：(.+)$", re.M)


def supplement_roles(philosophy: str) -> list[tuple[str, str, str]]:
    """計畫理念裡的補問行 → [(B 類別, 'need'|'offer', 原文那一行)]。"""
    out = []
    for m in _LINE.finditer(philosophy or ""):
        kind = "need" if m.group(1) == "你需要什麼" else "offer"
        table = NEED_MAP if kind == "need" else OFFER_MAP
        for part in re.split(r"[、,，/／]", m.group(2)):
            key = table.get(part.strip())
            if key:
                out.append((key, kind, m.group(0)))
    return out


def merge(judged: Mapping, philosophy: str) -> dict:
    """把補問答案併進 AI 的判斷結果（不刪 AI 的依據；方向依依據重算）。"""
    roles = supplement_roles(philosophy)
    if not roles:
        return dict(judged)
    out = dict(judged)
    caps = {k: dict(v) for k, v in (judged.get("capabilities") or {}).items()}
    text = philosophy or ""
    for key, kind, line in roles:
        c = caps.setdefault(key, {"name": "", "direction": capability.NONE, "evidence": [],
                                  "label": capability.INFERENCE_LABEL})
        ev_kind = "aim" if kind == "need" else "concrete"
        ev = list(c.get("evidence") or [])
        # 「需要專業人才」被 AI 判成能提供人才 → 以使用者親自選的答案為準，拿掉同一行被判成相反方向的依據
        ev = [e for e in ev if e.get("quote") != line]
        if not any(e.get("quote") == line and e.get("kind") == ev_kind for e in ev):
            ev.append({"quote": line, "kind": ev_kind, "start": text.find(line), "source": "supplement"})
        c["evidence"] = ev
        c["direction"] = capability.direction_of({e["kind"] for e in ev})
        caps[key] = c
    out["capabilities"] = caps
    return out
