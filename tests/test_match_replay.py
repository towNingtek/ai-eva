"""#313 第 2 件：媒合紀錄回看的階段組裝（純函式）。"""
from app.matching import replay


def rec(invite_payload=None):
    events = [
        {"kind": "candidate", "target": "B", "created_at": "2026-12-14T11:31:17"},
        {"kind": "candidate", "target": "C", "created_at": "2026-12-14T11:31:17"},
        {"kind": "ranked", "payload": {"order": ["B", "C"]}, "created_at": "2026-12-14T11:31:18"},
        {"kind": "status", "payload": {"type": "cards", "cards": [{"rank": 1, "name": "B 專案", "target": "B", "fields": {"為何推薦": "互補"}}]},
         "created_at": "2026-12-14T11:31:18"},
    ]
    if invite_payload is not None:
        events.append({"kind": "invite", "target": "B", "payload": invite_payload, "created_at": "2026-12-14T11:32:00"})
    return {"run": {"id": 120, "tenant": "sechome", "initiator": "1515", "project_a": "A", "targets": ["B", "C"],
                    "standard_version": "0.1.1", "ranking_config_version": "r1", "created_at": "2026-12-14T11:31:17"},
            "judgements": [{"target": "B", "dimension": "need_offer", "verdict": "單向互補", "created_at": "2026-12-14T11:31:17",
                            "evidence": {"a_needs_target_offers": [{"name": "人才與專業", "need_evidence": ["需要專業人才"], "offer_evidence": ["提供顧問"]}]}}],
            "events": events}


TL = {"invite": {"id": 27, "status": "accepted"}, "stage": "started", "events": [
    {"action": "invite", "side": "initiator", "created_at": "2026-12-14T11:32:00"},
    {"action": "respond", "note": "more_info", "side": "invitee", "created_at": "2026-12-14T11:33:00"},
    {"action": "respond", "note": "accept", "side": "invitee", "created_at": "2026-12-14T11:34:00"},
    {"action": "confirm", "note": "willing", "side": "initiator", "created_at": "2026-12-14T11:35:00"},
    {"action": "draft_edit", "note": "goal", "side": "invitee", "created_at": "2026-12-14T11:36:00"},
    {"action": "confirm", "note": "start", "side": "invitee", "created_at": "2026-12-14T11:40:00"},
]}


def test_stages_in_order_with_cms_follow_ups():
    st = replay.build(rec({"result": "ok", "invite_id": 27}), {27: TL}, {"A": "新竹金", "B": "職人雞"})
    assert [s["stage"] for s in st] == ["run", "candidates", "judgements", "ranking", "cards", "invite", "cms"]
    assert "新竹金" in st[0]["items"][1] and "職人雞" in st[1]["items"][0]
    assert "需要專業人才" in st[2]["items"][0]
    assert st[3]["items"][0] == "1. 職人雞"
    assert "邀請 #27" in st[5]["items"][0]
    cms = st[6]["items"]
    assert [x.split("　", 1)[1] for x in cms] == [
        "受邀方　回覆邀請：想多了解", "受邀方　回覆邀請：願意", "發起方　確認合作關卡：第 1 關 願意合作",
        "受邀方　編輯合作草稿：合作目標", "受邀方　確認合作關卡：第 3 關 正式開始"]
    assert st[6]["detail"] == {"status": "accepted", "agreement_stage": "started"}


def test_old_record_without_invite_id_says_so():
    st = replay.build(rec({"result": "ok"}))
    assert "沒有邀請編號" in st[5]["items"][0] and all(s["stage"] != "cms" for s in st)


def test_cms_unreadable_is_reported_not_guessed():
    st = replay.build(rec({"result": "ok", "invite_id": 27}), {})
    assert st[-1]["stage"] == "cms" and "讀不到" in st[-1]["items"][0]


def test_invite_ids_and_markdown():
    r = rec({"result": "ok", "invite_id": 27})
    assert replay.invite_ids(r) == [27]
    md = replay.to_markdown(replay.build(r, {27: TL}), 120)
    assert md.startswith("## 媒合紀錄 #120 回看") and "### 7. 邀請 #27 之後（CMS）" in md


def test_empty_record_does_not_crash():
    st = replay.build({"run": {}, "events": [], "judgements": []})
    assert [s["stage"] for s in st] == ["run", "candidates", "judgements", "ranking", "cards", "invite"]
