import platform

# 동기화 시도 횟수
SYNC_ATTEMPTS = 25

# 최소/최대 딜레이 값 (초)
MIN_DELAY = 0.001
MAX_DELAY = 0.1

# 검증 시 사용할 최대 요구 오차 (초)
VALIDATION_THRESHOLD = 0.1

# 검증 횟수
VALIDATION_ATTEMPTS = 1

# UI (한글이 들어가므로 한글 글꼴 사용)
if platform.system() == "Windows":
    FONT_NAME = "Malgun Gothic"
    MONO_FONT_NAME = "Consolas"
elif platform.system() == "Darwin":  # macOS
    FONT_NAME = "Apple SD Gothic Neo"
    MONO_FONT_NAME = "Menlo"
else:  # Linux나 기타
    FONT_NAME = "Noto Sans CJK KR"
    MONO_FONT_NAME = "DejaVu Sans Mono"

servers = {
    "건국": "https://sugang.konkuk.ac.kr/",
    "가천": "https://sg.gachon.ac.kr/",
    "단국": "https://sugang.dankook.ac.kr/",
    "덕성": "https://sugang.duksung.ac.kr/sugang/lecture/",
    "성신": "https://sugang.sungshin.ac.kr/",
    "홍익": "https://sugang.hongik.ac.kr/"
}