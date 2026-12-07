import webbrowser
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from constants import (
    SYNC_ATTEMPTS,
    MONITOR_INTERVAL,
    FONT_NAME,
    MONO_FONT_NAME,
)

# ===== 색상 =====
COLORS = {
    "bg": "#f4f5f7",
    "card": "#ffffff",
    "border": "#e2e5e9",
    "text": "#1f2328",
    "muted": "#6b7280",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "accent_soft": "#eaf0fe",
    "accent_disabled": "#a9c0f5",
    "chip": "#f2f4f7",
    "chip_hover": "#e6e9ee",
    # 타이머 패널 (어두운 배경)
    "panel": "#111827",
    "panel_sub": "#9ca3af",
    "panel_text": "#f9fafb",
    "panel_dim": "#4b5563",
    "panel_trough": "#1f2937",
    "ok": "#4ade80",
    "err": "#f87171",
    "warn": "#fbbf24",
    # 밝은 배경 위 상태색
    "ok_dark": "#15803d",
    "err_dark": "#dc2626",
}
C = COLORS

GITHUB_URL = "https://github.com/j30ngwoo"
TIME_PLACEHOLDER = "00:00:00.000"
DATE_PLACEHOLDER = "0000.00.00"


def _font(size, weight="normal"):
    return (FONT_NAME, size, weight)


def _mono(size, weight="normal"):
    return (MONO_FONT_NAME, size, weight)


def initialize_main_window():
    """메인 창을 생성하고 스타일을 적용하는 함수"""
    # Windows 고해상도(배율) 화면에서 글자가 흐릿하게 보이지 않도록 설정
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.title("Server Time Sync")
    root.configure(bg=C["bg"])
    root.resizable(False, False)

    style = ttk.Style(root)
    style.theme_use("clam")  # 색상 지정이 가능한 테마 (Windows/macOS 공통)

    style.configure(".", font=_font(10), background=C["bg"], foreground=C["text"])
    style.configure("TFrame", background=C["bg"])
    style.configure("Card.TFrame", background=C["card"])

    style.configure("TLabel", background=C["bg"], foreground=C["text"])
    style.configure("Title.TLabel", font=_font(17, "bold"))
    style.configure("Subtitle.TLabel", foreground=C["muted"])
    style.configure("Card.TLabel", background=C["card"])
    style.configure("CardMuted.TLabel", background=C["card"], foreground=C["muted"], font=_font(9))
    style.configure("Section.TLabel", background=C["card"], foreground=C["muted"], font=_font(9, "bold"))
    style.configure("URL.TLabel", background=C["card"], font=_font(12, "bold"))
    style.configure("Result.TLabel", background=C["card"], font=_mono(15, "bold"))
    style.configure("Footer.TLabel", foreground=C["muted"], font=_font(9))
    style.configure("Link.TLabel", foreground=C["accent"], font=_font(9, "bold"))

    # 서버 선택 칩
    chip = dict(bordercolor=C["chip"], lightcolor=C["chip"], darkcolor=C["chip"])
    style.configure("Chip.TButton", background=C["chip"], foreground=C["text"],
                    font=_font(10, "bold"), padding=(6, 7), focusthickness=0, relief="flat", **chip)
    style.map("Chip.TButton",
              background=[("disabled", C["chip"]), ("active", C["chip_hover"])],
              bordercolor=[("active", C["chip_hover"])],
              lightcolor=[("active", C["chip_hover"])],
              darkcolor=[("active", C["chip_hover"])],
              foreground=[("disabled", C["muted"])])
    style.configure("ChipSelected.TButton", background=C["accent_soft"], foreground=C["accent"],
                    font=_font(10, "bold"), padding=(6, 7), focusthickness=0, relief="flat",
                    bordercolor=C["accent_soft"], lightcolor=C["accent_soft"], darkcolor=C["accent_soft"])
    style.map("ChipSelected.TButton", background=[("active", C["accent_soft"])])

    # 주요 버튼
    style.configure("Primary.TButton", background=C["accent"], foreground="#ffffff",
                    font=_font(11, "bold"), padding=(12, 10), focusthickness=0, relief="flat",
                    bordercolor=C["accent"], lightcolor=C["accent"], darkcolor=C["accent"])
    style.map("Primary.TButton",
              background=[("disabled", C["accent_disabled"]), ("active", C["accent_hover"])],
              bordercolor=[("disabled", C["accent_disabled"]), ("active", C["accent_hover"])],
              lightcolor=[("disabled", C["accent_disabled"]), ("active", C["accent_hover"])],
              darkcolor=[("disabled", C["accent_disabled"]), ("active", C["accent_hover"])],
              foreground=[("disabled", "#ffffff")])

    # 보조 버튼
    style.configure("Secondary.TButton", background=C["chip"], foreground=C["text"],
                    font=_font(10, "bold"), padding=(12, 6), focusthickness=0, relief="flat", **chip)
    style.map("Secondary.TButton",
              background=[("disabled", C["chip"]), ("active", C["chip_hover"])],
              bordercolor=[("active", C["chip_hover"])],
              lightcolor=[("active", C["chip_hover"])],
              darkcolor=[("active", C["chip_hover"])],
              foreground=[("disabled", C["muted"])])

    # 입력창
    style.configure("TEntry", fieldbackground=C["card"], foreground=C["text"], padding=(6, 5),
                    bordercolor=C["border"], lightcolor=C["border"], darkcolor=C["border"],
                    insertcolor=C["text"])
    style.map("TEntry",
              bordercolor=[("focus", C["accent"])],
              lightcolor=[("focus", C["accent"])],
              fieldbackground=[("disabled", C["bg"])],
              foreground=[("disabled", C["muted"])])

    # 진행 막대
    style.configure("Sync.Horizontal.TProgressbar", troughcolor=C["panel_trough"], background=C["ok"],
                    bordercolor=C["panel"], lightcolor=C["ok"], darkcolor=C["ok"], thickness=4)

    return root


