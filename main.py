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
    page.padding = ft.Padding.symmetric(horizontal=14, vertical=10)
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
        toolbar_height=60,
        title=ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Image(
                    src=LOGO_SRC,
                    width=42,
                    height=42,
                    fit=ft.BoxFit.CONTAIN,
                ),
                ft.Text(APP_NAME, size=18, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
            ],
        ),
        actions=[sound_toggle_btn, appbar_sync_chip],
    )

    # =========================================================================
    # المؤقت الاختياري (Countdown Timer +15s مع كوباية الشاي)
    # =========================================================================
    timer_text = ft.Text(f"{DEFAULT_TIMER_SECONDS} ث", size=13, weight=ft.FontWeight.BOLD, color=ACCENT_CYAN)
    timer_bar = ft.ProgressBar(
        value=1.0,
        bar_height=6,
        color=ACCENT_CYAN,
        bgcolor=SURFACE_ALT,
        border_radius=ft.BorderRadius.all(4),
        expand=True,
    )
    timer_container = ft.Container(
        visible=timer_enabled,
        padding=ft.Padding.symmetric(horizontal=12, vertical=7),
        bgcolor=SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.TIMER, size=18, color=ACCENT_CYAN),
                timer_bar,
                timer_text,
            ],
        ),
    )

    def refresh_timer_ui():
        frac = max(0.0, min(1.0, timer_seconds_left / max(1, timer_total_seconds)))
        timer_bar.value = frac
        if timer_seconds_left <= 0:
            timer_text.value = "انتهى الوقت!"
            timer_text.color = ACCENT_DANGER
            timer_bar.color = ACCENT_DANGER
        elif timer_seconds_left <= 5:
            timer_text.value = f"{timer_seconds_left} ث"
            timer_text.color = ACCENT_DANGER
            timer_bar.color = ACCENT_DANGER
        elif timer_seconds_left <= 10:
            timer_text.value = f"{timer_seconds_left} ث"
            timer_text.color = ACCENT_WARNING
            timer_bar.color = ACCENT_WARNING
        else:
            timer_text.value = f"{timer_seconds_left} ث"
            timer_text.color = ACCENT_CYAN
            timer_bar.color = ACCENT_CYAN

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
            return
        with timer_lock:
            timer_gen += 1
            my_gen = timer_gen
            timer_seconds_left = max(1, seconds)
            timer_total_seconds = max(DEFAULT_TIMER_SECONDS, seconds)
            timer_running = True
        timer_container.visible = True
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
            timer_toggle_btn.icon = ft.Icons.TIMER
            timer_toggle_btn.icon_color = ACCENT_CYAN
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

        timer_container.visible = True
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
        nonlocal timer_enabled
        sfx.play("click")
        timer_enabled = not timer_enabled
        timer_toggle_btn.icon = ft.Icons.TIMER if timer_enabled else ft.Icons.TIMER_OFF
        timer_toggle_btn.icon_color = ACCENT_CYAN if timer_enabled else TEXT_MUTED
        timer_container.visible = timer_enabled
        save_data()
        if timer_enabled:
            if has_active_question and question_revealed:
                start_round_timer(DEFAULT_TIMER_SECONDS)
            else:
                with timer_lock:
                    nonlocal timer_seconds_left, timer_total_seconds
                    timer_seconds_left = DEFAULT_TIMER_SECONDS
                    timer_total_seconds = DEFAULT_TIMER_SECONDS
                refresh_timer_ui()
                notify("تم تفعيل مؤقت 30 ثانية للجولة.", bgcolor="#065F46")
        else:
            stop_timer()
            notify("تم إيقاف المؤقت.")
        safe_update()

    # =========================================================================
    # 1. شاشة اللعب (Game Arena)
    # =========================================================================
    def get_filtered_pool_stats(selected_cat: str, selected_diff: str) -> tuple[int, int, int]:
        cat_clean = (selected_cat or "الكل").strip()
        diff_clean = (selected_diff or "الكل").strip()
        with data_lock:
            total_all = len(questions)
            used_all = sum(1 for q in questions if q.get("used", False))
            matching = [
                q
                for q in questions
                if (cat_clean == "الكل" or q.get("category", "عامة").strip() == cat_clean)
                and (diff_clean == "الكل" or normalize_difficulty(q.get("difficulty")) == diff_clean)
            ]
            remaining = sum(1 for q in matching if not q.get("used", False))
            return remaining, len(matching), used_all

    mode_badge_text = ft.Text(GAME_MODES[game_mode], size=12, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    mode_badge_pill = ft.Container(
        padding=ft.Padding.symmetric(horizontal=9, vertical=5),
        bgcolor=ACCENT_PRIMARY,
        border_radius=ft.BorderRadius.all(10),
        content=mode_badge_text,
    )
    target_badge_text = ft.Text("", size=12, color=ACCENT_WARNING, weight=ft.FontWeight.BOLD)
    remaining_badge_text = ft.Text("", size=12, color=ACCENT_CYAN, weight=ft.FontWeight.BOLD)

    timer_toggle_btn = ft.IconButton(
        icon=ft.Icons.TIMER if timer_enabled else ft.Icons.TIMER_OFF,
        icon_color=ACCENT_CYAN if timer_enabled else TEXT_MUTED,
        icon_size=20,
        tooltip="تشغيل / إيقاف المؤقت (30 ثانية)",
        on_click=toggle_timer_setting,
    )

    def update_play_counters():
        selected_cat = category_dropdown.value or "الكل"
        selected_diff = difficulty_dropdown.value or "الكل"
        remaining, pool_total, used_all = get_filtered_pool_stats(selected_cat, selected_diff)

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
        reset_pool_btn.content = (
            f"إعادة تفعيل الأسئلة ({used_all} مستخدم)" if used_all > 0 else "إعادة تفعيل كل الأسئلة"
        )
        reset_pool_btn.disabled = used_all == 0

    def on_play_filter_change(e=None):
        update_play_counters()
        safe_update()

    category_dropdown = make_dropdown(
        label="التصنيف",
        value="الكل",
        expand=True,
        options=[ft.dropdown.Option(c) for c in get_available_categories()],
        on_select=on_play_filter_change,
    )
    difficulty_dropdown = make_dropdown(
        label="الصعوبة",
        value="الكل",
        width=112,
        options=[ft.dropdown.Option(d) for d in DIFFICULTY_FILTERS],
        on_select=on_play_filter_change,
    )

    category_badge_text = ft.Text("", size=12, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    category_badge = ft.Container(
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        bgcolor=ACCENT_PRIMARY,
        border_radius=ft.BorderRadius.all(18),
        content=category_badge_text,
    )

    difficulty_badge_text = ft.Text("", size=12, color=TEXT_PRIMARY, weight=ft.FontWeight.BOLD)
    difficulty_badge = ft.Container(
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        bgcolor=ACCENT_WARNING,
        border_radius=ft.BorderRadius.all(18),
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

    report_flag_btn = ft.IconButton(
        icon=ft.Icons.FLAG_OUTLINED,
        icon_color=TEXT_MUTED,
        icon_size=20,
        tooltip="بلّغ عن سؤال",
        on_click=open_report_dialog,
    )

    question_meta_row = ft.Row(
        visible=False,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(spacing=6, controls=[category_badge, difficulty_badge]),
            report_flag_btn,
        ],
    )

    passed_banner_text = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color="#FDE68A")
    passed_banner = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
        bgcolor="#78350F",
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(10),
        alignment=ft.Alignment.CENTER,
        content=passed_banner_text,
    )

    welcome_logo = ft.Container(
        visible=True,
        alignment=ft.Alignment.CENTER,
        content=ft.Image(
            src=LOGO_SRC,
            width=104,
            height=104,
            fit=ft.BoxFit.CONTAIN,
        ),
    )

    question_text = ft.Text(
        current_question["q"],
        size=18,
        weight=ft.FontWeight.BOLD,
        color=TEXT_PRIMARY,
        text_align=ft.TextAlign.CENTER,
    )

    # لوحة وضع الرهان والدوبل (Bet & Double)
    bettor_dropdown = make_dropdown(
        label="المتراهن",
        value="",
        expand=True,
        options=[],
    )
    bet_stake_label = ft.Text("", size=12, color=ACCENT_WARNING, weight=ft.FontWeight.BOLD)
    bet_choice_row = ft.Row(alignment=ft.MainAxisAlignment.CENTER, spacing=6)

    def get_current_bet_points() -> int:
        if bet_choice == "double":
            base_pts = get_difficulty_meta(current_question.get("difficulty", "متوسط"))["points"]
            return base_pts * 2
        try:
            return max(1, int(bet_choice))
        except ValueError:
            return 1

    def refresh_bettor_dropdown():
        roster = get_active_roster()
        names = [p["name"] for p in roster]
        bettor_dropdown.options = [ft.dropdown.Option(n) for n in names]
        if bettor_dropdown.value not in names:
            bettor_dropdown.value = names[0] if names else ""

    def select_bet_choice(val: str):
        nonlocal bet_choice
        sfx.play("click")
        bet_choice = val
        render_bet_choice_buttons()
        safe_update()

    def render_bet_choice_buttons():
        bet_choice_row.controls.clear()
        opts = [("1", "1 نقطة"), ("2", "2 نقطة"), ("3", "3 نقاط"), ("double", "دوبل x2")]
        for key, lbl in opts:
            selected = bet_choice == key
            bet_choice_row.controls.append(
                ft.Container(
                    on_click=lambda e, k=key: select_bet_choice(k),
                    ink=True,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=7),
                    bgcolor=ACCENT_WARNING if selected else SURFACE_ALT,
                    border=ft.Border.all(1.5 if selected else 1, ACCENT_WARNING if selected else BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(10),
                    content=ft.Text(
                        lbl,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        color="#0B1120" if selected else TEXT_PRIMARY,
                    ),
                )
            )
        pts = get_current_bet_points()
        bet_stake_label.value = f"قيمة الرهان الحالي: {pts} {'نقطة' if pts == 1 else 'نقاط'}"

    def reveal_bet_question(e=None):
        nonlocal question_revealed
        if not has_active_question:
            return
        question_revealed = True
        question_text.value = current_question["q"]
        bet_setup_panel.visible = False
        bet_resolve_panel.visible = True
        pts = get_current_bet_points()
        bettor_name = bettor_dropdown.value or ""
        bet_active_info.value = f"رهان «{bettor_name}» على {pts} {'نقطة' if pts == 1 else 'نقاط'}"
        bet_win_btn.content = f"+كسب الرهان (+{pts})"
        bet_lose_btn.content = f"-خسر الرهان (-{pts})"
        bet_win_btn.disabled = False
        bet_lose_btn.disabled = False
        sync_card_controls_state()
        sfx.play("reveal")
        if timer_enabled:
            start_round_timer(DEFAULT_TIMER_SECONDS)
        safe_update()

    def resolve_bet(won: bool):
        nonlocal bet_resolved
        if bet_resolved:
            return
        bettor_name = bettor_dropdown.value
        pts = get_current_bet_points()
        roster = get_active_roster()
        idx = next((i for i, p in enumerate(roster) if p["name"] == bettor_name), None)
        if idx is None:
            notify("اختر اللاعب/الفريق المتراهن أولاً.", bgcolor="#78350F")
            return
        bet_resolved = True
        bet_win_btn.disabled = True
        bet_lose_btn.disabled = True
        stop_timer()
        if won:
            change_score(idx, pts, play_sfx=True)
            notify(f"برافو! «{bettor_name}» كسب الرهان (+{pts})!", bgcolor="#065F46")
        else:
            change_score(idx, -pts, play_sfx=True)
            notify(f"للأسف! «{bettor_name}» خسر الرهان (-{pts}).", bgcolor="#7F1D1D")
        safe_update()

    bet_setup_panel = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.all(12),
        bgcolor=SURFACE_ALT,
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(14),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
            controls=[
                ft.Text("حدد المتراهن وقيمة الرهان قبل كشف السؤال", size=13, color="#FDE68A", weight=ft.FontWeight.BOLD),
                bettor_dropdown,
                bet_choice_row,
                bet_stake_label,
                make_btn(
                    "اكشف السؤال",
                    icon=ft.Icons.VISIBILITY,
                    on_click=reveal_bet_question,
                    bgcolor=ACCENT_WARNING,
                    color="#0B1120",
                    width=float("inf"),
                ),
            ],
        ),
    )

    bet_active_info = ft.Text("", size=12, color="#FDE68A", weight=ft.FontWeight.BOLD)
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
    bet_resolve_panel = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
        bgcolor=SURFACE_ALT,
        border=ft.Border.all(1, BORDER_SUBTLE),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            controls=[
                bet_active_info,
                ft.Row(spacing=8, controls=[bet_win_btn, bet_lose_btn]),
            ],
        ),
    )

    # صندوق التغشيشة (Hint) وصندوق الإجابة
    hint_value_text = ft.Text("", size=14, color="#FDE68A", weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
    hint_box = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        bgcolor="#451A03",
        border=ft.Border.all(1, ACCENT_WARNING),
        border_radius=ft.BorderRadius.all(12),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
            controls=[
                ft.Icon(ft.Icons.LIGHTBULB, color=ACCENT_WARNING, size=18),
                ft.Container(content=hint_value_text, expand=True),
            ],
        ),
    )

    answer_value_text = ft.Text(
        "",
        size=16,
        color="#6EE7B7",
        weight=ft.FontWeight.BOLD,
        text_align=ft.TextAlign.CENTER,
    )
    answer_box = ft.Container(
        visible=False,
        width=float("inf"),
        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
        bgcolor="#064E3B",
        border=ft.Border.all(1, ACCENT_SUCCESS),
        border_radius=ft.BorderRadius.all(14),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Icon(ft.Icons.CHECK_CIRCLE, color=ACCENT_SUCCESS, size=20),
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
            padding=ft.Padding.symmetric(horizontal=4, vertical=6),
            bgcolor=SURFACE_ALT,
            border=ft.Border.all(1, BORDER_SUBTLE),
            border_radius=ft.BorderRadius.all(10),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=2,
                controls=[
                    ft.Icon(icon, size=17, color=color),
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
        doubt_btn.disabled = not can_interact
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
        selected_cat = (force_category or category_dropdown.value or "الكل").strip()
        selected_diff = "الكل" if force_category else (difficulty_dropdown.value or "الكل").strip()

        with data_lock:
            available = [
                i
                for i, q in enumerate(questions)
                if not q.get("used", False)
                and (selected_cat == "الكل" or q.get("category", "عامة").strip() == selected_cat)
                and (selected_diff == "الكل" or normalize_difficulty(q.get("difficulty")) == selected_diff)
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
        bet_setup_panel.visible = False
        bet_resolve_panel.visible = False

        if chosen is None:
            has_active_question = False
            question_revealed = False
            current_question["q"] = (
                f"انتهت الأسئلة المتاحة ({selected_cat} / {selected_diff})!\n"
                "غيّر التصنيف أو الصعوبة، أو اضغط «إعادة تفعيل الأسئلة»."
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
                question_text.value = "🎰 السؤال جاهز! حدد الرهان ثم اضغط «اكشف السؤال»"
                refresh_bettor_dropdown()
                render_bet_choice_buttons()
                bet_setup_panel.visible = True
                sfx.play("click")
            else:
                question_revealed = True
                question_text.value = chosen["q"]
                if game_mode == GAME_MODE_BET:
                    bet_resolve_panel.visible = True
                    pts = get_current_bet_points()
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
            new_score = max(0, old_score + int(delta))
            if new_score == old_score and delta < 0:
                if play_sfx:
                    sfx.play("wrong")
                return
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

    players_play_column = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

    def render_play_players():
        players_play_column.controls.clear()
        update_play_counters()
        refresh_bettor_dropdown()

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
                    padding=ft.Padding.all(18),
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    border_radius=ft.BorderRadius.all(14),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(
                        f"لا يوجد {empty_label} بعد. أضف من تبويب «اللاعبين والجولة».",
                        color=TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                    ),
                )
            )
            return

        max_score = max(p["score"] for p in roster_snapshot)
        grid_row = ft.ResponsiveRow(spacing=8, run_spacing=8)

        for i, p in enumerate(roster_snapshot):
            score = p["score"]
            lives = p["lives"]
            pu_left = sum(1 for k in POWERUP_KEYS if p["powerups"].get(k, 0) > 0)
            members = p["members"]
            is_sudden = game_mode == GAME_MODE_SUDDEN_DEATH
            is_eliminated = is_sudden and lives <= 0
            is_leader = (not is_sudden) and max_score > 0 and score == max_score

            card_border = ACCENT_DANGER if is_eliminated else (ACCENT_WARNING if is_leader else BORDER_SUBTLE)

            header_controls = []
            if is_leader:
                header_controls.append(ft.Icon(ft.Icons.WORKSPACE_PREMIUM, size=15, color=ACCENT_WARNING))
            elif play_style == PLAY_STYLE_TEAMS:
                header_controls.append(ft.Icon(ft.Icons.GROUPS, size=15, color=ACCENT_CYAN))
            header_controls.append(
                ft.Text(
                    p["name"],
                    size=14,
                    weight=ft.FontWeight.BOLD,
                    color=TEXT_PRIMARY,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                )
            )

            card_body: list[ft.Control] = [
                ft.Row(
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=4,
                    controls=header_controls,
                ),
            ]

            if play_style == PLAY_STYLE_TEAMS and members:
                card_body.append(
                    ft.Text(
                        " • ".join(members),
                        size=10,
                        color=TEXT_MUTED,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        text_align=ft.TextAlign.CENTER,
                    )
                )

            if is_sudden:
                cups_row = ft.Row(
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=4,
                    controls=[
                        ft.Icon(
                            ft.Icons.LOCAL_CAFE,
                            size=20,
                            color=ACCENT_WARNING if cup_i < lives else "#334155",
                        )
                        for cup_i in range(DEFAULT_LIVES)
                    ],
                )
                card_body.append(cups_row)
                if is_eliminated:
                    card_body.append(
                        ft.Container(
                            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                            bgcolor="#7F1D1D",
                            border_radius=ft.BorderRadius.all(8),
                            content=ft.Text("خرج من القعدة", size=11, weight=ft.FontWeight.BOLD, color="#FCA5A5"),
                        )
                    )
                else:
                    card_body.append(
                        make_btn(
                            "-كوباية (غلط)",
                            on_click=lambda e, idx=i: lose_life(idx),
                            bgcolor="#991B1B",
                            color=TEXT_PRIMARY,
                            width=float("inf"),
                            compact=True,
                        )
                    )
            else:
                progress = min(1.0, score / max(1, int(target_score)))
                card_body.append(
                    ft.ProgressBar(
                        value=progress,
                        bar_height=5,
                        color=ACCENT_WARNING if is_leader else ACCENT_PRIMARY,
                        bgcolor=SURFACE_ALT,
                        border_radius=ft.BorderRadius.all(4),
                    )
                )
                card_body.append(
                    ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=4,
                        controls=[
                            ft.IconButton(
                                icon=ft.Icons.REMOVE_CIRCLE,
                                icon_color=ACCENT_DANGER if score > 0 else BORDER_SUBTLE,
                                icon_size=26,
                                disabled=score <= 0,
                                on_click=lambda e, idx=i: change_score(idx, -1),
                            ),
                            ft.Container(
                                width=42,
                                padding=ft.Padding.symmetric(vertical=4),
                                bgcolor=SURFACE_ALT,
                                border=ft.Border.all(1, BORDER_SUBTLE),
                                border_radius=ft.BorderRadius.all(10),
                                alignment=ft.Alignment.CENTER,
                                content=ft.Text(str(score), size=17, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.ADD_CIRCLE,
                                icon_color=ACCENT_SUCCESS,
                                icon_size=26,
                                on_click=lambda e, idx=i: change_score(idx, 1),
                            ),
                        ],
                    )
                )

            card_body.append(
                ft.Text(f"⚡ مساعدات: {pu_left}/4", size=10, color=TEXT_MUTED)
            )

            card = ft.Container(
                col=6,
                padding=ft.Padding.symmetric(horizontal=9, vertical=9),
                bgcolor=SURFACE,
                opacity=0.45 if is_eliminated else 1.0,
                border=ft.Border.all(1.5 if (is_leader or is_eliminated) else 1, card_border),
                border_radius=ft.BorderRadius.all(16),
                content=ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=6,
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
    )
    toggle_answer_btn = make_btn(
        "إظهار الإجابة",
        icon=ft.Icons.VISIBILITY,
        on_click=toggle_answer,
        outlined=True,
        expand=True,
        disabled=True,
    )
    doubt_btn = make_btn(
        "أشك في السؤال (رهان بنقطة)",
        icon=ft.Icons.GAVEL,
        on_click=open_doubt_dialog,
        outlined=True,
        width=float("inf"),
        disabled=True,
        compact=True,
    )
    reset_pool_btn = make_btn(
        "إعادة تفعيل كل الأسئلة",
        icon=ft.Icons.RESTORE,
        on_click=reset_questions_pool,
        outlined=True,
        compact=True,
    )

    question_hero_card = ft.Container(
        width=float("inf"),
        padding=ft.Padding.all(14),
        border_radius=ft.BorderRadius.all(18),
        border=ft.Border.all(1, BORDER_SUBTLE),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT,
            end=ft.Alignment.BOTTOM_RIGHT,
            colors=["#1B2742", "#111827"],
        ),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
            controls=[
                ft.Row(spacing=8, controls=[category_dropdown, difficulty_dropdown]),
                question_meta_row,
                passed_banner,
                welcome_logo,
                ft.Container(
                    width=float("inf"),
                    padding=ft.Padding.symmetric(horizontal=4, vertical=4),
                    alignment=ft.Alignment.CENTER,
                    content=question_text,
                ),
                bet_setup_panel,
                bet_resolve_panel,
                hint_box,
                answer_box,
                powerups_bar,
                ft.Row(spacing=8, controls=[new_question_btn, toggle_answer_btn]),
                doubt_btn,
            ],
        ),
    )

    play_status_bar = ft.Row(
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(
                spacing=6,
                controls=[
                    mode_badge_pill,
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                        bgcolor=SURFACE,
                        border=ft.Border.all(1, BORDER_SUBTLE),
                        border_radius=ft.BorderRadius.all(10),
                        content=target_badge_text,
                    ),
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                        bgcolor=SURFACE,
                        border=ft.Border.all(1, BORDER_SUBTLE),
                        border_radius=ft.BorderRadius.all(10),
                        content=remaining_badge_text,
                    ),
                ],
            ),
            ft.Row(
                spacing=0,
                controls=[
                    timer_toggle_btn,
                    ft.IconButton(
                        icon=ft.Icons.REFRESH,
                        icon_color=TEXT_MUTED,
                        icon_size=20,
                        tooltip="تصفير الجولة والأرواح والمساعدات",
                        on_click=reset_round_state,
                    ),
                ],
            ),
        ],
    )

    play_roster_title = ft.Text("لوحة اللاعبين", size=14, weight=ft.FontWeight.BOLD, color=TEXT_PRIMARY)

    play_view = ft.Column(
        expand=True,
        spacing=9,
        controls=[
            play_status_bar,
            timer_container,
            question_hero_card,
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    play_roster_title,
                    ft.Text("تُحفظ النتائج تلقائياً", size=11, color=TEXT_MUTED),
                ],
            ),
            players_play_column,
            ft.Row(alignment=ft.MainAxisAlignment.CENTER, controls=[reset_pool_btn]),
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
            bet_setup_panel.visible = False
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
        cats = get_available_categories()
        all_opts = [ft.dropdown.Option(c) for c in cats]
        non_all_opts = [ft.dropdown.Option(c) for c in cats if c != "الكل"]

        category_dropdown.options = all_opts
        if category_dropdown.value not in cats:
            category_dropdown.value = "الكل"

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
    # شريط التنقل السفلي (Navigation Bar) مع العرض الكسول للتبويبات
    # =========================================================================
    def on_nav_change(e):
        nonlocal active_tab, setup_dirty, bank_dirty
        idx = e.control.selected_index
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

        safe_update()

    NavDest = getattr(ft, "NavigationBarDestination", getattr(ft, "NavigationDestination", None))
    page.navigation_bar = ft.NavigationBar(
        selected_index=0,
        bgcolor=SURFACE,
        indicator_color="#2E3B59",
        on_change=on_nav_change,
        destinations=[
            NavDest(icon=ft.Icons.SPORTS_ESPORTS, label="اللعب"),
            NavDest(icon=ft.Icons.PEOPLE, label="اللاعبين والجولة"),
            NavDest(icon=ft.Icons.QUIZ, label="بنك الأسئلة"),
        ],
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
