# src/auto_click_ui.py
"""동기화된 서버 시각에 맞춰 마우스를 자동 클릭하는 카드"""
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk

import clicker
from constants import FONT_NAME, MONO_FONT_NAME
from ui import COLORS as C, _card


def _configure_styles(root):
    style = ttk.Style(root)
    for name in ("Card.TRadiobutton", "Card.TCheckbutton"):
        style.configure(name, background=C["card"], foreground=C["text"], font=(FONT_NAME, 10),
                        indicatorbackground=C["card"], focusthickness=0)
        style.map(name, background=[("active", C["card"])],
                  indicatorbackground=[("selected", C["accent"]), ("active", C["chip"])])
    style.configure("Card.TSpinbox", fieldbackground=C["card"], foreground=C["text"],
                    bordercolor=C["border"], lightcolor=C["border"], darkcolor=C["border"],
                    arrowcolor=C["muted"], background=C["chip"], padding=(4, 3))
    style.map("Card.TSpinbox", bordercolor=[("focus", C["accent"])], lightcolor=[("focus", C["accent"])])
    style.configure("SmallChip.TButton", background=C["chip"], foreground=C["text"],
                    font=(FONT_NAME, 9, "bold"), padding=(6, 3), focusthickness=0, relief="flat",
                    bordercolor=C["chip"], lightcolor=C["chip"], darkcolor=C["chip"])
    style.map("SmallChip.TButton",
              background=[("disabled", C["chip"]), ("active", C["chip_hover"])],
              bordercolor=[("active", C["chip_hover"])],
              lightcolor=[("active", C["chip_hover"])],
              darkcolor=[("active", C["chip_hover"])],
              foreground=[("disabled", C["muted"])])


