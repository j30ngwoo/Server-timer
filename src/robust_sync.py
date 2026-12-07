# src/robust_sync.py
# 서버 시간 오프셋 추정기
#
# 요청 1회 = (t0 보낸 시각, t1 받은 시각, S 응답 Date 헤더의 초)
# 서버가 시각을 찍은 순간은 t0~t1 사이이고, 그때 서버 시각은 S 이상 S+1 미만이므로
# 실제 오프셋(서버 - PC)은 (S - t1, S + 1 - t0) 구간 안에 있다.
#
# 여러 구간을 단순히 교집합하지 않고 '가장 많은 구간이 동의하는 지점'을 찾는다 (NTP 의 Marzullo 방식).
# 틀린 응답이 섞여도 결과가 끌려가지 않고, 동의하지 않는 구간들끼리 다시 찾으면 다른 시계가 드러난다.
#
# 방어하는 상황
#  - Date 없음 / 1초 넘는 응답          → 버림, 비율이 높으면 경고
#  - 시각을 1ms 안쪽으로 늦게 찍는 서버  → 허용오차 TOL 로 흡수
#  - 시계가 여러 대 (로드밸런서)         → 시계별로 나누고, 일찍 도착하지 않도록 가장 늦은 시계에 맞춤
#  - 캐시된 응답 (Date 가 안 바뀜)      → 같은 초를 3초 넘게 돌려주면 버림
#  - 측정 도중 시계가 바뀜               → 옛 측정을 버리고 새 시계로 다시 맞춤
#  - 서버 시계가 계속 흘러감 (드리프트)  → 기울기를 찾아 보정 + 오래된 측정일수록 구간을 넓힘
#  - 시계 차이가 수 분~수 시간            → 경고 (정확히 N시간이면 시간대 표기 오류 의심)
#  - 봇 차단 / 캡차 페이지               → 경고 (실제 서버가 아닌 차단 장비의 시계일 수 있음)
import math
import random
import statistics as st
import time
from email.utils import parsedate_to_datetime

TOL = 0.0015         # 구간 허용오차 (초)
WINDOW = 300.0       # 이 시간보다 오래된 측정은 버림 (초)
DMAX = 0.3 / 3600    # 가정하는 최대 드리프트 (시간당 300ms). 오래된 측정일수록 이만큼 구간을 넓힘
MAX_RTT = 1.0        # 이보다 느린 응답은 버림 (초)
RECENT = 8           # 시계 변경 판정에 쓰는 최근 측정 수
BURST = 15           # 이상한 응답이 보였을 때 촘촘히 측정할 횟수


def marzullo(ivs):
    """가장 많은 구간이 겹치는 영역 → (개수, 하한, 상한)"""
    ev = []
    for lo, hi, _ in ivs:
        ev.append((lo - TOL, -1))
        ev.append((hi + TOL, +1))
    ev.sort()
    best = cnt = 0
    a = b = None
    for i, (x, d) in enumerate(ev):
        cnt -= d
        if cnt > best:
            best, a, b = cnt, x, ev[i + 1][0]
    return best, a, b


