import json
import os
from datetime import datetime

DIFFICULTIES = ["سهل", "متوسط", "صعب"]
DIFFICULTY_FILTERS = ["الكل", "سهل", "متوسط", "صعب"]

DIFFICULTY_META = {
    "سهل": {"color": "#10B981", "points": 1, "label": "سهل (1 نقطة)"},
    "متوسط": {"color": "#F59E0B", "points": 2, "label": "متوسط (2 نقطة)"},
    "صعب": {"color": "#EF4444", "points": 3, "label": "صعب (3 نقاط)"},
}

GAME_MODE_CLASSIC = "classic"
GAME_MODE_BET = "bet"
GAME_MODE_SUDDEN_DEATH = "sudden_death"

GAME_MODES = {
    GAME_MODE_CLASSIC: "الوضع العادي",
    GAME_MODE_BET: "الرهان والدوبل",
    GAME_MODE_SUDDEN_DEATH: "البقاء للأصلح",
}

PLAY_STYLE_INDIVIDUAL = "individual"
PLAY_STYLE_TEAMS = "teams"

DEFAULT_LIVES = 3
DEFAULT_TIMER_SECONDS = 30
POWERUP_KEYS = ("hint", "swap", "pass", "tea")

REPORT_REASONS = [
    "إجابة خاطئة",
    "خطأ إملائي/صياغة",
    "سؤال مكرر",
    "أخرى",
]

DEFAULT_PLAYERS = [
    {"name": "أحمد", "score": 0},
    {"name": "محمد", "score": 0},
]

DEFAULT_TEAMS = [
    {"name": "طرابيزة 1", "score": 0, "members": []},
    {"name": "طرابيزة 2", "score": 0, "members": []},
]

DEFAULT_QUESTIONS = [
    {"q": "ما هو الكوكب الذي يُسمى بالكوكب الأحمر؟", "a": "المريخ", "category": "علوم", "difficulty": "سهل", "used": False},
    {"q": "كم عدد لاعبي فريق كرة القدم داخل الملعب؟", "a": "11 لاعب", "category": "رياضة", "difficulty": "سهل", "used": False},
    {"q": "ما هي أكبر قارة في العالم من حيث المساحة؟", "a": "آسيا", "category": "جغرافيا", "difficulty": "متوسط", "used": False},
]


def default_powerups() -> dict[str, int]:
    return {k: 1 for k in POWERUP_KEYS}


def normalize_difficulty(value) -> str:
    raw = str(value or "").strip()
    if raw in DIFFICULTIES:
        return raw
    low = raw.lower()
    if low in ("easy", "1"):
        return "سهل"
    if low in ("hard", "difficult", "3"):
        return "صعب"
    if low in ("medium", "normal", "2"):
        return "متوسط"
    return "متوسط"


def get_difficulty_meta(difficulty: str) -> dict:
    return DIFFICULTY_META.get(normalize_difficulty(difficulty), DIFFICULTY_META["متوسط"])


def normalize_question(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    q_text = str(item.get("q", "")).strip()
    a_text = str(item.get("a", "")).strip()
    if not q_text or not a_text:
        return None
    cat_text = str(item.get("category", "عامة") or "عامة").strip() or "عامة"
    diff_text = normalize_difficulty(item.get("difficulty", "متوسط"))
    return {
        "q": q_text,
        "a": a_text,
        "category": cat_text,
        "difficulty": diff_text,
        "used": bool(item.get("used", False)),
    }


def normalize_powerups(raw) -> dict[str, int]:
    base = default_powerups()
    if isinstance(raw, dict):
        for k in POWERUP_KEYS:
            try:
                base[k] = max(0, int(raw.get(k, 1)))
            except (TypeError, ValueError):
                base[k] = 1
    return base


def normalize_participant(item: dict, include_members: bool = False) -> dict | None:
    if not isinstance(item, dict):
        return None
    name = str(item.get("name", "")).strip()
    if not name:
        return None
    try:
        score = max(0, int(item.get("score", 0)))
    except (TypeError, ValueError):
        score = 0
    try:
        lives = max(0, min(DEFAULT_LIVES, int(item.get("lives", DEFAULT_LIVES))))
    except (TypeError, ValueError):
        lives = DEFAULT_LIVES

    result = {
        "name": name,
        "score": score,
        "lives": lives,
        "powerups": normalize_powerups(item.get("powerups")),
    }
    if include_members:
        raw_members = item.get("members", [])
        if isinstance(raw_members, str):
            members = [m.strip() for m in raw_members.replace("،", ",").split(",") if m.strip()]
        elif isinstance(raw_members, list):
            members = [str(m).strip() for m in raw_members if str(m).strip()]
        else:
            members = []
        result["members"] = members
    return result


def build_masked_hint(answer: str) -> str:
    """Create a café hint: first char of each word + underscores + total letter count."""
    text = (answer or "").strip()
    if not text:
        return ""

    words = text.split()
    masked_words = []
    letter_count = 0

    for w in words:
        chars = list(w)
        # Count alphanumeric / Arabic characters in word
        alnum_positions = [idx for idx, ch in enumerate(chars) if ch.isalnum()]
        letter_count += len(alnum_positions)
        if not alnum_positions:
            masked_words.append(w)
            continue

        first_pos = alnum_positions[0]
        parts = []
        for idx, ch in enumerate(chars):
            if idx == first_pos or not ch.isalnum():
                parts.append(ch)
            else:
                parts.append("_")
        masked_words.append(" ".join(parts))

    if letter_count == 1:
        count_label = "حرف واحد"
    elif letter_count == 2:
        count_label = "حرفان"
    elif 3 <= letter_count <= 10:
        count_label = f"{letter_count} حروف"
    else:
        count_label = f"{letter_count} حرف"

    return f"{'   /   '.join(masked_words)} ({count_label})"


def load_reports(reports_file: str) -> list[dict]:
    if not os.path.exists(reports_file):
        return []
    try:
        with open(reports_file, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, list):
            return [r for r in raw if isinstance(r, dict) and r.get("q")]
    except Exception:
        pass
    return []


def save_reports(reports_file: str, reports: list[dict]):
    os.makedirs(os.path.dirname(reports_file) or ".", exist_ok=True)
    tmp_file = f"{reports_file}.tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(reports, f, ensure_ascii=False, indent=2)
        os.replace(tmp_file, reports_file)
    except Exception as ex:
        print("Error saving reports:", ex)


def make_report_entry(q: str, a: str, category: str, reason: str, note: str = "") -> dict:
    return {
        "q": (q or "").strip(),
        "a": (a or "").strip(),
        "category": (category or "عامة").strip() or "عامة",
        "reason": (reason or "أخرى").strip(),
        "note": (note or "").strip(),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def format_reports_for_clipboard(reports: list[dict]) -> str:
    if not reports:
        return "لا توجد بلاغات حالياً."
    lines = [f"=== بلاغات أسئلة قعدة معاشات ({len(reports)}) ==="]
    for i, r in enumerate(reports, start=1):
        lines.append(f"\n{i}. [{r.get('category', 'عامة')}] {r.get('q', '')}")
        lines.append(f"   الإجابة الحالية: {r.get('a', '')}")
        lines.append(f"   السبب: {r.get('reason', '')}")
        if r.get("note"):
            lines.append(f"   ملاحظة: {r.get('note')}")
        if r.get("timestamp"):
            lines.append(f"   الوقت: {r.get('timestamp')}")
    return "\n".join(lines)
