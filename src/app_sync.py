# src/app_sync.py
import requests
from datetime import datetime, timedelta

def get_server_time(url, session=None):
    """서버에 head 요청을 보내 서버 시간을 Epoch 시간(KST)으로 리턴
    session 을 주면 연결을 재사용 (TLS 연결 과정을 생략해 응답이 빠름)"""
    resp = (session or requests).head(url, allow_redirects=True, timeout=5, verify=False)
    server_date = resp.headers.get("Date")
    if not server_date:
        raise RuntimeError("서버 응답에 Date 헤더가 없습니다.")
    server_time_utc = datetime.strptime(server_date, "%a, %d %b %Y %H:%M:%S %Z")
    server_time_kst = server_time_utc + timedelta(hours=9)
    return server_time_kst.timestamp()