def _card(parent, title=None):
    """테두리가 있는 흰색 카드를 만들어 (바깥 프레임, 안쪽 프레임)을 리턴"""
    outer = tk.Frame(parent, bg=C["card"], highlightbackground=C["border"],
                     highlightcolor=C["border"], highlightthickness=1, bd=0)
    inner = ttk.Frame(outer, style="Card.TFrame", padding=(16, 12, 16, 14))
    inner.pack(fill="both", expand=True)
    if title:
        ttk.Label(inner, text=title, style="Section.TLabel").pack(anchor="w", pady=(0, 8))
    return outer, inner


def _build_header(parent):
    header = ttk.Frame(parent)
    header.pack(fill="x", pady=(0, 14))
    ttk.Label(header, text="Server Time Sync", style="Title.TLabel").pack(anchor="w")
    ttk.Label(header, text="서버와의 오차를 측정하여, 서버에 요청이 도달하는 시간을 표시해주는 타이머",
              style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))


def _build_server_card(parent, servers, on_select_server, on_apply_url):
    outer, card = _card(parent, "서버 URL")
    outer.pack(fill="x")

    url_label = ttk.Label(card, text="서버 URL을 선택하세요", style="URL.TLabel",
                          foreground=C["muted"])
    url_label.pack(anchor="w", pady=(0, 10))

    grid = ttk.Frame(card, style="Card.TFrame")
    grid.pack(fill="x")
    chips = {}
    cols = 3
    for i, (name, url) in enumerate(sorted(servers.items())):
        btn = ttk.Button(grid, text=name, style="Chip.TButton", cursor="hand2",
                         command=lambda u=url: on_select_server(u))
        btn.grid(row=i // cols, column=i % cols, sticky="ew",
                 padx=(0 if i % cols == 0 else 6, 0), pady=(0, 6))
        chips[url] = btn
    for c in range(cols):
        grid.grid_columnconfigure(c, weight=1, uniform="chip")

    entry_row = ttk.Frame(card, style="Card.TFrame")
    entry_row.pack(fill="x", pady=(4, 0))
    url_entry = ttk.Entry(entry_row, font=_font(10))
    url_entry.pack(side="left", fill="x", expand=True)
    url_entry.bind("<Return>", lambda e: on_apply_url())
    apply_button = ttk.Button(entry_row, text="URL 직접 입력", style="Secondary.TButton",
                              cursor="hand2", command=on_apply_url)
    apply_button.pack(side="left", padx=(6, 0))

    return url_label, chips, url_entry, apply_button


