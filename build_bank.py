import csv
import json
import os
import sys

# Default input bank (can be overridden via CLI: python build_bank.py path/to/file.csv)
DEFAULT_INPUT_FILE = "questions_bank_complete.csv"
OUTPUT_JSON = "initial_questions.json"


def load_rows(input_file: str) -> list[dict]:
    if input_file.lower().endswith(".csv"):
        with open(input_file, "r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    import pandas as pd  # Lazy import so CSV mode needs no extra packages

    df = pd.read_excel(input_file)
    return df.to_dict(orient="records")


def convert_to_bank(input_file: str = DEFAULT_INPUT_FILE):
    if not os.path.exists(input_file):
        raise FileNotFoundError(f"لم يتم العثور على الملف: {input_file}")

    rows = load_rows(input_file)
    seen_questions = set()
    questions_list = []

    for row in rows:
        q_raw = row.get("q")
        a_raw = row.get("a")
        cat_raw = row.get("category")
        diff_raw = row.get("difficulty")

        q_text = "" if q_raw is None else str(q_raw).strip()
        a_text = "" if a_raw is None else str(a_raw).strip()
        cat_text = "عامة" if cat_raw is None else (str(cat_raw).strip() or "عامة")
        diff_text = "متوسط" if diff_raw is None else (str(diff_raw).strip() or "متوسط")
        if diff_text not in ("سهل", "متوسط", "صعب"):
            diff_text = "متوسط"

        if not q_text or not a_text or q_text.lower() == "nan" or a_text.lower() == "nan":
            continue
        if cat_text.lower() == "nan":
            cat_text = "عامة"
        if q_text in seen_questions:
            continue

        seen_questions.add(q_text)
        questions_list.append({
            "q": q_text,
            "a": a_text,
            "category": cat_text,
            "difficulty": diff_text,
            "used": False,
        })

    # حفظ الملف المدمج للـ APK
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(questions_list, f, ensure_ascii=False, indent=2)

    print(f"تم تحويل وحفظ {len(questions_list)} سؤال بنجاح في {OUTPUT_JSON}!")

    # تحديث ملف game_data.json الحالي على الكمبيوتر أيضاً إن وجد
    if os.path.exists("game_data.json"):
        with open("game_data.json", "r", encoding="utf-8") as f:
            game_data = json.load(f)
        game_data["questions"] = questions_list
        with open("game_data.json", "w", encoding="utf-8") as f:
            json.dump(game_data, f, ensure_ascii=False, indent=2)
        print("تم تحديث ملف game_data.json الحالي أيضاً!")


if __name__ == "__main__":
    target_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT_FILE
    convert_to_bank(target_file)
