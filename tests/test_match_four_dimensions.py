"""#300 四維：LLM 找原文依據、程式驗證逐字、兩案只說依據在哪一邊；不打分、不設門檻。"""
import json

from app.matching import dimensions as D

TEXT = "我們在桃園服務偏鄉長者，由 5 位社工與志工團隊執行，預計 2027 年擴大到全縣；目前與日本團體交流。"


def fake_llm(reply):
    return lambda messages: json.dumps(reply, ensure_ascii=False)


def test_valid_quotes_kept_invalid_dropped():
    r = D.analyze(TEXT, llm=fake_llm({
        "topic": [{"quote": "服務偏鄉長者"}],
        "feasibility": [{"quote": "由 5 位社工與志工團隊執行"}, {"quote": "我們有充足經費"}],   # 第二段原文沒有
        "cross_border_cost": [{"quote": "目前與日本團體交流"}],
        "stage_timeline": [{"quote": "預計 2027 年擴大到全縣"}, {"quote": "預計 2027 年擴大到全縣"}],   # 重複
    }))
    d = r["dimensions"]
    assert [d[k]["state"] for k in D.KEYS] == [D.FOUND] * 4
    assert [e["quote"] for e in d["feasibility"]["evidence"]] == ["由 5 位社工與志工團隊執行"]
    assert len(d["stage_timeline"]["evidence"]) == 1
    assert r["dropped"] and r["dropped"][0]["reason"] == "不是 philosophy 的逐字子字串"
    assert all(TEXT[e["start"]:e["start"] + len(e["quote"])] == e["quote"] for k in D.KEYS for e in d[k]["evidence"])


def test_missing_and_bad_replies_mean_insufficient():
    r = D.analyze(TEXT, llm=fake_llm({"topic": []}))
    assert {r["dimensions"][k]["state"] for k in D.KEYS} == {D.INSUFFICIENT}
    assert D.analyze(TEXT, llm=lambda m: "壞掉的回覆")["dimensions"]["topic"]["state"] == D.INSUFFICIENT
    assert D.analyze("", llm=None)["dimensions"]["topic"]["state"] == D.INSUFFICIENT   # 空原文不呼叫 LLM


def test_pair_says_where_the_evidence_is_without_scores():
    a = {"four_dimensions": D.judge(TEXT, {"topic": ["服務偏鄉長者"], "stage_timeline": ["預計 2027 年擴大到全縣"]})}
    t = {"four_dimensions": D.judge("社區長者照顧", {"topic": ["社區長者照顧"]})}
    p = D.pair(a, t)
    assert p["topic"]["verdict"] == D.BOTH_SIDES and p["topic"]["target_evidence"] == ["社區長者照顧"]
    assert p["stage_timeline"]["verdict"] == D.ONE_SIDE
    assert p["feasibility"]["verdict"] == D.NEITHER
    assert not any(isinstance(v, (int, float)) for d in p.values() for v in d.values())   # 沒有任何數字


def test_old_judgement_without_four_dimensions_is_insufficient():
    assert {v["verdict"] for v in D.pair({}, None).values()} == {D.NEITHER}


def test_prompt_lists_four_dimensions_and_forbids_scores():
    sys = D.build_messages("x")[0]["content"]
    for name, _, _ in D.DIMENSIONS.values():
        assert name in sys
    assert "不要打分數" in sys and "逐字存在" in sys
