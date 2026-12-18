import csv
import io
import json
import os
import random
import subprocess
import threading
import time
import urllib.request
from datetime import datetime

import flet as ft

from game_helpers import (
    DEFAULT_LIVES,
    DEFAULT_PLAYERS,
    DEFAULT_QUESTIONS,
    DEFAULT_TEAMS,
    DEFAULT_TIMER_SECONDS,
    DIFFICULTIES,
    DIFFICULTY_FILTERS,
    GAME_MODE_BET,
    GAME_MODE_CLASSIC,
    GAME_MODE_SUDDEN_DEATH,
    GAME_MODES,
    PLAY_STYLE_INDIVIDUAL,
    PLAY_STYLE_TEAMS,
    POWERUP_KEYS,
    REPORT_REASONS,
    build_masked_hint,
    default_powerups,
    format_reports_for_clipboard,
    get_difficulty_meta,
    load_reports,
    make_report_entry,
    normalize_difficulty,
    normalize_participant,
    normalize_question,
    save_reports,
)
from sound_manager import SoundManager

# =============================================================================
# الإعدادات العامة وثوابت التصميم
# =============================================================================
APP_NAME = "قعدة معاشات"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(APP_DIR, "assets")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "sounds")
LOGO_SRC = "logo.png" if os.path.exists(os.path.join(ASSETS_DIR, "logo.png")) else os.path.join(APP_DIR, "logo.png")
WINDOW_ICON_FILE = (
    os.path.join(ASSETS_DIR, "icon.ico")
    if os.path.exists(os.path.join(ASSETS_DIR, "icon.ico"))
    else os.path.join(APP_DIR, "logo.png")
)

STORAGE_DIR = os.getenv("FLET_APP_STORAGE_DATA", ".")
os.makedirs(STORAGE_DIR, exist_ok=True)
DATA_FILE = os.path.join(STORAGE_DIR, "game_data.json")
REPORTS_FILE = os.path.join(STORAGE_DIR, "reported_questions.json")
INITIAL_BANK_FILE = os.path.join(APP_DIR, "initial_questions.json")

BASE_CATEGORIES = ["الكل", "دين", "تاريخ", "جغرافيا", "علوم", "عامة", "رياضة", "فن وثقافة"]
GOOGLE_SHEET_ID = "1qB1l9FtL8rtzlzXne5sBbFShuAkfSpKgh2jM4W3Yc0o"
CATEGORY_PAGE_SIZE = 20

# لوحة ألوان داكنة متناسقة للواجهة
BG_DARK = "#0B1120"
SURFACE = "#151F32"
SURFACE_ALT = "#1E293B"
BORDER_SUBTLE = "#2A3952"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
ACCENT_PRIMARY = "#6366F1"
ACCENT_CYAN = "#06B6D4"
ACCENT_SUCCESS = "#10B981"
ACCENT_WARNING = "#F59E0B"
ACCENT_DANGER = "#EF4444"

CATEGORY_COLORS = {
    "دين": "#059669",
    "تاريخ": "#D97706",
    "جغرافيا": "#0284C7",
    "علوم": "#7C3AED",
    "رياضة": "#EA580C",
    "فن وثقافة": "#DB2777",
    "عامة": "#4F46E5",
    "معلومات عامة": "#0D9488",
}

MODE_DESCRIPTIONS = {
    GAME_MODE_CLASSIC: "الوضع الكلاسيكي: أجب صح واجمع النقاط حتى الوصول لهدف الجولة.",
    GAME_MODE_BET: "الرهان والدوبل: يظهر القسم والصعوبة أولاً، تراهن بالنقاط ثم تكشف السؤال!",
    GAME_MODE_SUDDEN_DEATH: "البقاء للأصلح: كل لاعب/فريق يبدأ بـ 3 كوبايات شاي، الغلط يخسر كوباية!",
}

POWERUP_LABELS = {
    "hint": "تغشيشة القهوجي",
    "swap": "قلّب الورق",
    "pass": "دبّس صاحبك",
    "tea": "كوباية شاي (+15ث)",
}


def get_category_color(category: str) -> str:
    return CATEGORY_COLORS.get(category.strip(), "#334155")


