"""
App registry: auto-discover apps/*/, expose manifest + dispatcher.

Each app package must define:
  - meta.py with META dict: {id, label, icon, project?, trigger?, is_default?, show_in_menu?,
                             enabled?, inputs?, outputs?, ai?}
  - handler.py with async handle(payload: str, msg) coroutine

Project namespace:
  meta["project"] 預設 "yillkid"。project = 擁有 {apps + nodes + profile} 的範圍
  （虎科 / 縣府 / 機器人部門 / 俊毓個人 …），不是登入帳號。完整命名 = f"{project}.{id}"；
  目前只有 yillkid、id 撞名直接 raise，避免 silent override。
  project 的 profile（LINE 收件人 / 聯絡人）存在 PG projects 表，見 app/projects/registry.py。

啟用矩陣（#127）：
  per-project 啟用清單存 `projects.metadata.enabled_apps`（JSON list；缺省/未設 = None = 全開，
  向後相容）。`core`（平台內建）不受清單影響、永遠可用。過濾是純函式 `filter_enabled`，
  呼叫端（main.py 依登入 project 取 enabled_apps）把 DB 值傳進來，本層不碰 DB。
"""
import logging
from importlib import import_module
from pathlib import Path
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

Handler = Callable[[str, object], Awaitable[None]]

DEFAULT_PROJECT = "yillkid"
DEFAULT_ORDER = 100


class App:
    def __init__(self, meta: dict, handle: Handler):
        self.id: str = meta["id"]
        # 向後相容：舊欄位名 owner 仍接受，逐步遷到 project
        self.project: str = meta.get("project", meta.get("owner", DEFAULT_PROJECT))
        self.label: str = meta.get("label", self.id)
        self.icon: str = meta.get("icon", "🔧")
        self.cl_icon: str = meta.get("cl_icon", "Sparkles")  # Lucide icon for Chainlit
        self.trigger: str | None = meta.get("trigger")
        self.is_default: bool = bool(meta.get("is_default", False))
        self.show_in_menu: bool = bool(meta.get("show_in_menu", True))
        self.enabled: bool = bool(meta.get("enabled", True))
        self.description: str = meta.get("description", "")
        # #127 meta 補 IO schema：查得到就用，沒有就給廉價預設，既有 app 照常 discover/load
        self.inputs: list = meta.get("inputs", [])
        self.outputs: list = meta.get("outputs", [])
        self.ai: bool = bool(meta.get("ai", True))   # 是否屬 AI 功能（#120 工具矩陣要用）
        # ai-eva#237：工具列排序（小的在前；同值照目錄順序）與外觀小標（"new"／"legacy"／None）
        self.order: int = int(meta.get("order", DEFAULT_ORDER))
        self.badge: str | None = meta.get("badge")
        # ai-eva#313：只限 CMS 總管理者／系統管理者（例：媒合紀錄回看）；其他角色不出選單、不派送
        self.admin_only: bool = bool(meta.get("admin_only", False))
        self.handle: Handler = handle

    @property
    def full_id(self) -> str:
        return f"{self.project}.{self.id}"


_APPS: dict[str, App] = {}
_DEFAULT: App | None = None


def discover() -> dict[str, App]:
    global _APPS, _DEFAULT
    if _APPS:
        return _APPS

    apps_dir = Path(__file__).parent
    for sub in sorted(apps_dir.iterdir()):
        if not sub.is_dir() or sub.name.startswith("_") or sub.name.startswith("."):
            continue
        try:
            meta = import_module(f"app.apps.{sub.name}.meta").META
            handle = import_module(f"app.apps.{sub.name}.handler").handle
            app = App(meta, handle)
            if app.id in _APPS:
                existing = _APPS[app.id]
                raise RuntimeError(
                    f"App id collision: '{app.id}' from project='{app.project}' conflicts with "
                    f"existing project='{existing.project}'. Rename one, or switch dispatch to "
                    f"full_id (<project>.<id>) form."
                )
            _APPS[app.id] = app
            if app.is_default:
                _DEFAULT = app
            logger.info(
                "Loaded app: %s (project=%s, trigger=%s, default=%s)",
                app.id, app.project, app.trigger, app.is_default,
            )
        except Exception as e:
            logger.exception("Failed to load app '%s': %s", sub.name, e)

    if _DEFAULT is None and _APPS:
        _DEFAULT = next(iter(_APPS.values()))
        logger.warning("No is_default app, using first: %s", _DEFAULT.id)
    return _APPS


