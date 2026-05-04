import os
import re
import random
import requests
from functools import lru_cache

MW_API_KEY = os.getenv("MW_API_KEY", "")
MW_BASE_URL = "https://www.dictionaryapi.com/api/v3/references/collegiate/json"

# ── CEFR / TOEIC 分級單字（精選範例，實際清單從 CSV 載入）──────────────
LEVEL_WORDS = {
    "A1": ["apple", "book", "cat", "day", "eat", "family", "go", "happy", "idea", "jump"],
    "A2": ["achieve", "brave", "careful", "decide", "effort", "famous", "gather", "honest", "imagine", "journey"],
    "B1": ["ambiguous", "beneficial", "cautious", "dedicate", "elaborate", "facilitate", "genuine", "hypothesis", "inevitable", "justify"],
    "B2": ["abate", "benevolent", "cogent", "daunting", "eloquent", "fallacious", "gregarious", "hindrance", "imminent", "juxtapose"],
    "TOEIC": ["agenda", "budget", "colleague", "deadline", "efficient", "forecast", "generate", "headquarters", "implement", "negotiate"],
    "學測": ["abandon", "absence", "accomplish", "accurate", "adapt", "admire", "affect", "aggressive", "aid", "alarm"],
}

# 記憶技巧對照表（常見字根）
ROOTS = {
    "amb": "兩邊（ambi = both）",
    "bene": "好的（benefit, benevolent）",
    "cog": "知道（cognition, recognize）",
    "ded": "給予（dedicate, dedication）",
    "fac": "做（facilitate, factory）",
    "greg": "群體（gregarious, aggregate）",
    "hyp": "過度（hypothesis, hyperactive）",
    "just": "正確（justify, justice）",
}


def load_word_list(level: str) -> list[str]:
    """從 CSV 載入分級單字，若無則用內建清單"""
    csv_path = f"word_lists/{level.lower()}.csv"
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    return LEVEL_WORDS.get(level, LEVEL_WORDS["B1"])


def pick_daily_word(level: str, exclude: list[str]) -> str:
    """從分級清單挑一個還沒學過的單字"""
    words = load_word_list(level)
    available = [w for w in words if w not in exclude]
    if not available:
        available = words  # 全學過就重新開始
    return random.choice(available)


@lru_cache(maxsize=200)
def fetch_word_data(word: str) -> dict | None:
    """呼叫 Merriam-Webster API 取得單字資料"""
    if not MW_API_KEY:
        return _mock_word_data(word)

    try:
        resp = requests.get(f"{MW_BASE_URL}/{word}", params={"key": MW_API_KEY}, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        if not data or isinstance(data[0], str):
            return None
        return _parse_mw(word, data[0])
    except Exception:
        return _mock_word_data(word)


def _clean_mw_tags(text: str) -> str:
    """清除 Merriam-Webster 的格式標籤"""
    return re.sub(r"\{[^}]+\}", "", text).strip()


def translate_to_chinese(text: str) -> str:
    """用 MyMemory 免費 API 翻譯成中文（無需 API Key）"""
    try:
        resp = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": text, "langpair": "en|zh-TW"},
            timeout=5,
        )
        result = resp.json()
        translated = result["responseData"]["translatedText"]
        # 若回傳是英文（翻譯失敗）就回傳空字串
        if translated and translated != text:
            return translated
    except Exception:
        pass
    return ""


def _parse_mw(word: str, entry: dict) -> dict:
    """解析 MW API 回傳格式"""
    fl = entry.get("fl", "")
    shortdef = entry.get("shortdef", [])
    prs = entry.get("hwi", {}).get("prs", [])
    phonetic = prs[0].get("mw", "") if prs else ""

    # 取例句並清除標籤
    examples = []
    for sense in entry.get("def", [{}])[0].get("sseq", []):
        for item in sense:
            if item[0] == "sense":
                dt = item[1].get("dt", [])
                for d in dt:
                    if d[0] == "vis":
                        for vis in d[1]:
                            ex = _clean_mw_tags(vis.get("t", ""))
                            if ex:
                                examples.append(ex)
                                break
                if examples:
                    break

    # 取第一個定義翻成中文
    chinese = translate_to_chinese(shortdef[0]) if shortdef else ""

    return {
        "word": word,
        "phonetic": phonetic,
        "part_of_speech": fl,
        "definitions": shortdef[:3],
        "chinese": chinese,
        "examples": examples[:2],
    }


def _mock_word_data(word: str) -> dict:
    """沒有 API Key 時的測試資料"""
    return {
        "word": word,
        "phonetic": "/wɜːrd/",
        "part_of_speech": "noun / adjective",
        "definitions": [f"（範例）{word} 的定義一", f"（範例）{word} 的定義二"],
        "chinese": "（範例中文意思）",
        "examples": [f"This is an example sentence using {word}.", f"She used {word} in her essay."],
    }


def get_chinese_hint(word: str) -> str:
    """簡易字根記憶提示（可擴充）"""
    for root, meaning in ROOTS.items():
        if root in word.lower():
            return f"字根 **{root}** → {meaning}"
    return f"嘗試把 **{word}** 拆成音節記憶"


def format_word_message(data: dict) -> str:
    """組成 LINE 訊息文字"""
    defs = "\n".join(f"  {i+1}. {d}" for i, d in enumerate(data["definitions"]))
    exs = "\n".join(f"  • {e}" for e in data["examples"])
    hint = get_chinese_hint(data["word"])
    chinese = data.get("chinese", "")
    chinese_line = f"🇹🇼 中文：{chinese}\n\n" if chinese else ""

    return (
        f"📚 今日單字：{data['word'].upper()}\n"
        f"🔊 音標：/{data['phonetic']}/\n"
        f"📝 詞性：{data['part_of_speech']}\n\n"
        f"{chinese_line}"
        f"📖 英文定義：\n{defs}\n\n"
        f"💬 例句：\n{exs}\n\n"
        f"🧠 記憶技巧：{hint}\n\n"
        f"─────────────────\n"
        f"✅ 已學會   🔄 再複習   📝 開始測驗"
    )