def _build_settings_card(parent):
    outer, card = _card(parent)
    outer.pack(fill="x", pady=(10, 0))

    header = ttk.Frame(card, style="Card.TFrame", cursor="hand2")
    header.pack(fill="x")
    title = ttk.Label(header, text="설정값", style="Section.TLabel", cursor="hand2")
    title.pack(side="left")
    arrow = ttk.Label(header, text="펼치기 ▾", style="CardMuted.TLabel", cursor="hand2")
    arrow.pack(side="right")

    body = ttk.Frame(card, style="Card.TFrame")
    fields = [
        ("동기화당 요청 횟수", SYNC_ATTEMPTS, "회"),
        ("서버 시간 확인 간격", MONITOR_INTERVAL, "초"),
    ]
    entries = []
    for r, (label, default, unit) in enumerate(fields):
        ttk.Label(body, text=label, style="Card.TLabel").grid(row=r, column=0, sticky="w", pady=3)
        e = ttk.Entry(body, width=9, justify="right", font=_mono(10))
        e.insert(0, default)
        e.grid(row=r, column=1, sticky="e", pady=3)
        ttk.Label(body, text=unit, style="CardMuted.TLabel", width=2).grid(row=r, column=2, sticky="w", padx=(6, 0))
        entries.append(e)
    body.grid_columnconfigure(0, weight=1)
    ttk.Label(body, text="수정하지 않으셔도 됩니다.", style="CardMuted.TLabel").grid(
        row=len(fields), column=0, columnspan=3, sticky="w", pady=(6, 0))

    state = {"open": False}

    def toggle(_event=None):
        state["open"] = not state["open"]
        if state["open"]:
            body.pack(fill="x", pady=(10, 0))
            arrow.config(text="접기 ▴")
        else:
            body.pack_forget()
            arrow.config(text="펼치기 ▾")

    for w in (header, title, arrow):
        w.bind("<Button-1>", toggle)

    return entries


def _build_timer_panel(parent):
    panel = tk.Frame(parent, bg=C["panel"], bd=0)
    panel.pack(fill="x", pady=(12, 0))
    inner = tk.Frame(panel, bg=C["panel"])
    inner.pack(fill="x", padx=18, pady=(14, 16))

    status_label = tk.Label(inner, text="동기화 타이머", bg=C["panel"], fg=C["panel_sub"],
                            font=_font(10, "bold"), anchor="w")
    status_label.pack(fill="x")

    date_label = tk.Label(inner, text=DATE_PLACEHOLDER, bg=C["panel"], fg=C["panel_dim"],
                          font=_mono(11), anchor="center")
    date_label.pack(fill="x", pady=(10, 0))

    time_label = tk.Label(inner, text=TIME_PLACEHOLDER, bg=C["panel"], fg=C["panel_dim"],
                          font=_mono(34, "bold"), anchor="center")
    time_label.pack(fill="x")

    progress = ttk.Progressbar(inner, style="Sync.Horizontal.TProgressbar", mode="determinate",
                               maximum=1, value=0)
    progress.pack(fill="x", pady=(10, 0))

    # 서버 특징 경고 (시계 여러 대, 시계 흐름 등). 비어 있으면 숨김
    # width=1 + 줄바꿈 폭을 패널 폭에 맞춰서, 긴 문장이 창 폭을 넓히지 않게 함
    warn_label = tk.Label(inner, text="", bg=C["panel"], fg=C["warn"], font=_font(9),
                          anchor="w", justify="left", width=1)
    inner.bind("<Configure>", lambda e: warn_label.config(wraplength=max(e.width - 4, 100)), add="+")

    return status_label, date_label, time_label, progress, warn_label