class OffsetEstimator:
    def __init__(self):
        self.ivs = []              # (lo, hi, t1)
        self.total = self.no_date = self.slow = self.stale = self.blocked = 0
        self.rtts = []
        self.first_seen = {}       # 서버 초 -> 처음 본 시각 (캐시 판정용)
        self.prev_primary = None   # (중앙값, 폭, 시각) — 좁게 확정된 주 시계
        self.steps = []
        self.inconsistent = 0
        self.burst = 0             # 남은 집중 측정 횟수 (>0 이면 1초 간격 권장)
        self.rate = 0.0            # 드리프트 (초/초)
        self.now = 0.0
        self.k = 0
        self.outliers = 0

    # ---------- 측정 입력 ----------
    def add(self, t0, t1, S, blocked=False):
        self.total += 1
        if blocked:
            self.blocked += 1
        if S is None:
            self.no_date += 1
            return
        if t1 - t0 > MAX_RTT:
            self.slow += 1
            return
        self.rtts = (self.rtts + [t1 - t0])[-200:]
        first = self.first_seen.setdefault(S, t1)
        if len(self.first_seen) > 400:
            self.first_seen = {k: v for k, v in self.first_seen.items() if t1 - v < 60}
        if t1 - first > 3.0:
            self.stale += 1
            return

        lo, hi = S - t1, S + 1 - t0
        self.now = t1
        pred = self._pred_prev(t1)
        if pred is not None:
            slack = TOL + DMAX * (t1 - self.prev_primary[2]) + self.prev_primary[1] / 2
            if not (lo - slack <= pred <= hi + slack):
                self.inconsistent += 1          # 확정된 주 시계와 모순되는 응답
                if self.burst == 0:
                    self.burst = BURST          # 원인을 가리기 위해 잠깐 촘촘히 측정
        self.ivs.append((lo, hi, t1))
        self.ivs = [iv for iv in self.ivs if t1 - iv[2] <= WINDOW]
        self._update_rate(t1)
        self._check_step()

    def _pred_prev(self, t):
        if not self.prev_primary:
            return None
        m, _, tp = self.prev_primary
        return m + self.rate * (t - tp)

    def _shifted(self, ivs=None):
        """드리프트만큼 현재 시점으로 옮기고, 오래된 만큼 넓힌 구간"""
        r, now = self.rate, self.now
        return [(lo + (r - DMAX) * (now - t), hi + (r + DMAX) * (now - t), t)
                for lo, hi, t in (self.ivs if ivs is None else ivs)]

    def _update_rate(self, t):
        """구간들을 기울기 r 로 기울였을 때 가장 많이 동의하는 r 을 찾음 (시간당 ±1000ms, 10ms 단위).
        기울이지 않았을 때보다 동의하는 구간이 2개 이상 많을 때만 드리프트로 인정"""
        if len(self.ivs) < 15 or self.ivs[-1][2] - self.ivs[0][2] < 120:
            self.rate = 0.0
            return

        def votes(r):
            return marzullo([(lo + r * (t - ti), hi + r * (t - ti), ti) for lo, hi, ti in self.ivs])[0]

        base = votes(0.0)
        best, best_rs = base, [0.0]
        for k in range(-100, 101):
            r = k * 0.010 / 3600
            v = votes(r)
            if v > best:
                best, best_rs = v, [r]
            elif v == best:
                best_rs.append(r)
        if best >= base + 2:
            self.rate = st.median(best_rs)
        elif best == base:
            self.rate = 0.0

    def clocks(self):
        """서버 시계 목록 [(하한, 상한, 측정목록)], 측정이 많은 순"""
        rest = self._shifted()
        out = []
        while rest and len(out) < 5:
            cnt, a, b = marzullo(rest)
            if out and cnt < 2:
                break
            x = (a + b) / 2
            mem = [iv for iv in rest if iv[0] - TOL <= x <= iv[1] + TOL]
            out.append((a + TOL, max(b - TOL, a + TOL), mem))
            rest = [iv for iv in rest if iv not in mem]
        self.outliers = len(rest)
        return out

    def _check_step(self):
        cl = self.clocks()
        if not cl:
            return
        lo, hi, _ = cl[0]
        mid = (lo + hi) / 2
        recent = self.ivs[-RECENT:]
        if self.prev_primary and len(recent) == RECENT:
            ow = self.prev_primary[1]
            old = self._pred_prev(self.now)
            recent = self._shifted(recent)
            ex_old = sum(1 for iv in recent if not (iv[0] - TOL <= old <= iv[1] + TOL))
            ex_new = sum(1 for iv in recent if not (iv[0] - TOL <= mid <= iv[1] + TOL))
            # 확정됐던 시계를 최근 측정이 여러 번 부정하고, 새 값은 아무도 부정하지 않으면 → 시계 변경
            if abs(mid - old) > max(0.05, 3 * ow) and ex_old >= 2 and ex_new == 0:
                self.steps.append(round((mid - old) * 1000))
                cutoff = recent[0][2]
                self.ivs = [iv for iv in self.ivs if iv[2] >= cutoff]
                self.prev_primary = None
                self.burst = BURST
                return
        if hi - lo < 0.1:
            self.prev_primary = (mid, hi - lo, self.now)

    # ---------- 다음 요청 시점 ----------
    def plan_send(self, now):
        """다음 요청을 보낼 로컬 시각.
        3번 중 1번은 무작위 시점(숨은 다른 시계를 찾기 위해), 나머지는 시계들을 돌아가며
        그 시계 구간 안의 임의 지점을 기준으로 다음 초 경계에 서버 도착이 오도록 보냄"""
        self.k += 1
        if self.burst > 0:
            self.burst -= 1
            if self.burst % 2 == 0:
                return now + random.uniform(0.3, 1.3)
        cl = self.clocks()
        if not cl or self.k % 3 == 0:
            return now + random.uniform(0.3, 1.3)
        lo, hi, _ = cl[self.k % len(cl)]
        x = random.uniform(lo, hi)
        half = (st.median(self.rtts) if self.rtts else 0.03) / 2
        b = math.floor(now + x) + 1
        if b - (now + x) < 0.3 + half:
            b += 1
        return b - x - half

    # ---------- 결과 ----------
    def result(self):
        """dict(offset: 일찍 도착하지 않는 오프셋(초), err_ms, level: ok/warn/bad, flags: [경고 문구])"""
        cl = self.clocks()
        if not cl:
            return dict(offset=None, err_ms=None, level="bad", flags=["서버 시간 정보 없음"], clocks=0)
        flags = []
        level = "ok"

        def warn(msg, lv="warn"):
            nonlocal level
            flags.append(msg)
            if lv == "bad" or level == "ok":
                level = lv

        lo, hi, _ = cl[0]
        mid = (lo + hi) / 2
        width = (hi - lo) * 1000
        safe = min(c[0] for c in cl)   # 일찍 도착 방지: 가장 늦은 시계의 하한

        if self.blocked / self.total > 0.2:
            warn("접속 차단 페이지 응답 · 실제 서버 시간과 다를 수 있음", "bad")
        if len(cl) > 1:
            spread = max(abs((c[0] + c[1]) / 2 - mid) for c in cl[1:])
            warn(f"서버별 시간 불일치 (최대 {spread:.2f}초) · 가장 늦은 시간 기준",
                 "bad" if spread > 0.05 else "warn")
        elif self.inconsistent >= 2 and not self.steps:
            warn(f"서버별 시간 불일치 가능성 ({self.inconsistent}회 감지)")
        if self.stale / self.total > 0.2:
            warn("서버 시간 갱신 안 됨 · 정확도 낮음", "bad")
        if self.no_date / self.total > 0.2:
            warn(f"시간 정보 없는 응답 {self.no_date / self.total:.0%}")
        if self.slow / self.total > 0.2:
            warn(f"1초 이상 지연 응답 {self.slow / self.total:.0%}", "bad")
        if len(self.rtts) >= 10:
            med = st.median(self.rtts)
            p90 = sorted(self.rtts)[int(len(self.rtts) * 0.9)]
            if p90 > max(3 * med, med + 0.1):
                warn(f"응답 속도 불안정 ({med:.2f}~{p90:.2f}초)")
        if width > 100:
            warn(f"오차 큼 ({width / 2:.0f}ms)")
        if self.rate:
            warn(f"서버 시간 변화 (시간당 {self.rate * 3600:+.2f}초) · 변화량 반영")
        if self.steps:
            warn(f"서버 시간 {abs(self.steps[-1]) / 1000:.2f}초 변경 · 변경된 시간 기준")
        if abs(mid) > 60:
            h = abs(mid) / 3600
            if round(h) >= 1 and abs(h - round(h)) < 0.01:
                warn(f"서버 시간 {round(h)}시간 차이 · 서버 설정 오류 가능성", "bad")
            else:
                warn(f"서버 시간 PC 대비 {_fmt_gap(mid)}")
        return dict(offset=safe, err_ms=width / 2, level=level, flags=flags, clocks=len(cl))


