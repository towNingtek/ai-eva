# match_replay app —— 媒合紀錄回看（ai-eva#313）。只限總管理者、系統管理者（站台擁有者 hosters[0] 亦可，見 records.can_query）。
# 列出最近的媒合；選一筆 → 一步步看同一次媒合的每個階段（發起、候選、判斷、排序、建議卡、邀請，
# 以及用邀請 id 從 CMS 讀回的回覆、三關確認、草稿編輯）。不用直接讀資料庫。
META = {
    "id": "match_replay",
    "project": "sechome",
    "label": "媒合紀錄回看",
    "order": 90,
    "icon": "🗂️",
    "cl_icon": "History",
    "is_default": False,
    "show_in_menu": True,
    "admin_only": True,
    "description": "管理者用：選一次媒合，依序回看發起、候選、判斷、排序、建議卡、邀請，以及邀請後的回覆、三關確認、草稿編輯。",
    "inputs": [],
    "outputs": [],
    "ai": False,
}
