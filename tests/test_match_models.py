"""媒合兩組模型可分開設定（Lani 2026-12-09）：建議卡 MATCH_CARDS_MODEL、問 Eva MATCH_ASK_MODEL。"""
import importlib

import app.core.llm as llm_mod


def _capture(monkeypatch):
    seen = []
    monkeypatch.setattr(llm_mod, "make_llm", lambda **kw: seen.append(kw) or object())
    return seen


def test_temperature_for_gpt5_family():
    assert llm_mod.temperature_for("openai-5.4-xiaozhen", 0) == 1
    assert llm_mod.temperature_for("gpt-5-mini", 0.3) == 1
    assert llm_mod.temperature_for("cloud-fast", 0.3) == 0.3
    assert llm_mod.temperature_for(None, 0) == 0


def test_cards_and_ask_models_are_separate(monkeypatch):
    import app.settings as settings
    monkeypatch.setattr(settings, "MATCH_CARDS_MODEL", "openai-5.4-xiaozhen")
    monkeypatch.setattr(settings, "MATCH_ASK_MODEL", "cloud-fast")
    seen = _capture(monkeypatch)
    from app.matching import cards
    from app.apps.match_analysis import task
    cards._default_llm()
    task._text_llm()
    assert seen[0]["alias"] == "openai-5.4-xiaozhen" and seen[0]["temperature"] == 1 and seen[0]["json_mode"] is True
    assert seen[1]["alias"] == "cloud-fast" and seen[1]["temperature"] == 0.3 and seen[1]["json_mode"] is False


def test_unset_means_default_model(monkeypatch):
    import app.settings as settings
    monkeypatch.setattr(settings, "MATCH_CARDS_MODEL", "")
    monkeypatch.setattr(settings, "MATCH_ASK_MODEL", "")
    seen = _capture(monkeypatch)
    from app.matching import cards
    from app.apps.match_analysis import task
    cards._default_llm(); task._text_llm()
    assert seen[0]["alias"] is None and seen[1]["alias"] is None


def test_live_run_uses_cards_default_not_judging_llm(monkeypatch):
    """實站 _run 傳入 llm=None：判斷用自己的預設、建議卡用 cards._default_llm（MATCH_CARDS_MODEL）。"""
    import inspect
    from app.apps.match_analysis import task
    src = inspect.getsource(task._suggest)
    assert "cards.build_cards(matched, [pa, *pts], llm=llm" in src
    from app.matching import cards
    assert "llm = _default_llm()" in inspect.getsource(cards.build_cards)