def _fmt_gap(sec):
    """-300 → '−5분', 150 → '+2분 30초'"""
    sign = "+" if sec >= 0 else "−"
    m, s = divmod(round(abs(sec)), 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{sign}{h}시간 {m}분" if m else f"{sign}{h}시간"
    return f"{sign}{m}분 {s}초" if s else f"{sign}{m}분"


def wait_until(t):
    """t(로컬 시각)까지 정밀하게 대기 (마지막 20ms 는 바쁜 대기)"""
    while True:
        remain = t - time.time()
        if remain <= 0:
            return
        if remain > 0.02:
            time.sleep(min(remain - 0.02, 0.05))


def probe(session, url, send_at=None):
    """요청 1회 → (t0, t1, S, 차단여부). 실패하면 S=None"""
    if send_at is not None:
        wait_until(send_at)
    t0 = time.time()
    try:
        r = session.head(url, allow_redirects=True, timeout=5, verify=False)
    except Exception as e:
        print(f"[DEBUG] 측정 요청 실패: {e}")
        return t0, time.time(), None, False
    t1 = time.time()
    final = r.url.lower()
    blocked = (r.status_code in (403, 429) and ("cloudflare" in r.headers.get("Server", "").lower()
                                                 or "cf-mitigated" in r.headers)) \
        or any(w in final for w in ("captcha", "/deny", "botmanager", "challenge"))
    d = r.headers.get("Date")
    try:
        S = parsedate_to_datetime(d).timestamp() if d else None
    except (TypeError, ValueError):
        S = None
    return t0, t1, S, blocked
