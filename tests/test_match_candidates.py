"""比較清單＝自己的專案＋本站公開對象（yillkid 2026-12-09：一般使用者選不到別人）。"""
import asyncio

from app.apps.match_analysis import handler


class RT:
    def __init__(self, mine, public, allowed=True):
        self.mine, self.public, self.allowed = mine, public, allowed

    def is_allowed(self, name):
        return self.allowed or name != handler.CANDIDATES_TOOL

    async def execute(self, name, args, **kw):
        if name == "list_my_projects":
            return {"status": "ok", "result": {"success": True, "data": {"projects": self.mine}}}
        if name == handler.CANDIDATES_TOOL:
            return {"status": "ok", "result": {"success": True, "data": {"count": len(self.public), "items": self.public}}}
        return {"status": "error", "reason": "unknown"}


MINE = [{"uuid": "a1", "name": "新竹金"}, {"uuid": "a2", "name": "思凡"}]
PUBLIC = [{"uuid": "b1", "name": "職人雞"}, {"uuid": "a2", "name": "思凡"}]


def test_list_all_merges_own_and_public_without_duplicates():
    items = asyncio.run(handler.list_all(RT(MINE, PUBLIC)))
    assert [i["uuid"] for i in items] == ["a1", "a2", "b1"]       # 自己的在前、公開的接後面、不重複
    assert asyncio.run(handler.list_uuids(RT(MINE, PUBLIC))) == ["a1", "a2", "b1"]


def test_old_cms_without_tool_falls_back_to_own():
    items = asyncio.run(handler.list_all(RT(MINE, PUBLIC, allowed=False)))
    assert [i["uuid"] for i in items] == ["a1", "a2"]


def test_candidate_tool_failure_is_not_fatal():
    class Bad(RT):
        async def execute(self, name, args, **kw):
            if name == handler.CANDIDATES_TOOL:
                return {"status": "error", "reason": "HTTP 500"}
            return await super().execute(name, args, **kw)
    assert [i["uuid"] for i in asyncio.run(handler.list_all(Bad(MINE, PUBLIC)))] == ["a1", "a2"]
