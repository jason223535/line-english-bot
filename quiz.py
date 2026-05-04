import random
from word_service import fetch_word_data, load_word_list

# 暫存進行中的測驗狀態（生產環境可改用 Redis）
_quiz_state: dict[str, dict] = {}


def start_quiz(user_id: str, word: str, quiz_type: str = "multiple") -> str:
    """建立測驗並回傳題目文字"""
    data = fetch_word_data(word)
    if not data:
        return "❌ 找不到這個單字的資料，請重試。"

    if quiz_type == "multiple":
        return _multiple_choice(user_id, word, data)
    else:
        return _fill_in_blank(user_id, word, data)


def _multiple_choice(user_id: str, word: str, data: dict) -> str:
    correct = data["definitions"][0]

    # 從其他單字抓干擾選項
    distractors = _get_distractors(word, correct)
    options = [correct] + distractors[:3]
    random.shuffle(options)

    labels = ["A", "B", "C", "D"]
    correct_label = labels[options.index(correct)]

    _quiz_state[user_id] = {
        "word": word,
        "type": "multiple",
        "answer": correct_label,
        "options": dict(zip(labels, options)),
    }

    lines = [f"📝 測驗：**{word.upper()}** 的意思是？\n"]
    for label, opt in zip(labels, options):
        lines.append(f"{label}. {opt}")
    lines.append("\n請回覆 A / B / C / D")
    return "\n".join(lines)


def _fill_in_blank(user_id: str, word: str, data: dict) -> str:
    examples = data.get("examples", [])
    if not examples:
        return _multiple_choice(user_id, word, data)

    sentence = examples[0]
    blanked = sentence.replace(word, "______").replace(word.capitalize(), "______")

    _quiz_state[user_id] = {
        "word": word,
        "type": "fill",
        "answer": word.lower(),
    }

    return (
        f"✏️ 填空題：請填入正確單字\n\n"
        f"「{blanked}」\n\n"
        f"💡 提示：{data['part_of_speech']}\n"
        f"請直接輸入答案"
    )


def check_answer(user_id: str, user_input: str) -> tuple[bool, str]:
    """回傳 (是否正確, 回覆訊息)"""
    state = _quiz_state.get(user_id)
    if not state:
        return False, "⚠️ 目前沒有進行中的測驗，請先輸入「測驗」開始。"

    word = state["word"]
    correct = state["answer"]
    quiz_type = state["type"]
    user_ans = user_input.strip().upper() if quiz_type == "multiple" else user_input.strip().lower()

    is_correct = user_ans == correct.upper() if quiz_type == "multiple" else user_ans == correct

    del _quiz_state[user_id]

    data = fetch_word_data(word)
    full_def = data["definitions"][0] if data else ""

    if is_correct:
        msg = (
            f"🎉 答對了！\n\n"
            f"**{word.upper()}** → {full_def}\n\n"
            f"繼續加油！"
        )
    else:
        if quiz_type == "multiple":
            correct_text = state["options"].get(correct, "")
            msg = (
                f"❌ 答錯了，正確答案是 **{correct}. {correct_text}**\n\n"
                f"**{word.upper()}** → {full_def}\n\n"
                f"加入複習清單，下次再挑戰！"
            )
        else:
            msg = (
                f"❌ 答錯了，正確答案是 **{correct}**\n\n"
                f"**{word.upper()}** → {full_def}\n\n"
                f"加入複習清單，下次再挑戰！"
            )

    return is_correct, msg


def has_active_quiz(user_id: str) -> bool:
    return user_id in _quiz_state


def get_quiz_type_from_input(text: str) -> str:
    if "填空" in text:
        return "fill"
    return "multiple"


def _get_distractors(word: str, correct_def: str) -> list[str]:
    """從其他單字定義抓干擾選項"""
    candidates = ["模糊的、不明確的", "有益的、受益的", "謹慎的、小心的", "真誠的、真實的",
                  "不可避免的", "促進、幫助", "提出假設", "合理化、證明正當"]
    distractors = [c for c in candidates if c != correct_def]
    random.shuffle(distractors)
    return distractors[:3]
