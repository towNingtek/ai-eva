"""媒合 MVP 1.5 紅框 1、2（#294、#295；yillkid 2026-12-14 決定）：
資料不足一定先補問且同意寫回才能開始、負責人＝擁有者帳號有效／本站／有 email、補問 3–5 題含第 5 題。"""
import pytest

from app.matching import capability
from app.matching import readiness as ready
from app.apps.match_analysis import task

LANGS = ("zh", "en", "ja", "ko")


def items(**states):
    base = {k: ready.OK for k in ready.ITEMS}
    base.update(states)
    return [{"key": k, "state": v} for k, v in base.items()]


# ── 紅框 1 K1：需要／能提供沒有依據 → 不能開始；不夠具體 → 不擋 ──────────────

@pytest.mark.parametrize("states, reasons", [
    ({"need": "missing"}, ["need_missing"]),
    ({"offer": "missing"}, ["offer_missing"]),
    ({"need": "missing", "offer": "missing"}, ["need_missing", "offer_missing"]),
])
def test_missing_need_or_offer_blocks(states, reasons):
    g = ready.gate(items(**states))
    assert g["blocked"] is True and sorted(g["reasons"]) == sorted(reasons)


def test_vague_or_other_items_do_not_block():
    assert ready.gate(items(need="vague", scale="missing", collab="missing", issue="missing"))["blocked"] is False


def test_build_reports_gate_and_complete_follows_it():
    empty = ready.build(capability.judge("", {}), "", a="a", lang="zh")
    assert empty["gate"]["blocked"] is True and empty["complete"] is False


# ── 紅框 1 K4：負責人＝擁有者帳號有效、本站、有 email ─────────────────────

def test_owner_problem_blocks_and_lists_issues():
    g = ready.gate(items(), {"owner_ok": False, "owner_issues": ["no_email"]})
    assert g["blocked"] is True and g["reasons"] == ["owner"] and g["owner_issues"] == ["no_email"]


def test_owner_ok_or_unknown_does_not_block():
    assert ready.gate(items(), {"owner_ok": True, "owner_issues": []})["blocked"] is False
    assert ready.gate(items(), None)["blocked"] is False          # 舊版 CMS 沒給 → 不擋


# ── 伺服器端再擋一次（畫面被繞過也不行） ───────────────────────────────────

def _task(readiness, gated=True):
    return {"task_id": "t", "status": "select", "gated": gated, "initiable": ["a"],
            "projects": [{"uuid": u, "name": u} for u in "abcd"], "readiness": readiness}


def test_server_rejects_start_without_readiness_or_when_blocked():
    assert task._validate(_task({}), "a", ["b", "c"])                                   # 還沒檢查
    assert task._validate(_task({"a": "a", "state": "checking"}), "a", ["b", "c"])      # 檢查中
    assert task._validate(_task({"a": "a", "state": "ready", "rechecking": True,
                                 "gate": {"blocked": False}}), "a", ["b", "c"])          # 寫回後重判中
    blocked = {"a": "a", "state": "ready", "gate": {"blocked": True, "reasons": ["need_missing", "owner"]}}
    msg = task._validate(_task(blocked), "a", ["b", "c"])
    assert "需要什麼" in msg and "負責人" in msg


def test_server_allows_start_when_gate_passes_or_on_readiness_error():
    ok = {"a": "a", "state": "ready", "gate": {"blocked": False, "reasons": []}}
    assert task._validate(_task(ok), "a", ["b", "c"]) is None
    assert task._validate(_task({"a": "a", "state": "error"}), "a", ["b", "c"]) is None   # 系統故障不卡死使用者
    assert task._validate(_task({}, gated=False), "a", ["b", "c"]) is None               # 離線替身


def test_only_initiator_is_gated_not_targets():
    """只擋發起方：比較對象資料不足不影響能不能開始。"""
    ok = {"a": "a", "state": "ready", "gate": {"blocked": False, "reasons": []}}
    assert task._validate(_task(ok), "a", ["b", "c"]) is None    # b、c 沒有準備度也照樣可開始


# ── 紅框 2 K2：補問 3–5 題、第 5 題四語 ─────────────────────────────────

def test_question_count_follows_missing_items_up_to_five():
    for n in range(1, 6):
        weak = {k: ready.MISSING for k in ready.ASK_ORDER[:n]}
        assert len(ready.questions(items(**weak), "zh")) == n


def test_fifth_question_in_four_languages():
    want = {"zh": "你們想解決什麼議題、服務哪些對象？"}
    for lang in LANGS:
        q = ready.question("issue", lang)
        assert q["text"].strip() and 2 <= len(q["options"]) <= 4
        if lang in want:
            assert q["text"] == want[lang]
    assert ready.question("issue", "en")["text"] != ready.question("issue", "zh")["text"]


def test_issue_item_detected_from_philosophy():
    res = ready.assess(capability.judge("", {}), "我們服務偏鄉長者，想解決照顧人力不足的問題。")
    assert {i["key"]: i["state"] for i in res["items"]}["issue"] == ready.OK


def test_gate_messages_exist_in_four_languages():
    from app.matching import i18n as mi
    for key in ("gate.need", "gate.offer", "gate.owner", "gate.unchecked"):
        texts = {mi.msg(key, l) for l in LANGS}
        assert len(texts) == 4 and all(t.strip() for t in texts)