def _build_test_card(parent, on_test):
    outer, card = _card(parent, "현재 서버 시간 테스트")
    outer.pack(fill="x", pady=(12, 0))

    row = ttk.Frame(card, style="Card.TFrame")
    row.pack(fill="x")
    test_button = ttk.Button(row, text="현재 서버 시간 ▶", style="Secondary.TButton",
                             cursor="hand2", command=on_test)
    test_button.pack(side="left")
    test_result_label = ttk.Label(row, text="--:--:--.XXX", style="Result.TLabel", foreground=C["muted"])
    test_result_label.pack(side="right")

    ttk.Label(card, text="클릭 시마다 서버로 요청이 전송되므로, 너무 많이 누르지 마세요.",
              style="CardMuted.TLabel").pack(anchor="w", pady=(8, 0))
    return test_button, test_result_label


def _build_footer(parent):
    footer = ttk.Frame(parent)
    footer.pack(fill="x", pady=(12, 0))
    link = ttk.Label(footer, text="by J30ngwoo", style="Link.TLabel", cursor="hand2")
    link.pack(side="right")
    link.bind("<Button-1>", lambda e: webbrowser.open_new(GITHUB_URL))
    link.bind("<Enter>", lambda e: link.config(foreground=C["accent_hover"], font=_font(9, "bold underline")))
    link.bind("<Leave>", lambda e: link.config(foreground=C["accent"], font=_font(9, "bold")))


def build_ui(root, servers, on_select_server, on_apply_url, on_start_sync, on_test):
    """전체 화면을 구성하고 위젯들을 담은 객체를 리턴"""
    container = ttk.Frame(root, padding=(20, 18, 20, 14))
    container.pack(fill="both", expand=True)

    _build_header(container)
    url_label, chips, url_entry, apply_button = _build_server_card(
        container, servers, on_select_server, on_apply_url)
    requests_entry, monitor_entry = _build_settings_card(container)

    start_button = ttk.Button(container, text="서버 시간 동기화 시작", style="Primary.TButton",
                              cursor="hand2", command=on_start_sync)
    start_button.pack(fill="x", pady=(12, 0))

    status_label, date_label, time_label, progress, warn_label = _build_timer_panel(container)
    extra_slot = ttk.Frame(container)  # 추가 카드를 붙일 빈 자리
    extra_slot.pack(fill="x")
    test_button, test_result_label = _build_test_card(container, on_test)
    _build_footer(container)

    ui = SimpleNamespace(
        url_label=url_label,
        chips=chips,
        url_entry=url_entry,
        apply_button=apply_button,
        requests_entry=requests_entry,
        monitor_entry=monitor_entry,
        start_button=start_button,
        status_label=status_label,
        date_label=date_label,
        time_label=time_label,
        progress=progress,
        test_button=test_button,
        test_result_label=test_result_label,
        extra_slot=extra_slot,
    )

    def highlight_chip(selected_url):
        for url, btn in chips.items():
            btn.config(style="ChipSelected.TButton" if url == selected_url else "Chip.TButton")

    def set_controls_enabled(enabled):
        state = ["!disabled"] if enabled else ["disabled"]
        widgets = [*chips.values(), url_entry, apply_button, start_button, test_button,
                   requests_entry, monitor_entry]
        for w in widgets:
            w.state(state)

    def set_warnings(flags, level="warn"):
        text = "\n".join(f"⚠ {f}" for f in flags)
        if text == warn_label.cget("text"):
            return  # 같은 내용이면 다시 그리지 않음 (창 크기 깜빡임 방지)
        warn_label.config(text=text, fg=C["err"] if level == "bad" else C["warn"])
        if text and not warn_label.winfo_ismapped():
            warn_label.pack(fill="x", pady=(8, 0))
        elif not text and warn_label.winfo_ismapped():
            warn_label.pack_forget()

    ui.highlight_chip = highlight_chip
    ui.set_controls_enabled = set_controls_enabled
    ui.set_warnings = set_warnings
    return ui