def main(page: ft.Page):
    # =========================================================================
    # إعدادات الصفحة والسمة البصرية
    # =========================================================================
    page.title = APP_NAME
    page.rtl = True
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = BG_DARK
    page.padding = ft.Padding.symmetric(horizontal=12, vertical=6)
    try:
        page.theme = ft.Theme(color_scheme_seed=ft.Colors.INDIGO)
    except Exception:
        pass
    try:
        page.window.width = 430
        page.window.height = 820
        if os.path.exists(WINDOW_ICON_FILE):
            page.window.icon = WINDOW_ICON_FILE
    except Exception:
        pass

    # خدمة الحافظة (Clipboard) لنسخ البلاغات
    clipboard_service = None
    try:
        if hasattr(ft, "Clipboard"):
            clipboard_service = ft.Clipboard()
            if hasattr(page, "services"):
                page.services.append(clipboard_service)
    except Exception:
        clipboard_service = None

    def copy_to_clipboard(text: str):
        copied = False
        if clipboard_service is not None and hasattr(page, "run_task"):
            try:
                page.run_task(clipboard_service.set, text)
                copied = True
            except Exception:
                copied = False
        if not copied and os.name == "nt":
            try:
                subprocess.run(["clip"], input=text.encode("utf-16le"), check=True)
                copied = True
            except Exception:
                copied = False
        if copied:
            notify("تم نسخ البلاغات للحافظة بنجاح!", bgcolor="#065F46")
        else:
            notify("تعذّر النسخ التلقائي للحافظة.", bgcolor="#78350F")

    # دالة مساعدة لإنشاء الأزرار بتصميم موحّد ومتوافق مع Flet 1.x
    def make_btn(
        label,
        on_click,
        icon=None,
        bgcolor=None,
        color=TEXT_PRIMARY,
        width=None,
        expand=False,
        outlined=False,
        disabled=False,
        compact=False,
    ):
        pad = (
            ft.Padding.symmetric(horizontal=10, vertical=8)
            if compact
            else ft.Padding.symmetric(horizontal=14, vertical=11)
        )
        btn_style = ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=12),
            padding=pad,
        )
        if outlined:
            return ft.OutlinedButton(
                content=label,
                icon=icon,
                on_click=on_click,
                width=width,
                expand=expand,
                disabled=disabled,
                style=btn_style,
            )
        BtnClass = getattr(ft, "FilledButton", getattr(ft, "Button", None))
        try:
            return BtnClass(
                content=label,
                icon=icon,
                on_click=on_click,
                bgcolor=bgcolor,
                color=color,
                width=width,
                expand=expand,
                disabled=disabled,
                style=btn_style,
            )
        except TypeError:
            return BtnClass(
                content=ft.Text(label, color=color),
                icon=icon,
                on_click=on_click,
                width=width,
                expand=expand,
                disabled=disabled,
            )

    input_border = ft.OutlineInputBorder(
        border_radius=ft.BorderRadius.all(12),
        side=ft.BorderSide(color=BORDER_SUBTLE),
    )

    def make_dropdown(label, value, options, on_select=None, width=None, expand=False):
        kwargs = {
            "label": label,
            "value": value,
            "options": options,
            "border": input_border,
            "bgcolor": SURFACE_ALT,
            "dense": True,
            "text_size": 13,
        }
        if width is not None:
            kwargs["width"] = width
        if expand:
            kwargs["expand"] = True
        if on_select is not None:
            try:
                return ft.Dropdown(on_select=on_select, **kwargs)
            except TypeError:
                return ft.Dropdown(on_change=on_select, **kwargs)
        return ft.Dropdown(**kwargs)

    # =========================================================================
    # إدارة البيانات (تحميل + ترحيل سلس للبيانات القديمة + حفظ ذري)
    # =========================================================================
    data_lock = threading.Lock()
    sync_lock = threading.Lock()
    timer_lock = threading.Lock()
    is_syncing = False
    is_closed = False

    def load_data() -> dict:
        initial_questions = [normalize_question(q) for q in DEFAULT_QUESTIONS]
        initial_questions = [q for q in initial_questions if q]
        if os.path.exists(INITIAL_BANK_FILE):
            try:
                with open(INITIAL_BANK_FILE, "r", encoding="utf-8") as f:
                    loaded_q = json.load(f)
                if isinstance(loaded_q, list):
                    cleaned = [q for q in (normalize_question(x) for x in loaded_q) if q]
                    if cleaned:
                        initial_questions = cleaned
            except Exception:
                pass

        default_players_norm = [normalize_participant(p) for p in DEFAULT_PLAYERS]
        default_teams_norm = [normalize_participant(t, include_members=True) for t in DEFAULT_TEAMS]

        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                loaded_players = [p for p in (normalize_participant(x) for x in raw.get("players", [])) if p]
                loaded_teams = [
                    t for t in (normalize_participant(x, include_members=True) for x in raw.get("teams", [])) if t
                ]
                loaded_questions = [q for q in (normalize_question(x) for x in raw.get("questions", [])) if q]
                try:
                    loaded_target = max(1, int(raw.get("target_score", 5)))
                except (TypeError, ValueError):
                    loaded_target = 5
                mode = raw.get("game_mode", raw.get("mode", GAME_MODE_CLASSIC))
                if mode not in GAME_MODES:
                    mode = GAME_MODE_CLASSIC
                play_style = raw.get("play_style", PLAY_STYLE_INDIVIDUAL)
                if play_style not in (PLAY_STYLE_INDIVIDUAL, PLAY_STYLE_TEAMS):
                    play_style = PLAY_STYLE_INDIVIDUAL
                sound_enabled = bool(raw.get("sound_enabled", True))
                timer_enabled = bool(raw.get("timer_enabled", False))
                return {
                    "players": loaded_players or default_players_norm,
                    "teams": loaded_teams or default_teams_norm,
                    "questions": loaded_questions or initial_questions,
                    "target_score": loaded_target,
                    "game_mode": mode,
                    "play_style": play_style,
                    "sound_enabled": sound_enabled,
                    "timer_enabled": timer_enabled,
                }
            except Exception:
                pass

        return {
            "players": default_players_norm,
            "teams": default_teams_norm,
            "questions": initial_questions,
            "target_score": 5,
            "game_mode": GAME_MODE_CLASSIC,
            "play_style": PLAY_STYLE_INDIVIDUAL,
            "sound_enabled": True,
            "timer_enabled": False,
        }

    game_data = load_data()
    players: list[dict] = game_data["players"]
    teams: list[dict] = game_data["teams"]
    questions: list[dict] = game_data["questions"]
    target_score: int = game_data["target_score"]
    game_mode: str = game_data["game_mode"]
    play_style: str = game_data["play_style"]
    sound_enabled: bool = game_data["sound_enabled"]
    timer_enabled: bool = game_data["timer_enabled"]
    reports: list[dict] = load_reports(REPORTS_FILE)

    sfx = SoundManager(SOUNDS_DIR, enabled=sound_enabled, page=page)

    # حالة المؤقت الخفيف (Countdown Timer)
    timer_seconds_left = DEFAULT_TIMER_SECONDS
    timer_total_seconds = DEFAULT_TIMER_SECONDS
    timer_gen = 0
    timer_running = False

    def stop_timer():
        nonlocal timer_gen, timer_running
        with timer_lock:
            timer_gen += 1
            timer_running = False

    def on_page_close(e=None):
        nonlocal is_closed
        is_closed = True
        stop_timer()
        sfx.stop()

    try:
        page.on_close = on_page_close
    except Exception:
        pass

    def get_active_roster() -> list[dict]:
        return teams if play_style == PLAY_STYLE_TEAMS else players

    def save_data():
        with data_lock:
            snapshot = {
                "players": [
                    {
                        "name": p["name"],
                        "score": p["score"],
                        "lives": p["lives"],
                        "powerups": dict(p["powerups"]),
                    }
                    for p in players
                ],
                "teams": [
                    {
                        "name": t["name"],
                        "score": t["score"],
                        "lives": t["lives"],
                        "powerups": dict(t["powerups"]),
                        "members": list(t.get("members", [])),
                    }
                    for t in teams
                ],
                "questions": [dict(q) for q in questions],
                "target_score": target_score,
                "game_mode": game_mode,
                "play_style": play_style,
                "sound_enabled": sound_enabled,
                "timer_enabled": timer_enabled,
            }
            tmp_file = f"{DATA_FILE}.tmp"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, indent=2)
                os.replace(tmp_file, DATA_FILE)
            except Exception as ex:
                print("Error saving data:", ex)

    def safe_update():
        if is_closed:
            return
        try:
            page.update()
        except Exception:
            pass

    def open_dialog(dialog):
        if is_closed:
            return
        try:
            if hasattr(page, "show_dialog"):
                page.show_dialog(dialog)
            elif hasattr(page, "open"):
                page.open(dialog)
            else:
                page.overlay.append(dialog)
                dialog.open = True
                safe_update()
        except Exception:
            pass

    def close_dialog(dialog=None):
        try:
            if hasattr(page, "pop_dialog"):
                page.pop_dialog()
            elif dialog is not None:
                dialog.open = False
        except Exception:
            if dialog is not None:
                dialog.open = False
        safe_update()

    def notify(msg: str, bgcolor: str = SURFACE_ALT):
        if is_closed:
            return
        sb = ft.SnackBar(
            content=ft.Text(msg, color=TEXT_PRIMARY, weight=ft.FontWeight.W_500),
            bgcolor=bgcolor,
            behavior=ft.SnackBarBehavior.FLOATING,
            duration=2600,
        )
        open_dialog(sb)

    # حالة العرض الكسول (Lazy Rendering) لمنع بطء التشغيل
    active_tab = 0
    setup_dirty = True
    bank_dirty = True
    expanded_categories: set[str] = set()
    category_limits: dict[str, int] = {}

    # حالة السؤال النشط والرهان ووسائل المساعدة
    selected_category = "الكل"
    selected_difficulty = "الكل"
    selected_bettor_name = ""
    current_question = {
        "q": "اضغط على «سؤال جديد» لبدء الجولة!",
        "a": "",
        "category": "",
        "difficulty": "متوسط",
    }
    has_active_question = False
    question_revealed = False
    answer_visible = False
    bet_choice = "1"  # "1", "2", "3", "double"
    bet_resolved = False
    passed_to_name = ""

    def get_available_categories() -> list[str]:
        cats = list(BASE_CATEGORIES)
        with data_lock:
            for q in questions:
                c = q.get("category", "عامة").strip()
                if c and c not in cats:
                    cats.append(c)
        return cats

    # =========================================================================
    # الشريط العلوي (AppBar): الشعار + الصوت + مؤشر المزامنة التلقائية
    # =========================================================================
    def toggle_sound(e=None):
        nonlocal sound_enabled
        sound_enabled = not sound_enabled
        sfx.set_enabled(sound_enabled)
        sound_toggle_btn.icon = ft.Icons.VOLUME_UP if sound_enabled else ft.Icons.VOLUME_OFF
        sound_toggle_btn.icon_color = ACCENT_CYAN if sound_enabled else TEXT_MUTED
        sound_toggle_btn.tooltip = "كتم الصوت" if sound_enabled else "تشغيل الصوت"
        save_data()
        if sound_enabled:
            sfx.play("click")
        safe_update()

    sound_toggle_btn = ft.IconButton(
        icon=ft.Icons.VOLUME_UP if sound_enabled else ft.Icons.VOLUME_OFF,
        icon_color=ACCENT_CYAN if sound_enabled else TEXT_MUTED,
        icon_size=21,
        tooltip="كتم الصوت" if sound_enabled else "تشغيل الصوت",
        on_click=toggle_sound,
    )

    sync_ring = ft.ProgressRing(width=15, height=15, stroke_width=2, color=ACCENT_CYAN, visible=False)
    sync_status_icon = ft.Icon(ft.Icons.CLOUD_SYNC, size=17, color=TEXT_MUTED)
    sync_status_short = ft.Text("تحديث...", size=11, color=TEXT_MUTED, weight=ft.FontWeight.W_500)

    def trigger_manual_sync(e=None):
        sfx.play("click")
        start_background_sync(silent=False)

    appbar_sync_chip = ft.Container(
        on_click=trigger_manual_sync,
        ink=True,
        tooltip="تحديث الأسئلة من Google Sheets",
        padding=ft.Padding.symmetric(horizontal=9, vertical=5),
        margin=ft.Margin.only(left=6, right=4) if hasattr(ft, "Margin") else None,
        bgcolor=SURFACE_ALT,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(20),
        content=ft.Row(
            spacing=5,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[sync_ring, sync_status_icon, sync_status_short],
        ),
    )

    page.appbar = ft.AppBar(
        bgcolor=SURFACE,
        elevation=0,
        toolbar_height=52,
        title=ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Image(
                    src=LOGO_SRC,
                    width=36,
                    height=36,
                    fit=ft.BoxFit.CONTAIN,
                ),
                ft.Text(APP_NAME, size=17, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
            ],
        ),
        actions=[sound_toggle_btn, appbar_sync_chip],
    )

    # =========================================================================
    # المؤقت الاختياري المدمج في الشريط العلوي (Countdown Timer +15s)
    # =========================================================================
    timer_chip_icon = ft.Icon(
        ft.Icons.TIMER if timer_enabled else ft.Icons.TIMER_OFF,
        size=15,
        color=ACCENT_CYAN if timer_enabled else TEXT_MUTED,
    )
    timer_chip_text = ft.Text(
        f"{DEFAULT_TIMER_SECONDS} ث" if timer_enabled else "مؤقت",
        size=11,
        weight=ft.FontWeight.BOLD,
        color=ACCENT_CYAN if timer_enabled else TEXT_MUTED,
    )

    def refresh_timer_ui():
        if not timer_enabled:
            timer_chip_icon.icon = ft.Icons.TIMER_OFF
            timer_chip_icon.color = TEXT_MUTED
            timer_chip_text.value = "مؤقت"
            timer_chip_text.color = TEXT_MUTED
            timer_chip.border = ft.Border.all(1, BORDER_SUBTLE)
            timer_chip.bgcolor = SURFACE
            return

        timer_chip_icon.icon = ft.Icons.TIMER
        if timer_seconds_left <= 0:
            timer_chip_text.value = "0 ث!"
            timer_chip_text.color = ACCENT_DANGER
            timer_chip_icon.color = ACCENT_DANGER
            timer_chip.border = ft.Border.all(1.5, ACCENT_DANGER)
            timer_chip.bgcolor = "#3B0D14"
        elif timer_seconds_left <= 5:
            timer_chip_text.value = f"{timer_seconds_left} ث"
            timer_chip_text.color = ACCENT_DANGER
            timer_chip_icon.color = ACCENT_DANGER
            timer_chip.border = ft.Border.all(1.5, ACCENT_DANGER)
            timer_chip.bgcolor = "#3B0D14"
        elif timer_seconds_left <= 10:
            timer_chip_text.value = f"{timer_seconds_left} ث"
            timer_chip_text.color = ACCENT_WARNING
            timer_chip_icon.color = ACCENT_WARNING
            timer_chip.border = ft.Border.all(1.5, ACCENT_WARNING)
            timer_chip.bgcolor = "#3B2506"
        else:
            timer_chip_text.value = f"{timer_seconds_left} ث"
            timer_chip_text.color = ACCENT_CYAN
            timer_chip_icon.color = ACCENT_CYAN
            timer_chip.border = ft.Border.all(1, ACCENT_CYAN)
            timer_chip.bgcolor = SURFACE

    def _timer_loop(my_gen: int):
        nonlocal timer_seconds_left, timer_running
        while not is_closed:
            time.sleep(1.0)
            with timer_lock:
                if my_gen != timer_gen or not timer_running or not timer_enabled:
                    return
                if timer_seconds_left > 0:
                    timer_seconds_left -= 1
                left = timer_seconds_left
                if left <= 0:
                    timer_running = False
            refresh_timer_ui()
            if 1 <= left <= 5:
                sfx.play("tick")
            elif left == 0:
                sfx.play("wrong")
            safe_update()
            if left <= 0:
                return

    def start_round_timer(seconds: int = DEFAULT_TIMER_SECONDS):
        nonlocal timer_seconds_left, timer_total_seconds, timer_gen, timer_running
        if not timer_enabled:
            stop_timer()
            refresh_timer_ui()
            return
        with timer_lock:
            timer_gen += 1
            my_gen = timer_gen
            timer_seconds_left = max(1, seconds)
            timer_total_seconds = max(DEFAULT_TIMER_SECONDS, seconds)
            timer_running = True
        refresh_timer_ui()
        safe_update()
        try:
            if hasattr(page, "run_thread"):
                page.run_thread(_timer_loop, my_gen)
                return
        except Exception:
            pass
        threading.Thread(target=_timer_loop, args=(my_gen,), daemon=True).start()

    def add_timer_seconds(extra: int = 15):
        nonlocal timer_enabled, timer_seconds_left, timer_total_seconds, timer_running, timer_gen
        if not timer_enabled:
            timer_enabled = True
            save_data()
            start_round_timer(DEFAULT_TIMER_SECONDS + extra)
            return

        need_restart = False
        with timer_lock:
            timer_seconds_left += extra
            timer_total_seconds = max(timer_total_seconds, timer_seconds_left)
            if not timer_running:
                timer_gen += 1
                my_gen = timer_gen
                timer_running = True
                need_restart = True
            else:
                my_gen = timer_gen

        refresh_timer_ui()
        safe_update()
        if need_restart:
            try:
                if hasattr(page, "run_thread"):
                    page.run_thread(_timer_loop, my_gen)
                    return
            except Exception:
                pass
            threading.Thread(target=_timer_loop, args=(my_gen,), daemon=True).start()

    def toggle_timer_setting(e=None):
        nonlocal timer_enabled, timer_seconds_left, timer_total_seconds
        sfx.play("click")
        timer_enabled = not timer_enabled
        save_data()
        if timer_enabled:
            if has_active_question and question_revealed:
                start_round_timer(DEFAULT_TIMER_SECONDS)
            else:
                with timer_lock:
                    timer_seconds_left = DEFAULT_TIMER_SECONDS
                    timer_total_seconds = DEFAULT_TIMER_SECONDS
                refresh_timer_ui()
                notify("تم تفعيل مؤقت 30 ثانية للجولة.", bgcolor="#065F46")
        else:
            stop_timer()
            refresh_timer_ui()
            notify("تم إيقاف المؤقت.")
        safe_update()

    timer_chip = ft.Container(
        on_click=toggle_timer_setting,
        ink=True,
        tooltip="تشغيل / إيقاف المؤقت (30 ثانية)",
        padding=ft.Padding.symmetric(horizontal=9, vertical=5),
        bgcolor=SURFACE,
        border=ft.Border.all(1, ACCENT_CYAN if timer_enabled else BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[timer_chip_icon, timer_chip_text],
        ),
    )

    # =========================================================================
    # 1. شاشة اللعب المدمجة (Compact Game Arena)
    # =========================================================================
    def get_filtered_pool_stats(cat_val: str, diff_val: str) -> tuple[int, int, int]:
        cat_clean = (cat_val or "الكل").strip()
        diff_clean = (diff_val or "الكل").strip()
        with data_lock:
            used_all = sum(1 for q in questions if q.get("used", False))
            matching = [
                q
                for q in questions
                if (cat_clean == "الكل" or q.get("category", "عامة").strip() == cat_clean)
                and (diff_clean == "الكل" or normalize_difficulty(q.get("difficulty")) == diff_clean)
            ]
            remaining = sum(1 for q in matching if not q.get("used", False))
            return remaining, len(matching), used_all

    mode_badge_text = ft.Text(GAME_MODES[game_mode], size=11, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    mode_badge_pill = ft.Container(
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        bgcolor=ACCENT_PRIMARY,
        border_radius=ft.BorderRadius.all(8),
        content=mode_badge_text,
    )
    target_badge_text = ft.Text("", size=11, color=ACCENT_WARNING, weight=ft.FontWeight.BOLD)
    remaining_badge_text = ft.Text("", size=11, color=ACCENT_CYAN, weight=ft.FontWeight.BOLD)

    filter_pill_text = ft.Text(
        f"{selected_category} • {selected_difficulty} ▾",
        size=11,
        weight=ft.FontWeight.BOLD,
        color=TEXT_PRIMARY,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    def open_filter_dialog(e=None):
        sfx.play("click")
        cats = get_available_categories()
        cat_dd = make_dropdown(
            label="التصنيف",
            value=selected_category if selected_category in cats else "الكل",
            width=300,
            options=[ft.dropdown.Option(c) for c in cats],
        )
        diff_dd = make_dropdown(
            label="الصعوبة",
            value=selected_difficulty if selected_difficulty in DIFFICULTY_FILTERS else "الكل",
            width=300,
            options=[ft.dropdown.Option(d) for d in DIFFICULTY_FILTERS],
        )

        def apply_filters(ev):
            nonlocal selected_category, selected_difficulty
            selected_category = cat_dd.value or "الكل"
            selected_difficulty = diff_dd.value or "الكل"
            close_dialog(dlg)
            update_play_counters()
            sfx.play("click")
            safe_update()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.FILTER_LIST, color=ACCENT_CYAN),
                    ft.Text("تصفية الأسئلة", size=17, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Container(
                width=310,
                content=ft.Column(tight=True, spacing=12, controls=[cat_dd, diff_dd]),
            ),
            actions=[
                make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
                make_btn("تطبيق", icon=ft.Icons.CHECK, on_click=apply_filters, bgcolor=ACCENT_PRIMARY, compact=True),
            ],
        )
        open_dialog(dlg)

    filter_pill = ft.Container(
        on_click=open_filter_dialog,
        ink=True,
        tooltip="اختيار التصنيف ومستوى الصعوبة",
        padding=ft.Padding.symmetric(horizontal=9, vertical=5),
        bgcolor=SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Row(
            spacing=5,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.FILTER_LIST, size=15, color=ACCENT_CYAN),
                filter_pill_text,
            ],
        ),
    )

    def confirm_reset_scores_dialog(e=None):
        sfx.play("click")

        def do_reset(ev):
            close_dialog(dlg)
            reset_round_state()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.SCOREBOARD_OUTLINED, color=ACCENT_WARNING),
                    ft.Text("تصفير نقاط الجولة", size=16, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Text("هل تريد تصفير نقاط اللاعبين فقط؟\n(سيتم أيضاً إعادة الأرواح ووسائل المساعدة للجولة الجديدة)", size=13, color=TEXT_MUTED),
            actions=[
                make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
                make_btn("تصفير النقاط", icon=ft.Icons.RESTART_ALT, on_click=do_reset, bgcolor=ACCENT_WARNING, color="#0B1120", compact=True),
            ],
        )
        open_dialog(dlg)

    def confirm_reset_questions_dialog(e=None):
        with data_lock:
            used_all = sum(1 for q in questions if q.get("used", False))
        if used_all == 0:
            return
        sfx.play("click")

        def do_reset_q(ev):
            close_dialog(dlg)
            reset_questions_pool()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.QUIZ_OUTLINED, color=ACCENT_CYAN),
                    ft.Text("إعادة تفعيل الأسئلة", size=16, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Text(f"هل تريد إعادة تفعيل كل الأسئلة المستخدمة ({used_all} سؤال)؟", size=13, color=TEXT_MUTED),
            actions=[
                make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
                make_btn("إعادة التفعيل", icon=ft.Icons.RESTORE, on_click=do_reset_q, bgcolor=ACCENT_CYAN, color="#0B1120", compact=True),
            ],
        )
        open_dialog(dlg)

    reset_scores_btn = ft.Container(
        on_click=confirm_reset_scores_dialog,
        ink=True,
        tooltip="تصفير نقاط الجولة",
        padding=ft.Padding.symmetric(horizontal=7, vertical=5),
        bgcolor=SURFACE,
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(10),
        content=ft.Icon(ft.Icons.SCOREBOARD_OUTLINED, size=17, color=ACCENT_WARNING),
    )

    reset_q_badge_text = ft.Text("0", size=10, weight=ft.FontWeight.BOLD, color=ACCENT_CYAN)
    reset_q_icon = ft.Icon(ft.Icons.QUIZ_OUTLINED, size=17, color=ACCENT_CYAN)
    reset_questions_btn = ft.Container(
        on_click=confirm_reset_questions_dialog,
        ink=True,
        tooltip="إعادة تفعيل الأسئلة المستخدمة (0)",
        padding=ft.Padding.symmetric(horizontal=7, vertical=5),
        bgcolor=SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(10),
        opacity=0.4,
        content=ft.Row(
            spacing=3,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[reset_q_icon, reset_q_badge_text],
        ),
    )

    def update_play_counters():
        remaining, pool_total, used_all = get_filtered_pool_stats(selected_category, selected_difficulty)
        filter_pill_text.value = f"{selected_category} • {selected_difficulty} ▾"

        mode_badge_text.value = GAME_MODES.get(game_mode, "الوضع العادي")
        if game_mode == GAME_MODE_BET:
            mode_badge_pill.bgcolor = "#B45309"
        elif game_mode == GAME_MODE_SUDDEN_DEATH:
            mode_badge_pill.bgcolor = "#BE123C"
        else:
            mode_badge_pill.bgcolor = ACCENT_PRIMARY

        if game_mode == GAME_MODE_SUDDEN_DEATH:
            target_badge_text.value = "☕ 3 أرواح"
        else:
            target_badge_text.value = f"الهدف: {target_score}"

        remaining_badge_text.value = f"{remaining}/{pool_total}"
        reset_q_badge_text.value = str(used_all)
        reset_questions_btn.tooltip = f"إعادة تفعيل الأسئلة المستخدمة ({used_all})"
        has_used = used_all > 0
        reset_questions_btn.disabled = not has_used
        reset_questions_btn.opacity = 1.0 if has_used else 0.38
        reset_questions_btn.border = ft.Border.all(1, ACCENT_CYAN if has_used else BORDER_SUBTLE)
        reset_q_icon.color = ACCENT_CYAN if has_used else TEXT_MUTED
        reset_q_badge_text.color = ACCENT_CYAN if has_used else TEXT_MUTED

    category_badge_text = ft.Text("", size=11, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    category_badge = ft.Container(
        padding=ft.Padding.symmetric(horizontal=9, vertical=3),
        bgcolor=ACCENT_PRIMARY,
        border_radius=ft.BorderRadius.all(14),
        content=category_badge_text,
    )

    difficulty_badge_text = ft.Text("", size=11, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    difficulty_badge = ft.Container(
        padding=ft.Padding.symmetric(horizontal=9, vertical=3),
        bgcolor=ACCENT_WARNING,
        border_radius=ft.BorderRadius.all(14),
        content=difficulty_badge_text,
    )

    def open_report_dialog(e=None):
        if not has_active_question or not current_question["a"]:
            notify("اسحب سؤالاً أولاً للتبليغ عنه.", bgcolor="#78350F")
            return
        sfx.play("click")
        reason_group = ft.RadioGroup(
            value=REPORT_REASONS[0],
            content=ft.Column(
                spacing=4,
                controls=[ft.Radio(value=r, label=r) for r in REPORT_REASONS],
            ),
        )
        note_input = ft.TextField(
            label="ملاحظة إضافية (اختياري)",
            hint_text="مثال: الإجابة الصحيحة هي...",
            multiline=True,
            min_lines=1,
            max_lines=3,
            dense=True,
            border=input_border,
            bgcolor=SURFACE_ALT,
        )

        def submit_report(ev):
            entry = make_report_entry(
                current_question["q"],
                current_question["a"],
                current_question["category"],
                reason_group.value or REPORT_REASONS[0],
                note_input.value or "",
            )
            with data_lock:
                reports.insert(0, entry)
                save_reports(REPORTS_FILE, reports)
            update_reports_button_label()
            close_dialog(dlg)
            sfx.play("click")
            notify("تم تسجيل البلاغ بنجاح! شكراً لمساعدتك.", bgcolor="#065F46")

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.FLAG, color=ACCENT_WARNING),
                    ft.Text("بلّغ عن سؤال", size=17, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Container(
                width=340,
                content=ft.Column(
                    tight=True,
                    spacing=10,
                    controls=[
                        ft.Text(
                            current_question["q"],
                            size=13,
                            color=TEXT_MUTED,
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        reason_group,
                        note_input,
                    ],
                ),
            ),
            actions=[
                make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
                make_btn("إرسال البلاغ", icon=ft.Icons.SEND, on_click=submit_report, bgcolor=ACCENT_WARNING, compact=True),
            ],
        )
        open_dialog(dlg)

    report_flag_btn = ft.Container(
        on_click=open_report_dialog,
        ink=True,
        tooltip="بلّغ عن سؤال",
        padding=ft.Padding.all(4),
        border_radius=ft.BorderRadius.all(8),
        content=ft.Icon(ft.Icons.FLAG_OUTLINED, color=TEXT_MUTED, size=19),
    )

    doubt_icon_btn = ft.Container(
        on_click=lambda e: open_doubt_dialog(e),
        ink=True,
        tooltip="أشك في السؤال (رهان بنقطة)",
        width=26,
        height=26,
        border_radius=ft.BorderRadius.all(8),
        alignment=ft.Alignment.CENTER,
        content=ft.Stack(
            width=24,
            height=24,
            alignment=ft.Alignment.CENTER,
            controls=[
                ft.Container(
                    width=5,
                    height=11,
                    bgcolor="#FFFFFF",
                    margin=ft.Margin.only(top=4) if hasattr(ft, "Margin") else None,
                ),
                ft.Icon(ft.Icons.WARNING_ROUNDED, color=ACCENT_DANGER, size=23),
            ],
        ),
    )

    question_meta_row = ft.Row(
        visible=False,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(spacing=5, controls=[category_badge, difficulty_badge]),
            ft.Row(spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[doubt_icon_btn, report_flag_btn]),
        ],
    )

    passed_banner_text = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color="#FDE68A")
    passed_banner = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        bgcolor="#78350F",
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(8),
        alignment=ft.Alignment.CENTER,
        content=passed_banner_text,
    )

    welcome_logo = ft.Container(
        visible=True,
        alignment=ft.Alignment.CENTER,
        content=ft.Image(
            src=LOGO_SRC,
            width=64,
            height=64,
            fit=ft.BoxFit.CONTAIN,
        ),
    )

    question_text = ft.Text(
        current_question["q"],
        size=17,
        weight=ft.FontWeight.BOLD,
        color=TEXT_PRIMARY,
        text_align=ft.TextAlign.CENTER,
    )

    # منطق وحوار وضع الرهان والدوبل (Bet & Double Modal)
    def get_current_bet_points() -> int:
        if bet_choice == "double":
            base_pts = get_difficulty_meta(current_question.get("difficulty", "متوسط"))["points"]
            return base_pts * 2
        try:
            return max(1, int(bet_choice))
        except ValueError:
            return 1

    def ensure_valid_bettor():
        nonlocal selected_bettor_name
        roster = get_active_roster()
        names = [p["name"] for p in roster]
        if selected_bettor_name not in names:
            selected_bettor_name = names[0] if names else ""

    def open_bet_setup_dialog():
        nonlocal bet_choice, selected_bettor_name
        ensure_valid_bettor()
        roster = get_active_roster()
        names = [p["name"] for p in roster]

        diff = normalize_difficulty(current_question.get("difficulty"))
        diff_meta = get_difficulty_meta(diff)
        cat_name = current_question.get("category", "عامة")

        bettor_dd = make_dropdown(
            label="المتراهن",
            value=selected_bettor_name if selected_bettor_name in names else (names[0] if names else ""),
            width=300,
            options=[ft.dropdown.Option(n) for n in names],
        )
        stake_lbl = ft.Text("", size=12, color=ACCENT_WARNING, weight=ft.FontWeight.BOLD)
        choices_row = ft.Row(alignment=ft.MainAxisAlignment.CENTER, spacing=6)

        def rebuild_chips():
            choices_row.controls.clear()
            opts = [("1", "1 نقطة"), ("2", "2 نقطة"), ("3", "3 نقاط"), ("double", "دوبل x2")]
            for key, lbl in opts:
                sel = bet_choice == key
                def pick_k(ev, k=key):
                    nonlocal bet_choice
                    sfx.play("click")
                    bet_choice = k
                    rebuild_chips()
                    safe_update()

                choices_row.controls.append(
                    ft.Container(
                        on_click=pick_k,
                        ink=True,
                        padding=ft.Padding.symmetric(horizontal=9, vertical=7),
                        bgcolor=ACCENT_WARNING if sel else SURFACE_ALT,
                        border=ft.Border.all(1.5 if sel else 1, ACCENT_WARNING if sel else BORDER_SUBTLE),
                        border_radius=ft.BorderRadius.all(10),
                        content=ft.Text(
                            lbl,
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            color="#0B1120" if sel else TEXT_PRIMARY,
                        ),
                    )
                )
            pts = get_current_bet_points()
            stake_lbl.value = f"قيمة الرهان: {pts} {'نقطة' if pts == 1 else 'نقاط'}"

        rebuild_chips()

        def on_reveal_click(ev):
            nonlocal selected_bettor_name, question_revealed, bet_resolved
            selected_bettor_name = bettor_dd.value or (names[0] if names else "")
            close_dialog(dlg)
            if not has_active_question:
                return
            question_revealed = True
            bet_resolved = False
            question_text.value = current_question["q"]
            pts = get_current_bet_points()
            bet_active_info.value = f"«{selected_bettor_name}» • {pts} {'نقطة' if pts == 1 else 'نقاط'}"
            bet_win_btn.content = f"+كسب الرهان (+{pts})"
            bet_lose_btn.content = f"-خسر الرهان (-{pts})"
            bet_win_btn.disabled = False
            bet_lose_btn.disabled = False
            bet_actions_row.visible = True
            new_bet_btn.visible = False
            bet_resolve_panel.visible = True
            sync_card_controls_state()
            sfx.play("reveal")
            if timer_enabled:
                start_round_timer(DEFAULT_TIMER_SECONDS)
            safe_update()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.CASINO, color=ACCENT_WARNING),
                    ft.Text("الرهان والدوبل", size=17, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Container(
                width=330,
                content=ft.Column(
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=10,
                    controls=[
                        ft.Row(
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=6,
                            controls=[
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                                    bgcolor=get_category_color(cat_name),
                                    border_radius=ft.BorderRadius.all(14),
                                    content=ft.Text(cat_name, size=12, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                                ),
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                                    bgcolor=diff_meta["color"],
                                    border_radius=ft.BorderRadius.all(14),
                                    content=ft.Text(diff_meta["label"], size=12, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                                ),
                            ],
                        ),
                        bettor_dd,
                        choices_row,
                        stake_lbl,
                    ],
                ),
            ),
            actions=[
                make_btn(
                    "اكشف السؤال",
                    icon=ft.Icons.VISIBILITY,
                    on_click=on_reveal_click,
                    bgcolor=ACCENT_WARNING,
                    color="#0B1120",
                    width=float("inf"),
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.CENTER,
        )
        open_dialog(dlg)

    def resolve_bet(won: bool):
        nonlocal bet_resolved
        if bet_resolved:
            return
        ensure_valid_bettor()
        bettor_name = selected_bettor_name
        pts = get_current_bet_points()
        roster = get_active_roster()
        idx = next((i for i, p in enumerate(roster) if p["name"] == bettor_name), None)
        if idx is None:
            notify("اختر اللاعب/الفريق المتراهن أولاً.", bgcolor="#78350F")
            return
        bet_resolved = True
        bet_win_btn.disabled = True
        bet_lose_btn.disabled = True
        bet_actions_row.visible = False
        new_bet_btn.visible = True
        stop_timer()
        if won:
            bet_active_info.value = f"✅ «{bettor_name}» كسب الرهان (+{pts})"
            change_score(idx, pts, play_sfx=True)
            notify(f"برافو! «{bettor_name}» كسب الرهان (+{pts})!", bgcolor="#065F46")
        else:
            bet_active_info.value = f"❌ «{bettor_name}» خسر الرهان (-{pts})"
            change_score(idx, -pts, play_sfx=True)
            notify(f"للأسف! «{bettor_name}» خسر الرهان (-{pts}).", bgcolor="#7F1D1D")
        safe_update()

    bet_active_info = ft.Text("", size=11, color="#FDE68A", weight=ft.FontWeight.BOLD)
    bet_win_btn = make_btn(
        "+كسب الرهان",
        on_click=lambda e: resolve_bet(True),
        bgcolor=ACCENT_SUCCESS,
        expand=True,
        compact=True,
    )
    bet_lose_btn = make_btn(
        "-خسر الرهان",
        on_click=lambda e: resolve_bet(False),
        bgcolor=ACCENT_DANGER,
        expand=True,
        compact=True,
    )
    bet_actions_row = ft.Row(spacing=6, controls=[bet_win_btn, bet_lose_btn])
    new_bet_btn = make_btn(
        "رهان جديد",
        icon=ft.Icons.CASINO,
        on_click=lambda e: pick_random_question(),
        bgcolor=ACCENT_WARNING,
        color="#0B1120",
        width=float("inf"),
        compact=True,
    )
    new_bet_btn.visible = False
    bet_resolve_panel = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=8, vertical=6),
        bgcolor=SURFACE_ALT,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(10),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=5,
            controls=[
                bet_active_info,
                bet_actions_row,
                new_bet_btn,
            ],
        ),
    )

    # صندوق التغشيشة (Hint) وصندوق الإجابة
    hint_value_text = ft.Text("", size=13, color="#FDE68A", weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
    hint_box = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        bgcolor="#451A03",
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(10),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
            controls=[
                ft.Icon(ft.Icons.LIGHTBULB, color=ACCENT_WARNING, size=16),
                ft.Container(content=hint_value_text, expand=True),
            ],
        ),
    )

    answer_value_text = ft.Text(
        "",
        size=15,
        color="#6EE7B7",
        weight=ft.FontWeight.BOLD,
        text_align=ft.TextAlign.CENTER,
    )
    answer_box = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=12, vertical=7),
        bgcolor="#064E3B",
        border=ft.Border.all(1, ACCENT_SUCCESS),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
            controls=[
                ft.Icon(ft.Icons.CHECK_CIRCLE, color=ACCENT_SUCCESS, size=18),
                ft.Container(content=answer_value_text, expand=True),
            ],
        ),
    )

    # =========================================================================
    # وسائل المساعدة (Café Power-Ups)
    # =========================================================================
    def open_powerup_user_picker(powerup_key: str, on_picked):
        roster = get_active_roster()
        if not roster:
            notify("أضف لاعبين أو فرقاً أولاً!", bgcolor="#78350F")
            return
        sfx.play("click")
        title_label = POWERUP_LABELS[powerup_key]

        rows = []
        any_available = False
        for idx, p in enumerate(roster):
            left = int(p.get("powerups", {}).get(powerup_key, 0))
            is_dead = game_mode == GAME_MODE_SUDDEN_DEATH and int(p.get("lives", DEFAULT_LIVES)) <= 0
            can_use = left > 0 and not is_dead
            if can_use:
                any_available = True

            def choose(ev, i=idx):
                close_dialog(dlg)
                on_picked(i)

            rows.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                    bgcolor=SURFACE_ALT,
                    border=ft.Border.all(1, ACCENT_PRIMARY if can_use else BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(12),
                    opacity=1.0 if can_use else 0.45,
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text(p["name"], size=14, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                            make_btn(
                                f"استخدام ({left})" if can_use else ("خرج" if is_dead else "مستخدمة"),
                                on_click=choose,
                                bgcolor=ACCENT_PRIMARY,
                                disabled=not can_use,
                                compact=True,
                            ),
                        ],
                    ),
                )
            )

        if not any_available:
            notify(f"انتهت وسيلة «{title_label}» لدى جميع اللاعبين في هذه الجولة!", bgcolor="#78350F")
            return

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Text(f"من سيستخدم «{title_label}»؟", size=16, weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=320,
                content=ft.Column(tight=True, spacing=8, scroll=ft.ScrollMode.AUTO, controls=rows),
            ),
            actions=[make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True)],
        )
        open_dialog(dlg)

    def consume_powerup(user_idx: int, powerup_key: str) -> str | None:
        with data_lock:
            roster = get_active_roster()
            if not (0 <= user_idx < len(roster)):
                return None
            if int(roster[user_idx]["powerups"].get(powerup_key, 0)) <= 0:
                return None
            roster[user_idx]["powerups"][powerup_key] -= 1
            user_name = roster[user_idx]["name"]
        save_data()
        render_play_players()
        return user_name

    def use_hint_powerup(e=None):
        if not (has_active_question and question_revealed and current_question["a"]):
            return
        if hint_box.visible:
            notify("التغشيشة ظاهرة بالفعل لهذا السؤال!", bgcolor="#78350F")
            return

        def apply_hint(user_idx: int):
            uname = consume_powerup(user_idx, "hint")
            if not uname:
                return
            hint_value_text.value = f"تغشيشة القهوجي: {build_masked_hint(current_question['a'])}"
            hint_box.visible = True
            sfx.play("reveal")
            notify(f"«{uname}» استخدم تغشيشة القهوجي! 💡", bgcolor="#78350F")
            safe_update()

        open_powerup_user_picker("hint", apply_hint)

    def use_swap_powerup(e=None):
        if not (has_active_question and question_revealed):
            return
        cur_cat = current_question.get("category", "عامة").strip()

        def apply_swap(user_idx: int):
            with data_lock:
                candidates = [
                    i
                    for i, q in enumerate(questions)
                    if not q.get("used", False) and q.get("category", "عامة").strip() == cur_cat
                ]
            if not candidates:
                notify(f"لا توجد أسئلة أخرى متاحة في قسم ({cur_cat}) للتبديل!", bgcolor="#78350F")
                return
            uname = consume_powerup(user_idx, "swap")
            if not uname:
                return
            pick_random_question(force_category=cur_cat, auto_reveal=True)
            notify(f"«{uname}» قلّب الورق وبدّل السؤال في قسم ({cur_cat})! 🔀", bgcolor="#065F46")

        open_powerup_user_picker("swap", apply_swap)

    def use_pass_powerup(e=None):
        if not (has_active_question and question_revealed):
            return
        roster = get_active_roster()
        if len(roster) < 2:
            notify("تحتاج لاعبين أو فريقين على الأقل لاستخدام «دبّس صاحبك»!", bgcolor="#78350F")
            return

        def pick_target(user_idx: int):
            user_name = roster[user_idx]["name"]
            target_rows = []
            for idx, p in enumerate(roster):
                if idx == user_idx:
                    continue
                is_dead = game_mode == GAME_MODE_SUDDEN_DEATH and int(p.get("lives", DEFAULT_LIVES)) <= 0
                if is_dead:
                    continue

                def do_pass(ev, target_name=p["name"]):
                    nonlocal passed_to_name
                    uname = consume_powerup(user_idx, "pass")
                    if not uname:
                        close_dialog(dlg2)
                        return
                    passed_to_name = target_name
                    passed_banner_text.value = f"👉 السؤال اتدبّس لـ {target_name}!"
                    passed_banner.visible = True
                    close_dialog(dlg2)
                    sfx.play("reveal")
                    notify(f"«{uname}» دبّس السؤال لـ «{target_name}»!", bgcolor="#78350F")
                    safe_update()

                target_rows.append(
                    make_btn(
                        p["name"],
                        icon=ft.Icons.FORWARD,
                        on_click=do_pass,
                        bgcolor=ACCENT_WARNING,
                        color="#0B1120",
                        width=float("inf"),
                        compact=True,
                    )
                )

            if not target_rows:
                notify("لا يوجد لاعب/فريق آخر متاح لتدبيسه!", bgcolor="#78350F")
                return

            dlg2 = ft.AlertDialog(
                modal=True,
                bgcolor=SURFACE,
                shape=ft.RoundedRectangleBorder(radius=18),
                title=ft.Text(f"«{user_name}» هيدبّس مين؟", size=16, weight=ft.FontWeight.BOLD),
                content=ft.Container(
                    width=300,
                    content=ft.Column(tight=True, spacing=8, controls=target_rows),
                ),
                actions=[make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg2), outlined=True, compact=True)],
            )
            open_dialog(dlg2)

        open_powerup_user_picker("pass", pick_target)

    def use_tea_powerup(e=None):
        if not (has_active_question and question_revealed):
            return

        def apply_tea(user_idx: int):
            uname = consume_powerup(user_idx, "tea")
            if not uname:
                return
            add_timer_seconds(15)
            sfx.play("reveal")
            notify(f"«{uname}» طلب كوباية شاي في الخمسينة (+15 ثانية)! ☕", bgcolor="#065F46")
            safe_update()

        open_powerup_user_picker("tea", apply_tea)

    def make_powerup_btn(label: str, icon, tooltip: str, on_click, color: str):
        return ft.Container(
            on_click=on_click,
            ink=True,
            tooltip=tooltip,
            expand=True,
            padding=ft.Padding.symmetric(horizontal=4, vertical=5),
            bgcolor=SURFACE_ALT,
            border=ft.Border.all(1, BORDER_SUBTLE),
            border_radius=ft.BorderRadius.all(9),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=3,
                controls=[
                    ft.Icon(icon, size=14, color=color),
                    ft.Text(label, size=10, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY, max_lines=1),
                ],
            ),
        )

    pu_hint_btn = make_powerup_btn("تغشيشة", ft.Icons.LIGHTBULB, "تغشيشة القهوجي (تلميح الإجابة)", use_hint_powerup, ACCENT_WARNING)
    pu_swap_btn = make_powerup_btn("قلّب", ft.Icons.SHUFFLE, "قلّب الورق (تبديل السؤال من نفس القسم)", use_swap_powerup, ACCENT_CYAN)
    pu_pass_btn = make_powerup_btn("دبّس", ft.Icons.FORWARD, "دبّس صاحبك في السؤال", use_pass_powerup, "#F472B6")
    pu_tea_btn = make_powerup_btn("+15ث", ft.Icons.LOCAL_CAFE, "كوباية شاي في الخمسينة (+15 ثانية للمؤقت)", use_tea_powerup, ACCENT_SUCCESS)

    powerups_bar = ft.Row(
        visible=False,
        spacing=6,
        controls=[pu_hint_btn, pu_swap_btn, pu_pass_btn, pu_tea_btn],
    )

    # =========================================================================
    # الشك في سؤال (رهان بنقطة)
    # =========================================================================
    def open_doubt_dialog(e=None):
        if not (has_active_question and question_revealed):
            notify("اكشف السؤال أولاً للشك فيه.", bgcolor="#78350F")
            return
        roster = get_active_roster()
        if not roster:
            notify("لا يوجد لاعبون/فرق لتسجيل الرهان.", bgcolor="#78350F")
            return
        sfx.play("click")

        challenger_dd = make_dropdown(
            label="من يشك في السؤال؟",
            value=roster[0]["name"],
            width=300,
            options=[ft.dropdown.Option(p["name"]) for p in roster],
        )

        def resolve_doubt(doubt_correct: bool):
            name = challenger_dd.value
            idx = next((i for i, p in enumerate(roster) if p["name"] == name), None)
            if idx is None:
                return
            close_dialog(dlg)
            if doubt_correct:
                entry = make_report_entry(
                    current_question["q"],
                    current_question["a"],
                    current_question["category"],
                    "معلومة خاطئة (تم الشك بها)",
                    f"تم التحقق بواسطة: {name}",
                )
                with data_lock:
                    reports.insert(0, entry)
                    save_reports(REPORTS_FILE, reports)
                update_reports_button_label()
                change_score(idx, 1, play_sfx=True)
                notify(f"الشك صحيح! +1 نقطة لـ «{name}» وتم تسجيل البلاغ تلقائياً.", bgcolor="#065F46")
            else:
                change_score(idx, -1, play_sfx=True)
                notify(f"الشك غلط (السؤال صح)! -1 نقطة من «{name}».", bgcolor="#7F1D1D")

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.GAVEL, color=ACCENT_WARNING),
                    ft.Text("أشك في السؤال (رهان بنقطة)", size=16, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Container(
                width=330,
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    controls=[
                        challenger_dd,
                        ft.Container(
                            padding=ft.Padding.all(10),
                            bgcolor=SURFACE_ALT,
                            border_radius=ft.BorderRadius.all(10),
                            content=ft.Text(
                                "تأكدوا من المعلومة (مثلاً على جوجل)، ثم اختر النتيجة:",
                                size=13,
                                color=TEXT_MUTED,
                            ),
                        ),
                        make_btn(
                            "الشك صحيح (السؤال غلط)  +1",
                            icon=ft.Icons.CHECK,
                            on_click=lambda ev: resolve_doubt(True),
                            bgcolor=ACCENT_SUCCESS,
                            width=float("inf"),
                            compact=True,
                        ),
                        make_btn(
                            "الشك غلط (السؤال صح)  -1",
                            icon=ft.Icons.CLOSE,
                            on_click=lambda ev: resolve_doubt(False),
                            bgcolor=ACCENT_DANGER,
                            width=float("inf"),
                            compact=True,
                        ),
                    ],
                ),
            ),
            actions=[make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True)],
        )
        open_dialog(dlg)

    # =========================================================================
    # منطق سحب الأسئلة وإظهار الإجابة والنقاط والأرواح
    # =========================================================================
    def sync_card_controls_state():
        can_interact = has_active_question and question_revealed and bool(current_question["a"])
        toggle_answer_btn.disabled = not can_interact
        doubt_icon_btn.disabled = not can_interact
        doubt_icon_btn.opacity = 1.0 if can_interact else 0.35
        powerups_bar.visible = can_interact
        if answer_visible and can_interact:
            toggle_answer_btn.content = "إخفاء الإجابة"
            toggle_answer_btn.icon = ft.Icons.VISIBILITY_OFF
        else:
            toggle_answer_btn.content = "إظهار الإجابة"
            toggle_answer_btn.icon = ft.Icons.VISIBILITY

    def pick_random_question(e=None, force_category: str | None = None, auto_reveal: bool = False):
        nonlocal has_active_question, question_revealed, answer_visible, bank_dirty, bet_resolved, passed_to_name
        stop_timer()
        cat_filter = (force_category or selected_category or "الكل").strip()
        diff_filter = "الكل" if force_category else (selected_difficulty or "الكل").strip()

        with data_lock:
            available = [
                i
                for i, q in enumerate(questions)
                if not q.get("used", False)
                and (cat_filter == "الكل" or q.get("category", "عامة").strip() == cat_filter)
                and (diff_filter == "الكل" or normalize_difficulty(q.get("difficulty")) == diff_filter)
            ]
            if not available:
                chosen = None
            else:
                chosen_idx = random.choice(available)
                questions[chosen_idx]["used"] = True
                chosen = dict(questions[chosen_idx])

        answer_visible = False
        answer_box.visible = False
        hint_box.visible = False
        passed_banner.visible = False
        passed_to_name = ""
        bet_resolved = False
        welcome_logo.visible = False
        bet_resolve_panel.visible = False

        if chosen is None:
            has_active_question = False
            question_revealed = False
            current_question["q"] = (
                f"انتهت الأسئلة المتاحة ({cat_filter} / {diff_filter})!\n"
                "غيّر التصفية أو اضغط أيقونة إعادة تفعيل الأسئلة بالأعلى."
            )
            current_question["a"] = ""
            current_question["category"] = ""
            current_question["difficulty"] = "متوسط"
            question_text.value = current_question["q"]
            question_meta_row.visible = False
            sfx.play("wrong")
        else:
            has_active_question = True
            diff = normalize_difficulty(chosen.get("difficulty"))
            diff_meta = get_difficulty_meta(diff)
            current_question["q"] = chosen["q"]
            current_question["a"] = chosen["a"]
            current_question["category"] = chosen["category"]
            current_question["difficulty"] = diff

            category_badge_text.value = chosen["category"]
            category_badge.bgcolor = get_category_color(chosen["category"])
            difficulty_badge_text.value = diff_meta["label"]
            difficulty_badge.bgcolor = diff_meta["color"]
            question_meta_row.visible = True
            answer_value_text.value = chosen["a"]
            bank_dirty = True
            save_data()

            if game_mode == GAME_MODE_BET and not auto_reveal:
                question_revealed = False
                question_text.value = "🎰 حدد الرهان من النافذة المنبثقة ثم اكشف السؤال..."
                sfx.play("click")
                sync_card_controls_state()
                update_play_counters()
                safe_update()
                open_bet_setup_dialog()
                return
            else:
                question_revealed = True
                question_text.value = chosen["q"]
                if game_mode == GAME_MODE_BET:
                    ensure_valid_bettor()
                    bet_resolved = False
                    pts = get_current_bet_points()
                    bet_active_info.value = f"«{selected_bettor_name}» • {pts} {'نقطة' if pts == 1 else 'نقاط'}"
                    bet_actions_row.visible = True
                    new_bet_btn.visible = False
                    bet_resolve_panel.visible = True
                    bet_win_btn.disabled = False
                    bet_lose_btn.disabled = False
                    bet_win_btn.content = f"+كسب الرهان (+{pts})"
                    bet_lose_btn.content = f"-خسر الرهان (-{pts})"
                sfx.play("reveal")
                if timer_enabled:
                    start_round_timer(DEFAULT_TIMER_SECONDS)

        sync_card_controls_state()
        update_play_counters()
        safe_update()

    def toggle_answer(e=None):
        nonlocal answer_visible
        if not (has_active_question and question_revealed and current_question["a"]):
            return
        answer_visible = not answer_visible
        answer_box.visible = answer_visible
        if answer_visible:
            stop_timer()
            sfx.play("reveal")
        else:
            sfx.play("click")
        sync_card_controls_state()
        safe_update()

    def reset_questions_pool(e=None):
        nonlocal bank_dirty
        with data_lock:
            for q in questions:
                q["used"] = False
        bank_dirty = True
        save_data()
        pick_random_question()
        notify("تم إعادة تفعيل جميع الأسئلة!", bgcolor="#065F46")

    def reset_round_state(e=None):
        nonlocal setup_dirty
        stop_timer()
        sfx.play("click")
        with data_lock:
            for group in (players, teams):
                for p in group:
                    p["score"] = 0
                    p["lives"] = DEFAULT_LIVES
                    p["powerups"] = default_powerups()
        setup_dirty = True
        save_data()
        render_play_players()
        if active_tab == 1:
            render_setup_roster()
            setup_dirty = False
        notify("تم تصفير النقاط والأرواح ووسائل المساعدة للجولة الجديدة!", bgcolor="#065F46")
        safe_update()

    def show_winner_dialog(winner_name: str, reason_text: str | None = None):
        stop_timer()
        sfx.play("bravo")

        def start_new_round(ev):
            close_dialog(dialog)
            reset_round_state()
            pick_random_question()

        def keep_playing(ev):
            close_dialog(dialog)

        msg = reason_text or f"«{winner_name}» وصل إلى {target_score} نقاط وفاز بالقعدة!"
        dialog = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=20),
            title=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
                controls=[
                    ft.Icon(ft.Icons.EMOJI_EVENTS, size=48, color=ACCENT_WARNING),
                    ft.Text("مبروك الفوز بالقعدة!", size=20, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                ],
            ),
            content=ft.Text(msg, size=16, color=TEXT_MUTED, text_align=ft.TextAlign.CENTER),
            actions=[
                make_btn("إغلاق", on_click=keep_playing, outlined=True, compact=True),
                make_btn(
                    "جولة جديدة",
                    icon=ft.Icons.PLAY_ARROW,
                    on_click=start_new_round,
                    bgcolor=ACCENT_SUCCESS,
                    color=TEXT_PRIMARY,
                    compact=True,
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.CENTER,
        )
        open_dialog(dialog)

    def change_score(index: int, delta: int, play_sfx: bool = True):
        nonlocal setup_dirty
        winner_name = None
        with data_lock:
            roster = get_active_roster()
            if not (0 <= index < len(roster)):
                return
            old_score = int(roster[index]["score"])
            new_score = old_score + int(delta)
            roster[index]["score"] = new_score
            if game_mode != GAME_MODE_SUDDEN_DEATH and delta > 0 and new_score >= int(target_score):
                winner_name = roster[index]["name"]

        setup_dirty = True
        save_data()
        render_play_players()
        if winner_name:
            show_winner_dialog(winner_name)
        else:
            if play_sfx:
                sfx.play("bravo" if delta > 0 else "wrong")
            safe_update()

    def lose_life(index: int):
        nonlocal setup_dirty
        winner_name = None
        eliminated_name = None
        with data_lock:
            roster = get_active_roster()
            if not (0 <= index < len(roster)):
                return
            cur_lives = int(roster[index].get("lives", DEFAULT_LIVES))
            if cur_lives <= 0:
                return
            roster[index]["lives"] = cur_lives - 1
            if roster[index]["lives"] == 0:
                eliminated_name = roster[index]["name"]
            alive = [p for p in roster if int(p.get("lives", DEFAULT_LIVES)) > 0]
            if len(roster) >= 2 and len(alive) == 1:
                winner_name = alive[0]["name"]

        setup_dirty = True
        save_data()
        render_play_players()
        if winner_name:
            show_winner_dialog(winner_name, f"«{winner_name}» هو آخر من تبقى في القعدة وفاز بالبقاء للأصلح! ☕🏆")
        else:
            sfx.play("wrong")
            if eliminated_name:
                notify(f"☕ «{eliminated_name}» خلّصت كوباياته وخرج من القعدة!", bgcolor="#7F1D1D")
            safe_update()

    players_play_column = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)

    def render_play_players():
        players_play_column.controls.clear()
        update_play_counters()
        ensure_valid_bettor()

        with data_lock:
            roster_snapshot = [
                {
                    "name": p["name"],
                    "score": int(p["score"]),
                    "lives": int(p.get("lives", DEFAULT_LIVES)),
                    "powerups": dict(p.get("powerups", default_powerups())),
                    "members": list(p.get("members", [])),
                }
                for p in get_active_roster()
            ]

        if not roster_snapshot:
            empty_label = "الفرق" if play_style == PLAY_STYLE_TEAMS else "اللاعبين"
            players_play_column.controls.append(
                ft.Container(
                    padding=ft.Padding.all(14),
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(12),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(
                        f"لا يوجد {empty_label} بعد. أضف من تبويب «اللاعبين والجولة».",
                        color=TEXT_MUTED,
                        size=13,
                        text_align=ft.TextAlign.CENTER,
                    ),
                )
            )
            return

        dense_mode = len(roster_snapshot) >= 5
        max_score = max(p["score"] for p in roster_snapshot)
        grid_row = ft.ResponsiveRow(spacing=6, run_spacing=6)

        for i, p in enumerate(roster_snapshot):
            score = p["score"]
            lives = p["lives"]
            pu_left = sum(1 for k in POWERUP_KEYS if p["powerups"].get(k, 0) > 0)
            members = p["members"]
            is_sudden = game_mode == GAME_MODE_SUDDEN_DEATH
            is_eliminated = is_sudden and lives <= 0
            is_leader = (not is_sudden) and max_score > 0 and score == max_score

            card_border = ACCENT_DANGER if is_eliminated else (ACCENT_WARNING if is_leader else BORDER_SUBTLE)

            name_items = []
            if is_leader:
                name_items.append(ft.Icon(ft.Icons.WORKSPACE_PREMIUM, size=14, color=ACCENT_WARNING))
            elif play_style == PLAY_STYLE_TEAMS:
                name_items.append(ft.Icon(ft.Icons.GROUPS, size=14, color=ACCENT_CYAN))
            name_items.append(
                ft.Text(
                    p["name"],
                    size=13,
                    weight=ft.FontWeight.BOLD,
                    color=TEXT_PRIMARY,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    expand=True,
                )
            )

            row1 = ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4,
                controls=[
                    ft.Row(expand=True, spacing=3, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=name_items),
                    ft.Text(f"⚡{pu_left}/4", size=10, color=TEXT_MUTED, weight=ft.FontWeight.W_600),
                ],
            )

            card_body: list[ft.Control] = [row1]

            if play_style == PLAY_STYLE_TEAMS and members:
                card_body.append(
                    ft.Text(
                        " • ".join(members),
                        size=9,
                        color=TEXT_MUTED,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    )
                )

            if is_sudden:
                cups_row = ft.Row(
                    spacing=2,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(
                            ft.Icons.LOCAL_CAFE,
                            size=16,
                            color=ACCENT_WARNING if cup_i < lives else "#334155",
                        )
                        for cup_i in range(DEFAULT_LIVES)
                    ],
                )
                if is_eliminated:
                    action_ctrl = ft.Container(
                        padding=ft.Padding.symmetric(horizontal=6, vertical=3),
                        bgcolor="#7F1D1D",
                        border_radius=ft.BorderRadius.all(6),
                        content=ft.Text("خرج من القعدة", size=10, weight=ft.FontWeight.BOLD, color="#FCA5A5"),
                    )
                else:
                    action_ctrl = ft.Container(
                        on_click=lambda e, idx=i: lose_life(idx),
                        ink=True,
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                        bgcolor="#991B1B",
                        border_radius=ft.BorderRadius.all(8),
                        content=ft.Text("-كوباية", size=11, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                    )
                card_body.append(
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[cups_row, action_ctrl],
                    )
                )
            else:
                progress = max(0.0, min(1.0, score / max(1, int(target_score))))
                card_body.append(
                    ft.ProgressBar(
                        value=progress,
                        bar_height=3,
                        color=ACCENT_WARNING if is_leader else ACCENT_PRIMARY,
                        bgcolor=SURFACE_ALT,
                        border_radius=ft.BorderRadius.all(3),
                    )
                )
                minus_btn = ft.Container(
                    on_click=lambda e, idx=i: change_score(idx, -1),
                    ink=True,
                    padding=ft.Padding.all(2),
                    border_radius=ft.BorderRadius.all(14),
                    content=ft.Icon(
                        ft.Icons.REMOVE_CIRCLE,
                        color=ACCENT_DANGER,
                        size=22,
                    ),
                )
                plus_btn = ft.Container(
                    on_click=lambda e, idx=i: change_score(idx, 1),
                    ink=True,
                    padding=ft.Padding.all(2),
                    border_radius=ft.BorderRadius.all(14),
                    content=ft.Icon(
                        ft.Icons.ADD_CIRCLE,
                        color=ACCENT_SUCCESS,
                        size=22,
                    ),
                )
                card_body.append(
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            minus_btn,
                            ft.Container(
                                width=40,
                                padding=ft.Padding.symmetric(vertical=2),
                                bgcolor=SURFACE_ALT,
                                border=ft.Border.all(1, ACCENT_DANGER if score < 0 else BORDER_SUBTLE),
                                border_radius=ft.BorderRadius.all(8),
                                alignment=ft.Alignment.CENTER,
                                content=ft.Text(
                                    str(score),
                                    size=15,
                                    weight=ft.FontWeight.BOLD,
                                    color=ACCENT_DANGER if score < 0 else TEXT_PRIMARY,
                                ),
                            ),
                            plus_btn,
                        ],
                    )
                )

            card = ft.Container(
                col=6,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4 if dense_mode else 6),
                bgcolor=SURFACE,
                opacity=0.45 if is_eliminated else 1.0,
                border=ft.Border.all(1.5 if (is_leader or is_eliminated) else 1, card_border),
                border_radius=ft.BorderRadius.all(12),
                content=ft.Column(
                    spacing=3 if dense_mode else 4,
                    controls=card_body,
                ),
            )
            grid_row.controls.append(card)

        players_play_column.controls.append(grid_row)

    new_question_btn = make_btn(
        "سؤال جديد",
        icon=ft.Icons.AUTO_AWESOME,
        on_click=pick_random_question,
        bgcolor=ACCENT_PRIMARY,
        color=TEXT_PRIMARY,
        expand=True,
        compact=True,
    )
    toggle_answer_btn = make_btn(
        "إظهار الإجابة",
        icon=ft.Icons.VISIBILITY,
        on_click=toggle_answer,
        outlined=True,
        expand=True,
        disabled=True,
        compact=True,
    )

    question_hero_card = ft.Container(
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
        border_radius=ft.BorderRadius.all(16),
        border=ft.Border.all(1, BORDER_SUBTLE),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT,
            end=ft.Alignment.BOTTOM_RIGHT,
            colors=["#1B2742", "#111827"],
        ),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=7,
            controls=[
                question_meta_row,
                passed_banner,
                welcome_logo,
                ft.Container(
                    width=float("inf"),
                    padding=ft.Padding.symmetric(horizontal=2, vertical=2),
                    alignment=ft.Alignment.CENTER,
                    content=question_text,
                ),
                hint_box,
                answer_box,
                powerups_bar,
                ft.Row(spacing=8, controls=[new_question_btn, toggle_answer_btn]),
                bet_resolve_panel,
            ],
        ),
    )

    play_status_bar = ft.Row(
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[filter_pill, timer_chip],
            ),
            ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[reset_scores_btn, reset_questions_btn],
            ),
        ],
    )

    play_roster_title = ft.Text("لوحة اللاعبين", size=13, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY)

    play_view = ft.Column(
        expand=True,
        spacing=6,
        controls=[
            play_status_bar,
            question_hero_card,
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[play_roster_title, mode_badge_pill]),
                    ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[target_badge_text, remaining_badge_text],
                    ),
                ],
            ),
            players_play_column,
        ],
    )

    # =========================================================================
    # 2. شاشة إعداد اللاعبين والفرق وأوضاع اللعب (Setup Screen)
    # =========================================================================
    mode_desc_text = ft.Text(MODE_DESCRIPTIONS[game_mode], size=12, color=TEXT_MUTED)
    mode_selector_row = ft.Row(spacing=6)

    def select_game_mode(new_mode: str):
        nonlocal game_mode
        if new_mode not in GAME_MODES:
            return
        sfx.play("click")
        game_mode = new_mode
        mode_desc_text.value = MODE_DESCRIPTIONS[game_mode]
        save_data()
        render_mode_selector()
        render_play_players()
        if game_mode != GAME_MODE_BET:
            bet_resolve_panel.visible = False
            if has_active_question and not question_revealed:
                question_text.value = current_question["q"]
        safe_update()

    def render_mode_selector():
        mode_selector_row.controls.clear()
        for key, label in GAME_MODES.items():
            selected = game_mode == key
            mode_selector_row.controls.append(
                ft.Container(
                    expand=True,
                    on_click=lambda e, m=key: select_game_mode(m),
                    ink=True,
                    padding=ft.Padding.symmetric(horizontal=6, vertical=9),
                    bgcolor=ACCENT_PRIMARY if selected else SURFACE_ALT,
                    border=ft.Border.all(1.5 if selected else 1, ACCENT_PRIMARY if selected else BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(12),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(
                        label,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        color=TEXT_PRIMARY,
                        text_align=ft.TextAlign.CENTER,
                    ),
                )
            )

    play_style_row = ft.Row(spacing=8)

    def select_play_style(new_style: str):
        nonlocal play_style
        if new_style not in (PLAY_STYLE_INDIVIDUAL, PLAY_STYLE_TEAMS):
            return
        sfx.play("click")
        play_style = new_style
        play_roster_title.value = "لوحة الفرق (طرابيزة ضد طرابيزة)" if play_style == PLAY_STYLE_TEAMS else "لوحة اللاعبين"
        save_data()
        render_play_style_selector()
        render_setup_roster()
        render_play_players()
        safe_update()

    def render_play_style_selector():
        play_style_row.controls.clear()
        styles = [
            (PLAY_STYLE_INDIVIDUAL, "فردي", ft.Icons.PERSON),
            (PLAY_STYLE_TEAMS, "فرق (طرابيزة ضد طرابيزة)", ft.Icons.GROUPS),
        ]
        for key, label, ic in styles:
            selected = play_style == key
            play_style_row.controls.append(
                ft.Container(
                    expand=True,
                    on_click=lambda e, s=key: select_play_style(s),
                    ink=True,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=9),
                    bgcolor=ACCENT_CYAN if selected else SURFACE_ALT,
                    border=ft.Border.all(1.5 if selected else 1, ACCENT_CYAN if selected else BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(12),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=6,
                        controls=[
                            ft.Icon(ic, size=17, color="#0B1120" if selected else TEXT_MUTED),
                            ft.Text(
                                label,
                                size=12,
                                weight=ft.FontWeight.BOLD,
                                color="#0B1120" if selected else TEXT_PRIMARY,
                            ),
                        ],
                    ),
                )
            )
        team_members_input.visible = play_style == PLAY_STYLE_TEAMS
        new_entry_input.label = "اسم الفريق / الطرابيزة" if play_style == PLAY_STYLE_TEAMS else "اسم اللاعب الجديد"
        new_entry_input.hint_text = "مثال: طرابيزة 3" if play_style == PLAY_STYLE_TEAMS else "مثال: سارة، عمر..."
        add_roster_title.value = "إضافة فريق جديد" if play_style == PLAY_STYLE_TEAMS else "إضافة لاعب جديد"

    target_score_input = ft.TextField(
        label="نقاط الفوز",
        value=str(target_score),
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        width=105,
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
    )

    def adjust_target_input(delta: int):
        sfx.play("click")
        try:
            current_val = int(target_score_input.value or target_score)
        except ValueError:
            current_val = target_score
        target_score_input.value = str(max(1, current_val + delta))
        safe_update()

    def update_target_score(e=None):
        nonlocal target_score
        try:
            val = int((target_score_input.value or "").strip())
            if val <= 0:
                raise ValueError
        except ValueError:
            target_score_input.value = str(target_score)
            notify("يرجى إدخال رقم صحيح أكبر من الصفر.", bgcolor="#7F1D1D")
            safe_update()
            return

        target_score = val
        save_data()
        render_play_players()
        sfx.play("click")
        notify(f"تم تحديد هدف الفوز بـ {target_score} نقاط.", bgcolor="#065F46")
        safe_update()

    def add_roster_entry(e=None):
        nonlocal setup_dirty
        name = (new_entry_input.value or "").strip()
        if not name:
            notify("اكتب الاسم أولاً.", bgcolor="#7F1D1D")
            return
        with data_lock:
            if play_style == PLAY_STYLE_TEAMS:
                raw_m = (team_members_input.value or "").strip()
                members = [m.strip() for m in raw_m.replace("،", ",").split(",") if m.strip()]
                teams.append({
                    "name": name,
                    "score": 0,
                    "lives": DEFAULT_LIVES,
                    "powerups": default_powerups(),
                    "members": members,
                })
                team_members_input.value = ""
            else:
                players.append({
                    "name": name,
                    "score": 0,
                    "lives": DEFAULT_LIVES,
                    "powerups": default_powerups(),
                })
        new_entry_input.value = ""
        save_data()
        render_setup_roster()
        render_play_players()
        setup_dirty = False
        sfx.play("click")
        safe_update()

    def delete_roster_entry(index: int):
        nonlocal setup_dirty
        with data_lock:
            roster = get_active_roster()
            if not (0 <= index < len(roster)):
                return
            removed = roster.pop(index)
        save_data()
        render_setup_roster()
        render_play_players()
        setup_dirty = False
        sfx.play("click")
        notify(f"تم حذف «{removed['name']}».")
        safe_update()

    def open_edit_team_dialog(index: int):
        with data_lock:
            if not (0 <= index < len(teams)):
                return
            cur_team = dict(teams[index])

        name_tf = ft.TextField(
            label="اسم الفريق",
            value=cur_team["name"],
            dense=True,
            border=input_border,
            bgcolor=SURFACE_ALT,
        )
        members_tf = ft.TextField(
            label="أسماء الأعضاء (افصل بفاصلة)",
            value="، ".join(cur_team.get("members", [])),
            hint_text="أحمد، محمد، علي",
            dense=True,
            border=input_border,
            bgcolor=SURFACE_ALT,
        )

        def save_team_edit(ev):
            new_name = (name_tf.value or "").strip()
            if not new_name:
                notify("اسم الفريق لا يمكن أن يكون فارغاً.", bgcolor="#7F1D1D")
                return
            new_members = [m.strip() for m in (members_tf.value or "").replace("،", ",").split(",") if m.strip()]
            with data_lock:
                if 0 <= index < len(teams):
                    teams[index]["name"] = new_name
                    teams[index]["members"] = new_members
            save_data()
            render_setup_roster()
            render_play_players()
            close_dialog(dlg)
            sfx.play("click")
            notify("تم تحديث بيانات الفريق!", bgcolor="#065F46")

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Text("تعديل الفريق", size=17, weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=320,
                content=ft.Column(tight=True, spacing=10, controls=[name_tf, members_tf]),
            ),
            actions=[
                make_btn("إلغاء", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
                make_btn("حفظ", icon=ft.Icons.CHECK, on_click=save_team_edit, bgcolor=ACCENT_PRIMARY, compact=True),
            ],
        )
        open_dialog(dlg)

    add_roster_title = ft.Text("إضافة لاعب جديد", size=15, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY)
    new_entry_input = ft.TextField(
        label="اسم اللاعب الجديد",
        hint_text="مثال: سارة، عمر...",
        expand=True,
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
        on_submit=add_roster_entry,
    )
    team_members_input = ft.TextField(
        label="أعضاء الفريق (اختياري - افصل بفاصلة)",
        hint_text="مثال: أحمد، كريم، يوسف",
        visible=play_style == PLAY_STYLE_TEAMS,
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
        on_submit=add_roster_entry,
    )
    setup_roster_count_text = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=TEXT_MUTED)
    setup_roster_list = ft.Column(spacing=8)

    def render_setup_roster():
        setup_roster_list.controls.clear()
        with data_lock:
            roster_snapshot = [dict(p) for p in get_active_roster()]

        label_kind = "الفرق المسجلة" if play_style == PLAY_STYLE_TEAMS else "اللاعبون المسجلون"
        setup_roster_count_text.value = f"{label_kind} ({len(roster_snapshot)})"

        for i, p in enumerate(roster_snapshot):
            members = p.get("members", [])
            sub_str = f"النقاط: {p['score']} • الأرواح: {p.get('lives', DEFAULT_LIVES)}"
            if play_style == PLAY_STYLE_TEAMS and members:
                sub_str = f"الأعضاء: {'، '.join(members)} | النقاط: {p['score']}"

            trailing_controls = []
            if play_style == PLAY_STYLE_TEAMS:
                trailing_controls.append(
                    ft.IconButton(
                        icon=ft.Icons.EDIT,
                        icon_color=ACCENT_CYAN,
                        icon_size=20,
                        tooltip="تعديل الفريق",
                        on_click=lambda e, idx=i: open_edit_team_dialog(idx),
                    )
                )
            trailing_controls.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    icon_color=ACCENT_DANGER,
                    icon_size=20,
                    tooltip="حذف",
                    on_click=lambda e, idx=i: delete_roster_entry(idx),
                )
            )

            setup_roster_list.controls.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(14),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Row(
                                expand=True,
                                spacing=10,
                                controls=[
                                    ft.Container(
                                        width=34,
                                        height=34,
                                        bgcolor=SURFACE_ALT,
                                        border_radius=ft.BorderRadius.all(17),
                                        alignment=ft.Alignment.CENTER,
                                        content=ft.Icon(ft.Icons.GROUPS, size=18, color=ACCENT_CYAN)
                                        if play_style == PLAY_STYLE_TEAMS
                                        else ft.Text(p["name"][:1], weight=ft.FontWeight.BOLD, color=ACCENT_CYAN),
                                    ),
                                    ft.Column(
                                        expand=True,
                                        spacing=2,
                                        controls=[
                                            ft.Text(p["name"], size=14, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                                            ft.Text(sub_str, size=11, color=TEXT_MUTED, max_lines=2),
                                        ],
                                    ),
                                ],
                            ),
                            ft.Row(spacing=0, controls=trailing_controls),
                        ],
                    ),
                )
            )

    setup_view = ft.ListView(
        expand=True,
        visible=False,
        spacing=12,
        controls=[
            ft.Container(
                padding=ft.Padding.all(14),
                bgcolor=SURFACE,
                border=ft.Border.all(1, BORDER_SUBTLE),
                border_radius=ft.BorderRadius.all(16),
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.Icon(ft.Icons.CASINO, color=ACCENT_WARNING, size=20),
                                ft.Text("وضع اللعب", size=15, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                            ],
                        ),
                        mode_selector_row,
                        mode_desc_text,
                        ft.Divider(height=1, color=BORDER_SUBTLE),
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Row(
                                    spacing=2,
                                    controls=[
                                        ft.IconButton(
                                            icon=ft.Icons.REMOVE_CIRCLE,
                                            icon_color=TEXT_MUTED,
                                            on_click=lambda e: adjust_target_input(-1),
                                        ),
                                        target_score_input,
                                        ft.IconButton(
                                            icon=ft.Icons.ADD_CIRCLE,
                                            icon_color=TEXT_MUTED,
                                            on_click=lambda e: adjust_target_input(1),
                                        ),
                                    ],
                                ),
                                make_btn(
                                    "حفظ",
                                    icon=ft.Icons.CHECK,
                                    on_click=update_target_score,
                                    bgcolor=ACCENT_PRIMARY,
                                    compact=True,
                                ),
                            ],
                        ),
                    ],
                ),
            ),
            ft.Container(
                padding=ft.Padding.all(14),
                bgcolor=SURFACE,
                border=ft.Border.all(1, BORDER_SUBTLE),
                border_radius=ft.BorderRadius.all(16),
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.Icon(ft.Icons.GROUPS, color=ACCENT_CYAN, size=20),
                                ft.Text("نظام اللعب", size=15, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                            ],
                        ),
                        play_style_row,
                    ],
                ),
            ),
            ft.Container(
                padding=ft.Padding.all(14),
                bgcolor=SURFACE,
                border=ft.Border.all(1, BORDER_SUBTLE),
                border_radius=ft.BorderRadius.all(16),
                content=ft.Column(
                    spacing=10,
                    controls=[
                        add_roster_title,
                        ft.Row(
                            spacing=8,
                            controls=[
                                new_entry_input,
                                ft.IconButton(
                                    icon=ft.Icons.ADD_CIRCLE,
                                    icon_color=ACCENT_SUCCESS,
                                    icon_size=38,
                                    tooltip="إضافة",
                                    on_click=add_roster_entry,
                                ),
                            ],
                        ),
                        team_members_input,
                    ],
                ),
            ),
            setup_roster_count_text,
            setup_roster_list,
        ],
    )

    # =========================================================================
    # 3. شاشة بنك الأسئلة (أقسام منسدلة كسولة + الصعوبة + البلاغات + Google Sheets)
    # =========================================================================
    bank_sync_detail_text = ft.Text(
        "المزامنة التلقائية مع Google Sheets مفعّلة",
        size=12,
        color=TEXT_MUTED,
    )
    bank_count_text = ft.Text(
        "",
        size=12,
        weight=ft.FontWeight.BOLD,
        color=ACCENT_CYAN,
    )

    def open_reports_manager_dialog(e=None):
        sfx.play("click")
        list_col = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, height=340)

        def rebuild_reports_list():
            list_col.controls.clear()
            with data_lock:
                rep_snapshot = [dict(r) for r in reports]
            if not rep_snapshot:
                list_col.controls.append(
                    ft.Container(
                        padding=ft.Padding.all(20),
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text("لا توجد بلاغات مسجلة حالياً! 🎉", color=TEXT_MUTED),
                    )
                )
                return

            for idx, r in enumerate(rep_snapshot):
                def remove_rep(ev, i=idx):
                    with data_lock:
                        if 0 <= i < len(reports):
                            reports.pop(i)
                            save_reports(REPORTS_FILE, reports)
                    update_reports_button_label()
                    rebuild_reports_list()
                    safe_update()

                meta_lines = [
                    ft.Row(
                        spacing=6,
                        controls=[
                            ft.Container(
                                padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                                bgcolor=get_category_color(r.get("category", "عامة")),
                                border_radius=ft.BorderRadius.all(6),
                                content=ft.Text(r.get("category", "عامة"), size=10, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
                            ),
                            ft.Text(r.get("reason", ""), size=11, color=ACCENT_WARNING, weight=ft.FontWeight.BOLD),
                        ],
                    ),
                    ft.Text(r.get("q", ""), size=13, weight=ft.FontWeight.W_600, color=TEXT_PRIMARY),
                    ft.Text(f"الإجابة: {r.get('a', '')}", size=12, color="#6EE7B7"),
                ]
                if r.get("note"):
                    meta_lines.append(ft.Text(f"ملاحظة: {r['note']}", size=11, color=TEXT_MUTED))
                if r.get("timestamp"):
                    meta_lines.append(ft.Text(r["timestamp"], size=10, color=TEXT_MUTED))

                list_col.controls.append(
                    ft.Container(
                        padding=ft.Padding.all(10),
                        bgcolor=SURFACE_ALT,
                        border=ft.Border.all(1, BORDER_SUBTLE),
                        border_radius=ft.BorderRadius.all(12),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.START,
                            controls=[
                                ft.Column(expand=True, spacing=4, controls=meta_lines),
                                ft.IconButton(
                                    icon=ft.Icons.DELETE,
                                    icon_color=ACCENT_DANGER,
                                    icon_size=19,
                                    tooltip="حذف البلاغ",
                                    on_click=remove_rep,
                                ),
                            ],
                        ),
                    )
                )

        def copy_all_reports(ev):
            with data_lock:
                formatted = format_reports_for_clipboard(reports)
            copy_to_clipboard(formatted)

        rebuild_reports_list()
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=SURFACE,
            shape=ft.RoundedRectangleBorder(radius=18),
            title=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.FLAG, color=ACCENT_WARNING),
                    ft.Text(f"البلاغات المسجلة ({len(reports)})", size=17, weight=ft.FontWeight.BOLD),
                ],
            ),
            content=ft.Container(width=350, content=list_col),
            actions=[
                make_btn(
                    "نسخ الكل",
                    icon=ft.Icons.CONTENT_COPY,
                    on_click=copy_all_reports,
                    bgcolor=ACCENT_PRIMARY,
                    compact=True,
                ),
                make_btn("إغلاق", on_click=lambda ev: close_dialog(dlg), outlined=True, compact=True),
            ],
        )
        open_dialog(dlg)

    reports_btn = make_btn(
        f"البلاغات ({len(reports)})",
        icon=ft.Icons.FLAG,
        on_click=open_reports_manager_dialog,
        outlined=True,
        compact=True,
    )

    def update_reports_button_label():
        reports_btn.content = f"البلاغات ({len(reports)})"

    new_q_input = ft.TextField(
        label="نص السؤال",
        multiline=True,
        min_lines=1,
        max_lines=3,
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
    )
    new_a_input = ft.TextField(
        label="الإجابة الصحيحة",
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
    )
    new_cat_input = make_dropdown(
        label="التصنيف",
        value="عامة",
        expand=True,
        options=[ft.dropdown.Option(c) for c in get_available_categories() if c != "الكل"],
    )
    new_diff_input = make_dropdown(
        label="الصعوبة",
        value="متوسط",
        width=120,
        options=[ft.dropdown.Option(d) for d in DIFFICULTIES],
    )

    def on_bank_search_change(e=None):
        category_limits.clear()
        render_questions_bank()
        safe_update()

    def clear_search(e=None):
        bank_search_input.value = ""
        expanded_categories.clear()
        category_limits.clear()
        render_questions_bank()
        safe_update()

    def collapse_all_categories(e=None):
        expanded_categories.clear()
        category_limits.clear()
        render_questions_bank()
        safe_update()

    bank_search_input = ft.TextField(
        hint_text="ابحث في الأسئلة أو الإجابات...",
        prefix_icon=ft.Icons.SEARCH,
        expand=True,
        dense=True,
        border=input_border,
        bgcolor=SURFACE_ALT,
        on_change=on_bank_search_change,
    )

    questions_list_view = ft.ListView(spacing=8, expand=True)

    def refresh_category_dropdowns():
        nonlocal selected_category
        cats = get_available_categories()
        non_all_opts = [ft.dropdown.Option(c) for c in cats if c != "الكل"]

        if selected_category not in cats:
            selected_category = "الكل"

        new_cat_input.options = non_all_opts
        if new_cat_input.value not in [c for c in cats if c != "الكل"]:
            new_cat_input.value = "عامة"

    def get_grouped_questions() -> tuple[dict[str, list[tuple[int, dict]]], int, int]:
        query = (bank_search_input.value or "").strip().lower()
        grouped: dict[str, list[tuple[int, dict]]] = {}
        matched_total = 0
        with data_lock:
            total_all = len(questions)
            for idx, q in enumerate(questions):
                q_cat = q.get("category", "عامة").strip() or "عامة"
                if query and query not in q["q"].lower() and query not in q["a"].lower():
                    continue
                grouped.setdefault(q_cat, []).append((idx, dict(q)))
                matched_total += 1
        return grouped, matched_total, total_all

    def build_question_item_card(orig_idx: int, q: dict) -> ft.Container:
        is_used = bool(q.get("used", False))
        diff = normalize_difficulty(q.get("difficulty"))
        diff_meta = get_difficulty_meta(diff)
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            bgcolor=SURFACE_ALT,
            border=ft.Border.all(1, BORDER_SUBTLE),
            border_radius=ft.BorderRadius.all(12),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    ft.Column(
                        expand=True,
                        spacing=4,
                        controls=[
                            ft.Row(
                                spacing=6,
                                controls=[
                                    ft.Container(
                                        padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                                        bgcolor=diff_meta["color"],
                                        border_radius=ft.BorderRadius.all(6),
                                        content=ft.Text(diff, size=10, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                                    ),
                                    ft.Text(
                                        "مستخدم" if is_used else "متاح",
                                        size=11,
                                        weight=ft.FontWeight.BOLD,
                                        color=TEXT_MUTED if is_used else ACCENT_SUCCESS,
                                    ),
                                ],
                            ),
                            ft.Text(q["q"], size=13, weight=ft.FontWeight.W_600, color=TEXT_PRIMARY),
                            ft.Text(f"الإجابة: {q['a']}", size=12, color="#6EE7B7"),
                        ],
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE,
                        icon_color=ACCENT_DANGER,
                        icon_size=20,
                        tooltip="حذف السؤال",
                        on_click=lambda e, idx=orig_idx: delete_question(idx),
                    ),
                ],
            ),
        )

    def build_category_items(cat_name: str, items: list[tuple[int, dict]], tile: ft.ExpansionTile) -> list[ft.Control]:
        limit = category_limits.get(cat_name, CATEGORY_PAGE_SIZE)
        visible_slice = items[:limit]
        controls: list[ft.Control] = [build_question_item_card(orig_idx, q) for orig_idx, q in visible_slice]

        remaining_more = len(items) - len(visible_slice)
        if remaining_more > 0:
            def load_more_in_cat(e, c=cat_name, t=tile, all_items=items):
                category_limits[c] = category_limits.get(c, CATEGORY_PAGE_SIZE) + CATEGORY_PAGE_SIZE
                t.controls = build_category_items(c, all_items, t)
                safe_update()

            controls.append(
                ft.Container(
                    padding=ft.Padding.only(top=4),
                    alignment=ft.Alignment.CENTER,
                    content=make_btn(
                        f"عرض المزيد من {cat_name} (متبقي {remaining_more})",
                        icon=ft.Icons.EXPAND_MORE,
                        on_click=load_more_in_cat,
                        outlined=True,
                        width=float("inf"),
                        compact=True,
                    ),
                )
            )
        return controls

    def delete_question(index: int):
        nonlocal bank_dirty
        with data_lock:
            if not (0 <= index < len(questions)):
                return
            questions.pop(index)
        save_data()
        refresh_category_dropdowns()
        update_play_counters()
        render_questions_bank()
        bank_dirty = False
        sfx.play("click")
        safe_update()

    def render_questions_bank():
        nonlocal bank_dirty
        questions_list_view.controls.clear()

        query = (bank_search_input.value or "").strip()
        grouped, matched_total, total_all = get_grouped_questions()

        ordered_cats = [c for c in BASE_CATEGORIES if c != "الكل" and c in grouped]
        for c in grouped:
            if c not in ordered_cats:
                ordered_cats.append(c)

        if query:
            bank_count_text.value = f"نتائج البحث: {matched_total} سؤال في {len(ordered_cats)} قسم (الإجمالي: {total_all})"
        else:
            bank_count_text.value = f"الإجمالي: {total_all} سؤال موزّعة في {len(ordered_cats)} أقسام"

        if not ordered_cats:
            questions_list_view.controls.append(
                ft.Container(
                    padding=ft.Padding.all(24),
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(14),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text("لا توجد أسئلة مطابقة للبحث الحالي.", color=TEXT_MUTED),
                )
            )
            bank_dirty = False
            return

        for cat_name in ordered_cats:
            items = grouped[cat_name]
            available_in_cat = sum(1 for _, q in items if not q.get("used", False))
            should_expand = bool(query) or (cat_name in expanded_categories)

            subtitle_str = (
                f"{len(items)} نتيجة مطابقة"
                if query
                else f"{len(items)} سؤال • {available_in_cat} متاح"
            )

            tile = ft.ExpansionTile(
                title=ft.Text(cat_name, size=15, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                subtitle=ft.Text(subtitle_str, size=12, color=TEXT_MUTED),
                leading=ft.Container(
                    width=34,
                    height=34,
                    bgcolor=get_category_color(cat_name),
                    border_radius=ft.BorderRadius.all(10),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(str(len(items)), size=12, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                ),
                expanded=should_expand,
                controls_padding=ft.Padding.only(left=10, right=10, bottom=10),
                controls=[],
            )

            if should_expand:
                tile.controls = build_category_items(cat_name, items, tile)

            def on_tile_toggle(e, c=cat_name, t=tile, cat_items=items):
                is_open = (
                    str(e.data).lower() == "true"
                    if getattr(e, "data", None) is not None
                    else bool(t.expanded)
                )
                t.expanded = is_open
                if is_open:
                    expanded_categories.add(c)
                    t.controls = build_category_items(c, cat_items, t)
                else:
                    expanded_categories.discard(c)
                    category_limits.pop(c, None)
                    t.controls = []
                safe_update()

            tile.on_change = on_tile_toggle

            questions_list_view.controls.append(
                ft.Container(
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(14),
                    content=tile,
                )
            )
        bank_dirty = False

    def add_question(e=None):
        nonlocal bank_dirty
        q_val = (new_q_input.value or "").strip()
        a_val = (new_a_input.value or "").strip()
        cat_val = (new_cat_input.value or "عامة").strip() or "عامة"
        diff_val = normalize_difficulty(new_diff_input.value)

        if not q_val or not a_val:
            notify("يرجى إدخال نص السؤال والإجابة معاً.", bgcolor="#7F1D1D")
            return

        with data_lock:
            if any(q["q"] == q_val for q in questions):
                notify("هذا السؤال موجود بالفعل في البنك!", bgcolor="#78350F")
                return
            questions.insert(0, {"q": q_val, "a": a_val, "category": cat_val, "difficulty": diff_val, "used": False})

        new_q_input.value = ""
        new_a_input.value = ""
        save_data()
        refresh_category_dropdowns()
        update_play_counters()
        render_questions_bank()
        bank_dirty = False
        sfx.play("click")
        notify("تمت إضافة السؤال بنجاح!", bgcolor="#065F46")
        safe_update()

    # =========================================================================
    # المزامنة التلقائية واليدوية مع Google Sheets في الخلفية
    # =========================================================================
    manual_sync_btn = make_btn(
        "تحديث",
        icon=ft.Icons.CLOUD_SYNC,
        on_click=trigger_manual_sync,
        bgcolor=ACCENT_SUCCESS,
        color=TEXT_PRIMARY,
        compact=True,
    )

    def set_sync_ui(state: str, detail: str):
        if state == "syncing":
            sync_ring.visible = True
            sync_status_icon.visible = False
            sync_status_short.value = "مزامنة..."
            sync_status_short.color = ACCENT_CYAN
            manual_sync_btn.disabled = True
        elif state == "ok":
            sync_ring.visible = False
            sync_status_icon.visible = True
            sync_status_icon.icon = ft.Icons.CLOUD_DONE
            sync_status_icon.color = ACCENT_SUCCESS
            sync_status_short.value = f"{len(questions)}"
            sync_status_short.color = TEXT_PRIMARY
            manual_sync_btn.disabled = False
        else:
            sync_ring.visible = False
            sync_status_icon.visible = True
            sync_status_icon.icon = ft.Icons.CLOUD_OFF
            sync_status_icon.color = ACCENT_WARNING
            sync_status_short.value = "محلي"
            sync_status_short.color = ACCENT_WARNING
            manual_sync_btn.disabled = False

        bank_sync_detail_text.value = detail
        safe_update()

    def sync_worker(silent: bool = False):
        nonlocal is_syncing, bank_dirty
        with sync_lock:
            if is_syncing:
                return
            is_syncing = True

        if not GOOGLE_SHEET_ID or GOOGLE_SHEET_ID == "PUT_YOUR_GOOGLE_SHEET_ID_HERE":
            with sync_lock:
                is_syncing = False
            set_sync_ui("error", "لم يتم ضبط معرف Google Sheets.")
            if not silent:
                notify("يرجى وضع الـ ID الخاص بشيت جوجل في متغير GOOGLE_SHEET_ID أولاً!", bgcolor="#78350F")
            return

        set_sync_ui("syncing", "جاري جلب أحدث الأسئلة من Google Sheets...")
        sheet_csv_url = f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEET_ID}/export?format=csv"

        try:
            req = urllib.request.Request(sheet_csv_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as response:
                csv_text = response.read().decode("utf-8-sig")

            reader = csv.DictReader(io.StringIO(csv_text))
            has_diff_col = bool(reader.fieldnames and any((f or "").strip().lower() == "difficulty" for f in reader.fieldnames))
            added_count = 0
            updated_count = 0

            with data_lock:
                existing_q_texts = {q["q"]: q for q in questions}
                for row in reader:
                    q_text = (row.get("q") or "").strip()
                    a_text = (row.get("a") or "").strip()
                    cat_text = (row.get("category") or "عامة").strip() or "عامة"
                    raw_diff = (row.get("difficulty") or "").strip() if has_diff_col else ""
                    diff_text = normalize_difficulty(raw_diff) if raw_diff else "متوسط"

                    if not q_text or not a_text:
                        continue

                    existing = existing_q_texts.get(q_text)
                    if existing is None:
                        new_item = {
                            "q": q_text,
                            "a": a_text,
                            "category": cat_text,
                            "difficulty": diff_text,
                            "used": False,
                        }
                        questions.append(new_item)
                        existing_q_texts[q_text] = new_item
                        added_count += 1
                    else:
                        changed = False
                        if existing.get("a") != a_text:
                            existing["a"] = a_text
                            changed = True
                        if existing.get("category") != cat_text:
                            existing["category"] = cat_text
                            changed = True
                        if raw_diff and existing.get("difficulty") != diff_text:
                            existing["difficulty"] = diff_text
                            changed = True
                        if changed:
                            updated_count += 1

                total_now = len(questions)

            if added_count > 0 or updated_count > 0 or not os.path.exists(DATA_FILE):
                save_data()
                bank_dirty = True

            refresh_category_dropdowns()
            update_play_counters()
            if active_tab == 2:
                render_questions_bank()
            else:
                bank_count_text.value = f"الإجمالي: {total_now} سؤال"

            now_str = datetime.now().strftime("%H:%M")
            set_sync_ui("ok", f"آخر تحديث الساعة {now_str} • {total_now} سؤال")

            if added_count > 0 or updated_count > 0:
                notify(
                    f"تم تحديث الأسئلة: +{added_count} جديد، {updated_count} معدّل (الإجمالي {total_now})",
                    bgcolor="#065F46",
                )
            elif not silent:
                notify(f"بنك الأسئلة محدّث بالفعل ({total_now} سؤال).", bgcolor="#065F46")
        except Exception:
            set_sync_ui("error", f"وضع محلي — تعذّر الاتصال بالشيت ({len(questions)} سؤال)")
            if not silent:
                notify("فشل الاتصال بالشيت! تأكد من اتصالك بالإنترنت وصلاحيات الرابط.", bgcolor="#7F1D1D")
        finally:
            with sync_lock:
                is_syncing = False

    def start_background_sync(silent: bool = True):
        if is_syncing:
            return
        try:
            if hasattr(page, "run_thread"):
                page.run_thread(sync_worker, silent)
                return
        except Exception:
            pass
        threading.Thread(target=sync_worker, args=(silent,), daemon=True).start()

    add_question_tile = ft.Container(
        bgcolor=SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(16),
        content=ft.ExpansionTile(
            title=ft.Text("إضافة سؤال جديد يدوياً", size=14, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
            leading=ft.Icon(ft.Icons.ADD_CIRCLE, color=ACCENT_PRIMARY),
            controls_padding=ft.Padding.only(left=12, right=12, bottom=12),
            controls=[
                ft.Column(
                    spacing=8,
                    controls=[
                        new_q_input,
                        new_a_input,
                        ft.Row(spacing=8, controls=[new_cat_input, new_diff_input]),
                        make_btn(
                            "حفظ في بنك الأسئلة",
                            icon=ft.Icons.ADD,
                            on_click=add_question,
                            bgcolor=ACCENT_PRIMARY,
                            width=float("inf"),
                            compact=True,
                        ),
                    ],
                )
            ],
        ),
    )

    sync_banner = ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=9),
        bgcolor=SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(16),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Column(
                    expand=True,
                    spacing=2,
                    controls=[
                        ft.Text("Google Sheets", size=13, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                        bank_sync_detail_text,
                    ],
                ),
                ft.Row(spacing=6, controls=[reports_btn, manual_sync_btn]),
            ],
        ),
    )

    questions_view = ft.Column(
        expand=True,
        visible=False,
        spacing=9,
        controls=[
            sync_banner,
            add_question_tile,
            ft.Row(
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    bank_search_input,
                    ft.IconButton(
                        icon=ft.Icons.CLEAR,
                        icon_color=TEXT_MUTED,
                        tooltip="مسح البحث",
                        on_click=clear_search,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.UNFOLD_LESS,
                        icon_color=TEXT_MUTED,
                        tooltip="طي جميع الأقسام",
                        on_click=collapse_all_categories,
                    ),
                ],
            ),
            bank_count_text,
            questions_list_view,
        ],
    )

    # =========================================================================
    # شريط التنقل السفلي النحيف (Slim Bottom Navigation Bar)
    # =========================================================================
    nav_items_meta = [
        (0, ft.Icons.SPORTS_ESPORTS, "اللعب"),
        (1, ft.Icons.PEOPLE, "اللاعبين والجولة"),
        (2, ft.Icons.QUIZ, "بنك الأسئلة"),
    ]
    nav_tabs_row = ft.Row(alignment=ft.MainAxisAlignment.SPACE_AROUND, spacing=6)

    def switch_tab(idx: int):
        nonlocal active_tab, setup_dirty, bank_dirty
        active_tab = idx

        play_view.visible = idx == 0
        setup_view.visible = idx == 1
        questions_view.visible = idx == 2

        if idx == 1 and setup_dirty:
            render_mode_selector()
            render_play_style_selector()
            render_setup_roster()
            setup_dirty = False
        elif idx == 2 and bank_dirty:
            render_questions_bank()
            bank_dirty = False

        render_bottom_nav()
        safe_update()

    def render_bottom_nav():
        nav_tabs_row.controls.clear()
        for tab_idx, ic, lbl in nav_items_meta:
            is_sel = active_tab == tab_idx
            nav_tabs_row.controls.append(
                ft.Container(
                    expand=True,
                    on_click=lambda e, i=tab_idx: switch_tab(i),
                    ink=True,
                    padding=ft.Padding.symmetric(horizontal=6, vertical=4),
                    bgcolor="#23314E" if is_sel else ft.Colors.TRANSPARENT,
                    border_radius=ft.BorderRadius.all(12),
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=1,
                        controls=[
                            ft.Icon(ic, size=19, color=ACCENT_CYAN if is_sel else TEXT_MUTED),
                            ft.Text(
                                lbl,
                                size=10,
                                weight=ft.FontWeight.BOLD if is_sel else ft.FontWeight.W_500,
                                color=TEXT_PRIMARY if is_sel else TEXT_MUTED,
                                max_lines=1,
                            ),
                        ],
                    ),
                )
            )

    render_bottom_nav()
    page.bottom_appbar = ft.BottomAppBar(
        bgcolor=SURFACE,
        height=54,
        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        content=nav_tabs_row,
    )

    # =========================================================================
    # التهيئة الفورية السريعة (بدون بناء قوائم التبويبات الأخرى عند الفتح)
    # =========================================================================
    play_roster_title.value = "لوحة الفرق (طرابيزة ضد طرابيزة)" if play_style == PLAY_STYLE_TEAMS else "لوحة اللاعبين"
    render_play_players()
    bank_count_text.value = f"الإجمالي: {len(questions)} سؤال"
    page.add(play_view, setup_view, questions_view)

    # مزامنة تلقائية في الخلفية من Google Sheets بمجرد فتح التطبيق
    start_background_sync(silent=True)


if __name__ == "__main__":
    assets_arg = ASSETS_DIR if os.path.isdir(ASSETS_DIR) else APP_DIR
    if hasattr(ft, "run"):
        ft.run(main, assets_dir=assets_arg)
    else:
        ft.app(target=main, assets_dir=assets_arg)
