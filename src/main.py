import queue
import re
import threading
import time
from tkinter import font
from urllib.parse import urlparse

import requests
import urllib3

from constants import servers, FONT_NAME
from app_sync import get_server_time
from robust_sync import OffsetEstimator, probe
from ui import initialize_main_window, build_ui, COLORS, TIME_PLACEHOLDER, DATE_PLACEHOLDER
import auto_click_unlock


# SSL 경고 무시
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# app_sync 에서 넘어오는 색 이름 -> 타이머 패널 색
STATUS_COLORS = {
    "black": COLORS["panel_sub"],
    "green": COLORS["ok"],
    "red": COLORS["err"],
    "orange": COLORS["warn"],
}

URL_PATTERN = re.compile(
    r'^(https?:\/\/)?'  # http:// 또는 https://
    r'([a-zA-Z0-9-]+\.)+[a-zA-Z]{2,6}'  # 도메인 이름
    r'(\/.*)?$'  # 경로 (선택 사항)
)


def is_valid_url(url, timeout=3):
    """URL 유효성 검사"""
    if not url:
        return False

    if not URL_PATTERN.match(url):
        print(f"[DEBUG] 잘못된 URL 형식: {url}")
        return False

    try:
        result = requests.head(url, allow_redirects=True, timeout=timeout, verify=False)
        print(f"[DEBUG] Status code: {result.status_code}")
        return True
    except requests.exceptions.RequestException as e:
        print(f"[DEBUG] URL validation error: {e}")
        return False
    except Exception as e:
        print(f"[DEBUG] 예상치 못한 오류 발생: {e}")
        return False


def normalize_url(url):
    url = url.strip()
    if url and not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    return url


