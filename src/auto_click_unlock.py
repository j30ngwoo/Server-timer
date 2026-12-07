# src/auto_click_unlock.py
# 숨김 기능: 자동 클릭
# URL 입력창에 UNLOCK_CODE 를 입력하고 Enter 하면 자동 클릭 카드가 열리고, 다시 입력하면 닫힘.
import time

from auto_click_ui import AutoClickPanel

UNLOCK_CODE = "0328"


class AutoClickUnlock:
    def __init__(self, app):
        self.app = app
        self.panel = None

    def handle_command(self, text):
        """명령이면 처리하고 True (URL로 쓰지 않음)"""
        if text.strip() != UNLOCK_CODE:
            return False
        self.app.ui.url_entry.delete(0, "end")
        if self.panel is None:
            self.panel = AutoClickPanel(self.app.ui.extra_slot, lambda: self.app.time_offset, self.app.post)
            if self.app.syncing:
                self.panel.set_enabled(False)
        elif self.panel.outer.winfo_ismapped():
            self.panel.cancel()
            self.panel.outer.pack_forget()
            # 내용물이 없어진 프레임은 크기를 유지하므로 높이를 다시 계산하게 함
            self.app.ui.extra_slot.config(height=1)
        else:
            self.panel.outer.pack(fill="x", pady=(12, 0))
        return True

    def on_sync_start(self):
        if self.panel:
            # 다시 동기화하면 오프셋이 바뀌므로 진행 중인 예약은 취소
            self.panel.cancel("다시 동기화하여 자동 클릭 예약을 취소했습니다.")
            self.panel.set_enabled(False)

    def quiet_period(self):
        """예약한 클릭이 15초 안에 있으면 True → 그동안 주기 재측정 요청을 쉼"""
        p = self.panel
        if not (p and p.active and p.target_server and self.app.time_offset is not None):
            return False
        return p.target_server - (time.time() + self.app.time_offset) < 15

    def on_sync_end(self):
        if self.panel:
            self.panel.set_enabled(True)


def attach(app):
    return AutoClickUnlock(app)
