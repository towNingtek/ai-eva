"""問 Eva／完成後常見問題／追問／補充我方資料（yillkid 2026-11-30）。"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.apps.match_analysis import task

KEYS = {"B1": "空間與場域", "B3": "服務與體驗", "B6": "社群與關係"}


def _task():
    side = lambda pid, name, m: {"pid": pid, "name": name, "match": m}
    return {
        "task_id": "t1", "status": "done",
        "result": {"a": "a", "keys": KEYS, "pairs": [
            {"pa": "a", "pb": "b", "pair": "a|b", "status": "EXPLORE", "status_text": "可探索",
             "relations": {"互補": [], "共同尋找第三方": [], "可聯合或交流": ["B3"]},
             "counts": {"complement": 0, "third": 0, "peer": 1}}],
            "projects": [side("a", "新竹金", {"B3": {"role": "offer", "evidence": ["竹材體驗課程"]}}),
                         side("b", "思凡農園", {"B3": {"role": "offer", "evidence": ["農場體驗與照顧服務"]}})]},
        "cards": [{"target": "b", "name": "思凡農園", "fields": {"互補性": "兩案都能提供服務與體驗", "待確認": "不足"}}],
    }


def test_pair_context_has_peer_quotes_and_card():
    ctx = task.pair_context(_task(), "b")
    rel = ctx["關係"][0]
    assert rel["種類"] == "可聯合或交流" and rel["類別"] == "服務與體驗"
    assert rel["原文"] == {"新竹金": ["竹材體驗課程"], "思凡農園": ["農場體驗與照顧服務"]}
    assert ctx["建議卡"] == {"互補性": "兩案都能提供服務與體驗"}          # 「不足」的欄位不給
    assert task.pair_context(_task(), "zzz") is None


class Spy:
    def __init__(self, reply="兩案都能提供服務與體驗…要不要聯絡由你決定。"):
        self.calls, self.reply = [], reply

    def invoke(self, msgs):
        self.calls.append(msgs)
        return SimpleNamespace(content=self.reply)


@pytest.fixture
def chat(monkeypatch):
    sent, session = [], {}

    class Msg:
        def __init__(self, content="", **kw):
            self.content, self.kw = content, kw

        async def send(self):
            sent.append((self.content, self.kw))
            return self

    monkeypatch.setattr(task.cl, "Message", Msg)
    monkeypatch.setattr(task.cl, "user_session", SimpleNamespace(get=session.get, set=session.__setitem__))
    monkeypatch.setattr(task, "_lang", lambda: "zh")
    return SimpleNamespace(sent=sent, session=session)


def test_ask_pair_posts_question_then_grounded_answer(chat):
    spy = Spy()
    asyncio.run(task.ask_pair(_task(), {"pb": "b"}, llm=spy))
    assert chat.sent[0][0] == "請說明 新竹金 × 思凡農園"                     # 先顯示使用者這一問
    assert chat.sent[1][0].startswith("兩案都能提供")                         # Eva 回答
    data = json.loads(spy.calls[0][1][1])
    assert data["關係"][0]["原文"]["思凡農園"] == ["農場體驗與照顧服務"]     # 依據交給 Eva
    hist = chat.session["cms_history"]
    assert hist[-2]["content"] == "請說明 新竹金 × 思凡農園" and hist[-1]["role"] == "assistant"   # 可以接著追問


def test_ask_pair_falls_back_when_llm_fails(chat):
    class Boom:
        def invoke(self, msgs):
            raise RuntimeError("down")
    asyncio.run(task.ask_pair(_task(), {"pb": "b"}, llm=Boom()))
    assert "新竹金 × 思凡農園" in chat.sent[-1][0]                           # 退回已存結果的文字說明


def test_followup_questions_depend_on_complements():
    qs = task.followup_questions(_task(), "zh")
    assert len(qs) == 3 and qs[0] == "哪一案最值得先聯絡？" and "為什麼互補都是 0" in qs[1]
    t = _task(); t["result"]["pairs"][0]["counts"]["complement"] = 1
    assert "互補的部分可以怎麼開始" in task.followup_questions(t, "zh")[1]


def test_on_followup_answers_from_this_result(chat, monkeypatch, tmp_path):
    path = tmp_path / "t.json"
    monkeypatch.setattr(task, "context", lambda: (path, None))
    monkeypatch.setattr(task, "_load", lambda p: _task())
    spy = Spy("先聯絡思凡農園…")
    assert asyncio.run(task.on_followup("哪一案最值得先聯絡？", llm=spy))
    assert chat.sent[-1][0] == "先聯絡思凡農園…"
    assert spy.calls[0][-1] == ("user", "哪一案最值得先聯絡？")
    assert "比較對象" in spy.calls[0][1][1]


def test_on_followup_ignored_before_done(chat, monkeypatch, tmp_path):
    monkeypatch.setattr(task, "context", lambda: (tmp_path / "t.json", None))
    monkeypatch.setattr(task, "_load", lambda p: {**_task(), "status": "running"})
    assert not asyncio.run(task.on_followup("hi", llm=Spy()))


def test_supplement_question_is_specific_not_just_insufficient():
    from app.matching import i18n as mi
    q = mi.msg("supplement.q", "zh", name="思凡農園")
    assert "思凡農園" in q and "不足" not in q
    for lang in ("en", "ja", "ko"):
        assert "思凡農園" in mi.msg("supplement.q", lang, name="思凡農園")


def test_consent_understands_ja_ko():
    from app.matching import writeback as wb
    assert wb.parse_consent("はい") and wb.parse_consent("네")
    assert not wb.parse_consent("いいえ") and not wb.parse_consent("아니요")


def test_ask_eva_uses_text_mode_model(monkeypatch):
    """問 Eva／追問回的是白話，不能用 JSON 模式（實站 400：messages must contain the word 'json'）。"""
    seen = {}
    import app.core.llm as llm_mod
    monkeypatch.setattr(llm_mod, "make_llm", lambda **kw: seen.update(kw) or object())
    task._text_llm()
    assert seen.get("json_mode") is False


def test_every_card_goes_to_the_llm():
    """yillkid 2026-12-08：4 張建議卡都交給 AI 寫（對象最多 4 個）。"""
    from app.apps.match_analysis import handler
    assert task.CARD_TOP_N >= handler.MAX_TARGETS
