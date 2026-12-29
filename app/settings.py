import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_API_BASE = os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
WEB_SEARCH_TOP_K = int(os.getenv("WEB_SEARCH_TOP_K", "5"))

LITELLM_API_BASE = os.getenv("LITELLM_API_BASE", "http://host.docker.internal:4000/v1")
LITELLM_API_KEY = os.getenv("LITELLM_API_KEY", "").strip()
LITELLM_LINE_KEY = os.getenv("LITELLM_LINE_KEY", "").strip()
LITELLM_DEFAULT_MODEL = os.getenv("LITELLM_DEFAULT_MODEL", "cloud-fast")
LITELLM_CHEAP_MODEL = os.getenv("LITELLM_CHEAP_MODEL", "local-cheap")
# 媒合兩組模型可分開設定（Lani 2026-12-09：測試站建議卡、問 Eva 用 gpt-5.4，其他維持預設）。
# 空字串＝跟 LITELLM_DEFAULT_MODEL。
MATCH_CARDS_MODEL = os.getenv("MATCH_CARDS_MODEL", "").strip()
MATCH_ASK_MODEL = os.getenv("MATCH_ASK_MODEL", "").strip()
# 舊版「專案媒合」（project_match）的模型；空字串＝跟 LITELLM_DEFAULT_MODEL（townway#123：
# 測試站設成與正式站相同的模型，前後速度比較才有意義）。
PROJECT_MATCH_MODEL = os.getenv("PROJECT_MATCH_MODEL", "").strip()

LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "").strip()
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
