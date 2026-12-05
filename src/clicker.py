# src/clicker.py
"""외부 라이브러리 없이(ctypes) 마우스 위치 조회/클릭 + 정밀 대기"""
import ctypes
import platform
import time

SYSTEM = platform.system()


# ---------------------------------------------------------------- Windows
if SYSTEM == "Windows":
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _winmm = ctypes.windll.winmm

    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004

    def get_cursor_pos():
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _move(x, y):
        _user32.SetCursorPos(int(x), int(y))

    def _click_here():
        _user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        _user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def _high_res_timer(enable):
        # 기본 sleep 해상도(~15ms)를 1ms로 낮춤
        (_winmm.timeBeginPeriod if enable else _winmm.timeEndPeriod)(1)

# ---------------------------------------------------------------- macOS
elif SYSTEM == "Darwin":
    class _CGPoint(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    _cg = ctypes.cdll.LoadLibrary(
        "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    _cg.CGEventCreate.restype = ctypes.c_void_p
    _cg.CGEventCreate.argtypes = [ctypes.c_void_p]
    _cg.CGEventGetLocation.restype = _CGPoint
    _cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
    _cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
    _cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, _CGPoint, ctypes.c_uint32]
    _cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    _cg.CFRelease.argtypes = [ctypes.c_void_p]

    _LEFT_DOWN, _LEFT_UP, _MOVED = 1, 2, 5

    def get_cursor_pos():
        ev = _cg.CGEventCreate(None)
        p = _cg.CGEventGetLocation(ev)
        _cg.CFRelease(ev)
        return int(p.x), int(p.y)

    def _post(kind, x, y):
        ev = _cg.CGEventCreateMouseEvent(None, kind, _CGPoint(x, y), 0)
        _cg.CGEventPost(0, ev)
        _cg.CFRelease(ev)

    def _move(x, y):
        _post(_MOVED, x, y)

    def _click_here():
        x, y = get_cursor_pos()
        _post(_LEFT_DOWN, x, y)
        _post(_LEFT_UP, x, y)

    def _high_res_timer(enable):
        pass

# ---------------------------------------------------------------- 기타
else:
    def get_cursor_pos():
        raise RuntimeError("이 OS에서는 자동 클릭을 지원하지 않습니다.")

    def _move(x, y):
        get_cursor_pos()

    def _click_here():
        get_cursor_pos()

    def _high_res_timer(enable):
        pass


SUPPORTED = SYSTEM in ("Windows", "Darwin")


def click(pos=None):
    """pos가 있으면 그 위치로 이동 후, 없으면 현재 위치에서 좌클릭"""
    if pos is not None:
        _move(*pos)
    _click_here()


def wait_until(local_target, cancel_event):
    """로컬 epoch 시각(local_target)까지 대기. 취소되면 False.
    멀리서는 sleep, 마지막 30ms는 busy-wait으로 ms 단위 정밀도 확보."""
    _high_res_timer(True)
    try:
        while True:
            if cancel_event.is_set():
                return False
            remaining = local_target - time.time()
            if remaining <= 0:
                return True
            if remaining > 0.05:
                time.sleep(min(remaining - 0.03, 0.05))
            # 30ms 이내: spin
    finally:
        _high_res_timer(False)
