"""四維判斷（ai-eva #300）：議題與目標對象、合作可執行性、跨國語境與成本、階段與時程。

做法比照 B1–B8／Need–Offer 兩維（Lani 2026-12-14 電話核准）：
- LLM 讀 philosophy，每個面向回原文依據（quote）；
- 程式驗證每段依據都是原文逐字存在的子字串，不是就丟掉並記錄；找不到依據＝「不足」，不臆測；
- **不打分數、不加權重、不設數字門檻**；排序規則不變（仍只依兩維）。

兩案之間的結論只說「依據在哪一邊」——雙方都有依據／只有一方有依據／雙方都不足——並附雙方原文，
**不判斷相不相合**（比對議題是否相近、時程是否重疊需要另訂規則，之後與穩定性問題一起處理）。

提示詞在 app/matching/prompts/dimensions.yaml。LLM 可注入（測試用假物件）：analyze(philosophy, llm=fake)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping

import yaml

from app.matching import capability

logger = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "dimensions.yaml"

# key → (名稱, 判斷什麼, 輔助比對的既有欄位)；名稱與 ranking_profile／媒合標準一致
DIMENSIONS: dict[str, tuple[str, str, str]] = {
    "topic": ("議題與目標對象", "要解決的議題、服務對象", "SDGs"),
    "feasibility": ("合作可執行性", "團隊、資源、可投入的合作方式", "主辦單位、預算"),
    "cross_border_cost": ("跨國語境與成本", "所在國家、語言、跨國合作條件", "所在區域"),
    "stage_timeline": ("階段與時程", "目前階段、預計時程", "執行期間"),
}
KEYS = tuple(DIMENSIONS)

FOUND, INSUFFICIENT = "有依據", "不足"
BOTH_SIDES, ONE_SIDE, NEITHER = "雙方都有依據", "只有一方有依據", "雙方都沒有依據"


def load_prompt(path: Path | str = PROMPT) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def build_messages(philosophy: str, *, prompt: dict | None = None) -> list[dict]:
    prompt = prompt if prompt is not None else load_prompt()
    dims = "\n".join(f"  {k} {n}：{what}" for k, (n, what, _) in DIMENSIONS.items())
    return [
        {"role": "system", "content": prompt["system"].format(dimensions=dims)},
        {"role": "user", "content": prompt["user"].format(philosophy=philosophy)},
    ]


def judge(philosophy: str, data: Mapping | None) -> dict:
    """LLM 原始回覆 → 驗證後的四維結果（不呼叫 LLM，可單獨測）。"""
    text = philosophy or ""
    data = data if isinstance(data, Mapping) else {}
    out, dropped = {}, []
    for k in KEYS:
        evidence, seen = [], set()
        raw = data.get(k)
        items = raw if isinstance(raw, list) else ([raw] if raw else [])
        for item in items:
            quote = item if isinstance(item, str) else (item.get("quote") or item.get("text") or "") if isinstance(item, Mapping) else ""
            quote = quote if isinstance(quote, str) else str(quote)
            reason = "空白依據" if not quote.strip() else ("不是 philosophy 的逐字子字串" if quote not in text else None)
            if reason:
                dropped.append({"dimension": k, "quote": quote, "reason": reason})
                logger.warning("dimensions: 丟棄 %s 依據 %r（%s）", k, quote, reason)
                continue
            if quote in seen:
                continue
            seen.add(quote)
            evidence.append({"quote": quote, "start": text.index(quote)})
        out[k] = {"name": DIMENSIONS[k][0], "state": FOUND if evidence else INSUFFICIENT, "evidence": evidence,
                  "label": capability.INFERENCE_LABEL}
    return {"label": capability.INFERENCE_LABEL, "dimensions": out, "dropped": dropped}


def analyze(philosophy: str, *, llm: Any = None, prompt: dict | None = None) -> dict:
    """philosophy → 四維各自的原文依據（標「推論（AI，未經 Owner 確認）」）。"""
    if not (philosophy or "").strip():
        return judge("", {})
    llm = llm if llm is not None else capability._default_llm()
    reply = capability._call(llm, build_messages(philosophy, prompt=prompt))
    return judge(philosophy, capability.parse_reply(reply))


def of(judgement: Mapping | None) -> dict:
    """一案的判斷結果（judge_project 的輸出）裡的四維；舊結果沒有 → 全部不足。"""
    d = ((judgement or {}).get("four_dimensions") or {}).get("dimensions") or {}
    return {k: d.get(k) or {"name": DIMENSIONS[k][0], "state": INSUFFICIENT, "evidence": []} for k in KEYS}


def pair(a: Mapping | None, t: Mapping | None) -> dict:
    """兩案 → 每一維的結論（依據在哪一邊）＋雙方原文。沒有分數、沒有門檻。"""
    A, T = of(a), of(t)
    out = {}
    for k in KEYS:
        ha, ht = A[k]["state"] == FOUND, T[k]["state"] == FOUND
        verdict = BOTH_SIDES if ha and ht else (ONE_SIDE if ha or ht else NEITHER)
        out[k] = {"name": DIMENSIONS[k][0], "verdict": verdict,
                  "a_evidence": [e["quote"] for e in A[k]["evidence"]],
                  "target_evidence": [e["quote"] for e in T[k]["evidence"]]}
    return out
