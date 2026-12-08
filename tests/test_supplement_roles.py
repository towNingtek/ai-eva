"""補問答案直接成為需要／能提供（yillkid 2026-12-08：補了「需要專業人才」還是沒有連線）。"""
from app.matching import capability, supplement_roles as sr

PHIL = ("新竹金以竹纖維材料為核心。\n\n【補充｜來源：AI-Eva 媒合補問，yillkid@gmail.com 於 2026-11-30 23:01 確認附加】\n"
        "你需要什麼：專業人才\n\n【補充｜來源：AI-Eva 媒合補問，yillkid@gmail.com 於 2026-11-30 23:04 確認附加】\n"
        "你需要什麼：資金或資源\n\n【補充｜…】\n你能提供什麼：場地與空間、Skilled people")


def test_lines_map_to_categories():
    roles = sr.supplement_roles(PHIL)
    assert ("B5", "need", "你需要什麼：專業人才") in roles
    assert ("B1", "offer", "你能提供什麼：場地與空間、Skilled people") in roles
    assert not any(line.endswith("資金或資源") for _, _, line in roles)       # 沒有對應類別，不猜


def test_merge_turns_wrong_offer_into_need_and_keeps_ai_evidence():
    # AI 把「需要專業人才」判成能提供人才（實測 gpt-5.4），另有 B2 能提供
    ai = capability.judge(PHIL, {"B5": [{"quote": "你需要什麼：專業人才", "kind": "concrete"}],
                                 "B2": [{"quote": "竹纖維材料", "kind": "concrete"}]})
    out = sr.merge(ai, PHIL)
    caps = out["capabilities"]
    assert caps["B5"]["direction"] == capability.NEED
    assert caps["B5"]["evidence"][0]["quote"] == "你需要什麼：專業人才"
    assert caps["B2"]["direction"] == capability.OFFER                     # AI 的其他判斷不動
    assert caps["B1"]["direction"] == capability.OFFER                     # 補問的能提供也加上
    for c in caps.values():                                                # 依據一定是逐字原文
        for e in c.get("evidence") or []:
            assert e["quote"] in PHIL


def test_no_supplement_no_change():
    ai = capability.judge("只有介紹。", {})
    assert sr.merge(ai, "只有介紹。") == ai


def test_judge_project_applies_supplement(monkeypatch):
    from app.apps.match_analysis import handler
    monkeypatch.setattr(capability, "analyze", lambda text, llm=None: capability.judge(text, {}))
    out = handler.judge_project({"philosophy_text": PHIL})
    assert out["capabilities"]["B5"]["direction"] == capability.NEED