def menu_apps() -> list[App]:
    """會出現在工具選單的 app（也給 Action 按鈕用）。"""
    discover()
    return _ordered([
        a for a in _APPS.values()
        if a.show_in_menu and a.enabled and not a.is_default
    ])


def _ordered(apps: list[App]) -> list[App]:
    """依 meta order 排（#237：尋找媒合夥伴第一、舊版媒合最後）；同 order 保持原順序（sorted 是穩定的）。"""
    return sorted(apps, key=lambda a: a.order)


# 平台內建 app 的 project — 通用 app（chat / search …）放這，不受啟用矩陣影響
CORE_PROJECT = "core"


def filter_enabled(apps: list[App], enabled: set[str] | None) -> list[App]:
    """套用 per-project 啟用矩陣（#127）。

    enabled=None（metadata.enabled_apps 未設）→ 全開，行為等同現狀。
    enabled=set → 只留 {id / project.id} 在其中，或 project==core（平台內建永遠可用）。
    純函式：DB 值由呼叫端帶進來，可單元測試。
    """
    if enabled is None:
        return list(apps)
    return [
        a for a in apps
        if a.project == CORE_PROJECT or a.id in enabled or a.full_id in enabled
    ]


def is_enabled_for(app: App, project: str, enabled: set[str] | None) -> bool:
    """單一 app 對某 project 是否啟用（dispatch guard；core 永遠可用）。"""
    if app.project == CORE_PROJECT:
        return True
    if enabled is None:
        return True
    return app.id in enabled or app.full_id in enabled


def role_allows(app: App, role_apps: dict | None) -> bool:
    """角色層開關（tplanet-multi-tenant#308）：CMS manifest 的 `apps` = {app_id: bool}。

    啟用矩陣（enabled_apps）是 per-project；這層是 per-role（例：一般使用者不可用法規檢核）。
    role_apps=None（非 SSO、或 CMS 尚未帶 apps）→ 不限制，行為等同現狀。
    app 不在 role_apps 裡 → 不限制（CMS 只列出有角色限制的 app）。
    值不是 True 就擋（CMS 說了算，型別錯也不放行）。
    """
    if app is not None and getattr(app, "admin_only", False):
        return bool(role_apps) and role_apps.get("__admin__") is True
    if not role_apps or app is None:
        return True
    if app.id not in role_apps:
        return True
    return role_apps[app.id] is True


def filter_role(apps: list[App], role_apps: dict | None) -> list[App]:
    """選單／按鈕用：濾掉該角色不能開的 app。"""
    return [a for a in apps if role_allows(a, role_apps)]


def chainlit_commands(enabled: set[str] | None = None) -> list[dict]:
    """CommandDict list for cl.context.emitter.set_commands()。

    enabled（可選）：某登入 project 的啟用矩陣。None = 全開（向後相容）。
    """
    discover()
    if enabled is None:
        return [
            {
                "id": a.id,
                "description": a.label,
                "icon": a.cl_icon,
                "persistent": True,
            }
            for a in menu_apps()
        ]
    candidates = menu_apps()
    return [
        {
            "id": a.id,
            "description": a.label,
            "icon": a.cl_icon,
            "persistent": True,
        }
        for a in filter_enabled(candidates, enabled)
    ]


def get_by_id(app_id: str) -> App | None:
    discover()
    return _APPS.get(app_id)


def default_app() -> App | None:
    discover()
    return _DEFAULT


def apps_for_project(project: str, enabled: set[str] | None = None) -> list[App]:
    """某個 project 看得到的 app = 自己的 + core 的，再套啟用矩陣。

    給未來 project-aware 的 surface 用（機器人 / 多租戶 web）。
    目前 webchat 仍走 chainlit_commands() 顯示全部，不依賴這個。
    enabled（可選）：該 project 的啟用矩陣；None = 全開。
    """
    discover()
    own = [
        a for a in _APPS.values()
        if a.project == project or a.project == CORE_PROJECT
    ]
    return filter_enabled(own, enabled)