class ServerTimerApp:
    def __init__(self):
        self.root = initialize_main_window()
        self.time_offset = None
        self.ui = build_ui(
            self.root,
            servers,
            on_select_server=self.select_server,
            on_apply_url=self.apply_custom_url,
            on_start_sync=self.start_sync,
            on_test=self.server_time_test,
        )
        self.selected_url = None
        self.tick_id = None
        self.syncing = False
        # 동기화 후 주기 재측정 상태
        self.monitor_gen = 0        # 바뀌면 이전 재측정 스레드가 멈춤
        self.sync_result = None     # OffsetEstimator.result()
        self.last_measured = None
        self.status_id = None
        # 서버 시간 테스트용 연결 (매번 새로 연결하지 않도록 재사용)
        self.test_session = requests.Session()
        self.ext = auto_click_unlock.attach(self)  # URL 입력창에 코드를 넣으면 자동 클릭이 열림

        # 작업 스레드 -> 메인 스레드로 UI 갱신을 넘기는 큐
        self.ui_queue = queue.Queue()
        self.root.after(10, self._drain_queue)

    # ---------- 스레드 안전 UI 갱신 ----------
    def post(self, fn, *args, **kwargs):
        self.ui_queue.put((fn, args, kwargs))

    def _drain_queue(self):
        try:
            while True:
                fn, args, kwargs = self.ui_queue.get_nowait()
                fn(*args, **kwargs)
        except queue.Empty:
            pass
        self.root.after(10, self._drain_queue)

    def set_status(self, text, color="black", progress=None):
        self.ui.status_label.config(text=text, fg=STATUS_COLORS.get(color, color))
        if progress is not None:
            done, total = progress
            self.ui.progress.config(maximum=max(total, 1), value=done)

    def report_from_worker(self, text, color="black", progress=None):
        """app_sync 가 작업 스레드에서 호출하는 콜백"""
        self.post(self.set_status, text, color, progress)

    # ---------- 서버 선택 ----------
    def shorten_url_by_pixel(self, url, max_pixels=400):
        """URL을 지정된 픽셀 길이에 맞춰 뒷부분을 없애고 축약"""
        label_font = font.Font(family=FONT_NAME, size=12, weight="bold")
        if label_font.measure(url) <= max_pixels:
            return url
        ellipsis_width = label_font.measure("…")
        while url and label_font.measure(url) + ellipsis_width > max_pixels:
            url = url[:-1]
        return url + "…"

    def select_server(self, server_url):
        self.selected_url = normalize_url(server_url)
        self.ui.url_label.config(text=self.shorten_url_by_pixel(self.selected_url),
                                 foreground=COLORS["text"])
        self.ui.highlight_chip(self.selected_url)
        self.warm_up_connection(self.selected_url)

    def warm_up_connection(self, url):
        """서버 시간 테스트 버튼이 바로 응답하도록 미리 연결해 둠"""
        def run():
            try:
                self.test_session.head(url, allow_redirects=True, timeout=5, verify=False)
            except Exception as e:
                print(f"[DEBUG] 미리 연결 실패: {e}")
        threading.Thread(target=run, daemon=True).start()

    def apply_custom_url(self):
        url = self.ui.url_entry.get().strip()
        if self.ext and self.ext.handle_command(url):
            return
        if not url:
            self.ui.url_label.config(text="서버 URL을 선택하세요", foreground=COLORS["err_dark"])
            return
        self.select_server(url)

    # ---------- 동기화 ----------
    def read_settings(self):
        ui = self.ui
        try:
            attempts = int(ui.requests_entry.get())
            interval = float(ui.monitor_entry.get())
        except ValueError:
            raise ValueError("설정값은 숫자여야 함.")

        if attempts < 5:
            raise ValueError("요청 횟수는 5회 이상이어야 함.")
        if interval < 5:
            raise ValueError("재측정 간격은 5초 이상이어야 함.")
        return attempts, interval

    def start_sync(self):
        if self.syncing:
            return

        # 입력창에 URL만 넣고 적용을 누르지 않은 경우도 처리
        if not self.selected_url and self.ui.url_entry.get().strip():
            self.apply_custom_url()
        if not self.selected_url:
            self.set_status("서버 URL을 선택하세요", "red")
            return

        try:
            settings = self.read_settings()
        except ValueError as e:
            self.set_status(str(e), "red")
            return

        self.stop_ticking()
        self.monitor_gen += 1   # 이전 서버 재측정 중지
        self.sync_result = None
        self.ui.set_warnings([])
        self.syncing = True
        self.ui.set_controls_enabled(False)
        if self.ext:
            self.ext.on_sync_start()
        self.ui.progress.config(maximum=1, value=0)
        self.set_status(f"동기화 중... 0/{settings[0]}")

        threading.Thread(target=self._sync_worker, args=(self.selected_url, settings), daemon=True).start()

    def _sync_worker(self, url, settings):
        attempts, interval = settings
        error = None
        try:
            if not is_valid_url(url):
                error = "유효하지 않은 URL."
                return

            # 만약 도메인만 사용이 가능하다면, Full URL 대신 도메인만 사용
            parsed = urlparse(url)
            domain = f'{parsed.scheme}://{parsed.netloc}'
            if domain != url.rstrip('/') and is_valid_url(domain):
                print(f"[DEBUG] 전체 URL 대신 도메인만 사용 가능: {domain}")
                url = domain

            # 실제 요청과 같은 조건이 되도록 연결을 재사용 (매번 새로 연결하면 그만큼 오프셋이 커져 일찍 도착함)
            session = requests.Session()
            probe(session, url)  # 연결 준비 (측정에 넣지 않음)
            est = OffsetEstimator()
            i = 0
            # 이상한 응답이 보이면 집중 측정이 끝날 때까지 최대 15회 더 측정
            while i < attempts or (est.burst > 0 and i < attempts + 15):
                t0, t1, S, blocked = probe(session, url, est.plan_send(time.time()))
                est.add(t0, t1, S, blocked)
                i += 1
                self.report_from_worker(f"동기화 중... {min(i, attempts)}/{attempts}",
                                        progress=(min(i, attempts), attempts))
            res = est.result()
            if res["offset"] is None:
                error = "동기화가 불가능한 서버입니다."
                return
            gen = self.monitor_gen
            self.post(self._apply_result, gen, res)
            threading.Thread(target=self._monitor_worker, args=(gen, session, url, est, interval),
                             daemon=True).start()
        except Exception as e:
            print(f"[DEBUG] 동기화 중 오류: {e}")
            error = "예상치 못한 오류 발생"
        finally:
            self.post(self._sync_finished, error)

    def _monitor_worker(self, gen, session, url, est, interval):
        """동기화 후 주기적으로 다시 측정해 오프셋을 갱신 (서버 시계 흐름·변경 감지)"""
        last = time.time()
        while gen == self.monitor_gen:
            if est.burst == 0 and time.time() - last < interval:
                time.sleep(0.2)
                continue
            if self.ext and self.ext.quiet_period():
                time.sleep(0.5)  # 예약한 클릭 직전에는 요청을 보내지 않음
                continue
            t0, t1, S, blocked = probe(session, url, est.plan_send(time.time()))
            last = time.time()
            if gen != self.monitor_gen:
                break
            est.add(t0, t1, S, blocked)
            res = est.result()
            if res["offset"] is not None:
                self.post(self._apply_result, gen, res)

    def _apply_result(self, gen, res):
        if gen != self.monitor_gen:
            return
        self.time_offset = res["offset"]
        self.sync_result = res
        self.last_measured = time.time()
        self.ui.set_warnings(res["flags"], res["level"])
        if not self.syncing:
            self.refresh_status()

    def _sync_finished(self, error):
        self.syncing = False
        self.ui.set_controls_enabled(True)
        if self.ext:
            self.ext.on_sync_end()

        if error:
            self.set_status(error, "red")
            return
        if self.sync_result is None:
            return

        self.ui.progress.config(maximum=1, value=1)
        self.ui.date_label.config(fg=COLORS["panel_sub"])
        self.refresh_status()
        self.tick()

    def refresh_status(self):
        """'동기화 완료 · 오차 ±6ms · 3초 전 재측정' 을 1초마다 갱신"""
        if self.status_id is not None:
            self.root.after_cancel(self.status_id)
            self.status_id = None
        res = self.sync_result
        if res is None or self.syncing:
            return
        color = {"ok": "green", "warn": "orange", "bad": "red"}[res["level"]]
        ago = int(time.time() - self.last_measured)
        text = f"동기화 완료 · 오차 ±{res['err_ms']:.0f}ms"
        text += " · 방금 재측정" if ago < 2 else f" · {ago}초 전 재측정"
        self.set_status(text, color)
        self.ui.time_label.config(fg=STATUS_COLORS[color])
        self.status_id = self.root.after(1000, self.refresh_status)

    # ---------- 타이머 표시 ----------
    def tick(self):
        now = time.time() + self.time_offset
        lt = time.localtime(now)
        ms = int((now % 1) * 1000)
        self.ui.date_label.config(text=time.strftime("%Y.%m.%d", lt))
        self.ui.time_label.config(text=time.strftime("%H:%M:%S", lt) + f".{ms:03d}")
        self.tick_id = self.root.after(4, self.tick)

    def stop_ticking(self):
        if self.status_id is not None:
            self.root.after_cancel(self.status_id)
            self.status_id = None
        if self.tick_id is not None:
            self.root.after_cancel(self.tick_id)
            self.tick_id = None
        self.ui.time_label.config(text=TIME_PLACEHOLDER, fg=COLORS["panel_dim"])
        self.ui.date_label.config(text=DATE_PLACEHOLDER, fg=COLORS["panel_dim"])

    # ---------- 서버 시간 테스트 ----------
    def server_time_test(self):
        url = self.selected_url or normalize_url(self.ui.url_entry.get())
        label = self.ui.test_result_label
        if not url:
            label.config(text="URL을 선택하세요", foreground=COLORS["err_dark"])
            return

        # 연타로 요청이 몰리지 않도록 잠깐 비활성화
        self.ui.test_button.state(["disabled"])
        self.root.after(800, lambda: self.syncing or self.ui.test_button.state(["!disabled"]))

        def fetch():
            try:
                server_time = get_server_time(url, self.test_session)
                text = time.strftime('%H:%M:%S', time.localtime(server_time)) + ".XXX"
                self.post(label.config, text=text, foreground=COLORS["text"])
            except Exception as e:
                print(f"[DEBUG] 서버 시간 테스트 오류: {e}")
                self.post(label.config, text="오류 발생", foreground=COLORS["err_dark"])

        threading.Thread(target=fetch, daemon=True).start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    ServerTimerApp().run()