class AutoClickPanel:
    """get_offset(): 동기화된 offset(서버 - 로컬, 초) 또는 None
    post(fn, *args): 작업 스레드에서 메인 스레드로 UI 갱신을 넘기는 함수"""

    def __init__(self, parent, get_offset, post):
        self.root = parent.winfo_toplevel()
        self.get_offset = get_offset
        self.post = post
        self.cancel_event = threading.Event()
        self.worker = None
        self.fixed_pos = None
        self.target_server = None  # 목표 서버 epoch
        self._tick_id = None

        self.time_var = tk.StringVar(value=self._fmt(self._next_minute()))
        self.mode_var = tk.StringVar(value="current")
        self.adjust_var = tk.StringVar(value="0")
        self.count_var = tk.StringVar(value="1")
        self.interval_var = tk.StringVar(value="100")
        self.topmost_var = tk.BooleanVar(value=False)

        _configure_styles(self.root)
        self._build(parent)
        self.root.bind("<Escape>", lambda e: self.cancel())

        if not clicker.SUPPORTED:
            self._set_status("이 OS에서는 자동 클릭을 지원하지 않습니다.", C["err_dark"])
            self.start_btn.state(["disabled"])

    # ------------------------------------------------------------- UI 구성
    def _build(self, parent):
        outer, card = _card(parent, "자동 클릭")
        outer.pack(fill="x", pady=(12, 0))
        self.outer = outer

        def row_label(text, r):
            ttk.Label(body, text=text, style="Card.TLabel").grid(row=r, column=0, sticky="w", pady=4)

        body = ttk.Frame(card, style="Card.TFrame")
        body.pack(fill="x")
        body.grid_columnconfigure(1, weight=1)

        # 1) 목표 시각
        row_label("시각", 0)
        trow = ttk.Frame(body, style="Card.TFrame")
        trow.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        self.time_entry = ttk.Entry(trow, textvariable=self.time_var, width=9, justify="center",
                                    font=(MONO_FONT_NAME, 11, "bold"))
        self.time_entry.pack(side="left")
        self.quick_btns = []
        for text, cmd in (("+1분", lambda: self._shift(60)),
                          ("다음 정시", lambda: self.time_var.set(self._fmt(self._next_hour()))),
                          ("다음 분", lambda: self.time_var.set(self._fmt(self._next_minute())))):
            b = ttk.Button(trow, text=text, style="SmallChip.TButton", cursor="hand2", command=cmd)
            b.pack(side="right", padx=(3, 0))
            self.quick_btns.append(b)

        # 2) 클릭 위치
        row_label("위치", 1)
        prow = ttk.Frame(body, style="Card.TFrame")
        prow.grid(row=1, column=1, sticky="ew", padx=(12, 0))
        ttk.Radiobutton(prow, text="현재 마우스", value="current", variable=self.mode_var,
                        style="Card.TRadiobutton").pack(side="left")
        ttk.Radiobutton(prow, text="지정 좌표", value="fixed", variable=self.mode_var,
                        style="Card.TRadiobutton").pack(side="left", padx=(8, 0))
        self.pick_btn = ttk.Button(prow, text="좌표 지정", style="SmallChip.TButton", cursor="hand2",
                                   command=self._pick_position)
        self.pick_btn.pack(side="right")
        # 글자 수가 바뀌어도 줄 너비가 변하지 않도록 고정 폭
        self.pos_label = ttk.Label(prow, text="", style="CardMuted.TLabel", width=12, anchor="e")
        self.pos_label.pack(side="right", padx=(0, 4))

        # 3) 세부 옵션
        row_label("옵션", 2)
        orow = ttk.Frame(body, style="Card.TFrame")
        orow.grid(row=2, column=1, sticky="ew", padx=(12, 0))
        for i, (label, var, lo, hi, step, w, unit) in enumerate((
                ("보정", self.adjust_var, -500, 500, 10, 5, "ms"),
                ("횟수", self.count_var, 1, 50, 1, 3, "회"),
                ("간격", self.interval_var, 10, 2000, 10, 5, "ms"))):
            ttk.Label(orow, text=label, style="CardMuted.TLabel").pack(side="left", padx=(0 if i == 0 else 10, 3))
            ttk.Spinbox(orow, from_=lo, to=hi, increment=step, width=w, textvariable=var, justify="right",
                        style="Card.TSpinbox", font=(MONO_FONT_NAME, 10)).pack(side="left")
            ttk.Label(orow, text=unit, style="CardMuted.TLabel").pack(side="left", padx=(3, 0))

        # 4) 실행
        run = ttk.Frame(card, style="Card.TFrame")
        run.pack(fill="x", pady=(10, 0))
        self.start_btn = ttk.Button(run, text="자동 클릭 예약", style="Primary.TButton", cursor="hand2",
                                    command=self.toggle)
        self.start_btn.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(run, text="최상단에 창 고정", variable=self.topmost_var, style="Card.TCheckbutton",
                        takefocus=False,
                        command=lambda: self.root.attributes("-topmost", self.topmost_var.get()))\
            .pack(side="left", padx=(12, 0))

        self.status = ttk.Label(card, style="CardMuted.TLabel",
                                text="예약 후 누를 버튼 위에 마우스를 올려두세요. (Esc: 취소)")
        # 문구 길이가 창 너비를 바꾸지 않도록: 너비 요구를 최소로 두고 카드 폭에 맞춰 줄바꿈
        self.status.config(width=1)
        self.status.pack(fill="x", pady=(8, 0))
        self.status.bind("<Configure>", lambda e: self.status.config(wraplength=max(e.width, 50)))

    # ------------------------------------------------------------- 시각 도우미
    def _server_now(self):
        offset = self.get_offset()
        return datetime.fromtimestamp(time.time() + (offset or 0))

    def _next_minute(self):
        return self._server_now().replace(second=0, microsecond=0) + timedelta(minutes=1)

    def _next_hour(self):
        return self._server_now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    @staticmethod
    def _fmt(dt):
        return dt.strftime("%H:%M:%S")

    def _shift(self, seconds):
        try:
            dt = self._parse_target()
        except ValueError:
            dt = self._next_minute()
        self.time_var.set(self._fmt(dt + timedelta(seconds=seconds)))

    def _parse_target(self):
        """'HH:MM:SS' / 'HH:MM:SS.mmm' / 'HH:MM' → 다음에 오는 해당 시각(datetime)"""
        text = self.time_var.get().strip()
        for pattern in ("%H:%M:%S.%f", "%H:%M:%S", "%H:%M"):
            try:
                t = datetime.strptime(text, pattern).time()
                break
            except ValueError:
                continue
        else:
            raise ValueError("목표 시각은 HH:MM:SS 형식으로 입력하세요.")
        now = self._server_now()
        target = datetime.combine(now.date(), t)
        if target <= now:
            target += timedelta(days=1)  # 이미 지났으면 내일
        return target

    # ------------------------------------------------------------- 좌표 지정
    def _pick_position(self):
        self.pick_btn.state(["disabled"])

        def countdown(n):
            if n > 0:
                self.pos_label.config(text=f"{n}초 뒤 저장…", foreground=C["accent"])
                self.root.after(1000, countdown, n - 1)
                return
            self.fixed_pos = clicker.get_cursor_pos()
            self.mode_var.set("fixed")
            self.pos_label.config(text=f"({self.fixed_pos[0]}, {self.fixed_pos[1]})", foreground=C["text"])
            self.pick_btn.state(["!disabled"])

        countdown(3)

    # ------------------------------------------------------------- 예약/취소
    @property
    def active(self):
        return self.worker is not None and self.worker.is_alive()

    def toggle(self):
        self.cancel() if self.active else self.start()

    def start(self):
        offset = self.get_offset()
        if offset is None:
            return self._set_status("먼저 서버 시간 동기화를 완료하세요.", C["err_dark"])
        try:
            target = self._parse_target()
        except ValueError as e:
            return self._set_status(str(e), C["err_dark"])
        try:
            adjust_ms = float(self.adjust_var.get())
            count = int(self.count_var.get())
            interval = float(self.interval_var.get()) / 1000
        except ValueError:
            return self._set_status("옵션에 숫자가 아닌 값이 있습니다.", C["err_dark"])
        if not 1 <= count <= 50:
            return self._set_status("클릭 횟수는 1~50회입니다.", C["err_dark"])
        if interval < 0.01:
            return self._set_status("클릭 간격은 10ms 이상이어야 합니다.", C["err_dark"])

        pos = None
        if self.mode_var.get() == "fixed":
            if self.fixed_pos is None:
                return self._set_status("'좌표 지정'으로 클릭할 위치를 먼저 저장하세요.", C["err_dark"])
            pos = self.fixed_pos

        self.target_server = target.timestamp() + adjust_ms / 1000
        self.cancel_event.clear()
        self.worker = threading.Thread(target=self._run, args=(offset, pos, count, interval), daemon=True)
        self.worker.start()
        self.start_btn.config(text="예약 취소  (Esc)")
        self._tick()

    def cancel(self, reason="예약을 취소했습니다."):
        if self.active:
            self.cancel_event.set()
            self._finish(reason, C["muted"])

    def _run(self, offset, pos, count, interval):
        # 클릭 10초 전까지는 주기 재측정으로 갱신되는 오프셋을 따라가고, 그 뒤로는 고정
        while not self.cancel_event.is_set():
            offset = self.get_offset() or offset
            if self.target_server - (time.time() + offset) <= 10:
                break
            time.sleep(0.2)
        local_target = self.target_server - offset
        if not clicker.wait_until(local_target, self.cancel_event):
            return
        fired = []
        try:
            for i in range(count):
                if i and not clicker.wait_until(local_target + i * interval, self.cancel_event):
                    break
                fired.append(time.time() + offset)
                clicker.click(pos)
        except Exception as e:
            return self.post(self._finish, f"클릭 실패: {e}", C["err_dark"])
        first = datetime.fromtimestamp(fired[0]).strftime("%H:%M:%S.%f")[:-3]
        more = f" 외 {len(fired) - 1}회" if len(fired) > 1 else ""
        self.post(self._finish, f"✓ 클릭 완료 · 서버 시각 {first}{more}", C["ok_dark"])

    # ------------------------------------------------------------- 상태 표시
    def _tick(self):
        offset = self.get_offset()
        if self.target_server is None or offset is None:
            return
        remain = self.target_server - (time.time() + offset)
        if remain > 0:
            h, rem = divmod(remain, 3600)
            m, s = divmod(rem, 60)
            when = datetime.fromtimestamp(self.target_server).strftime("%H:%M:%S.%f")[:-3]
            self._set_status(f"⏱ {when} 클릭 예정 · 남은 시간 {int(h):02d}:{int(m):02d}:{s:06.3f}", C["accent"])
            self._tick_id = self.root.after(30, self._tick)

    def _finish(self, msg, color):
        if self._tick_id:
            self.root.after_cancel(self._tick_id)
            self._tick_id = None
        self.target_server = None
        self.start_btn.config(text="자동 클릭 예약")
        self._set_status(msg, color)

    def _set_status(self, text, color):
        self.status.config(text=text, foreground=color)

    def set_enabled(self, enabled):
        state = ["!disabled"] if enabled else ["disabled"]
        for w in (self.start_btn, self.time_entry, *self.quick_btns):
            w.state(state)
