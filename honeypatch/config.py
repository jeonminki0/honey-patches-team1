"""공통 설정: 포트, 시드 사용자(진짜 비밀). 모든 모듈이 이 값을 공유한다."""
import os

PROXY_PORT = 8080
TARGET_PORT = 9000
DECOY_PORTS = [9101, 9102]          # 미끼 풀 크기 = 2
HOST = "127.0.0.1"
CONTROL_PORT = 8081                # 내부 제어 전용 포트(/__hp/fork). 프록시가 127.0.0.1에서만 열고, 타깃 hp_fork()가 이 포트로 보냄 (C8, Issue #22)
DECOY_TIMEOUT = 30                 # 미끼에 고정된 세션이 이 시간(초) 동안 요청이 없으면 release

# 메모리 redaction 켬/끔 (원논문 4.1절, 14주차 실험 변수). 기본 True.
# False면 hp_fork()가 비밀을 치환하지 않고 그대로 미끼에 넘긴다 → 미끼 응답에 진짜 비밀이 노출됨(대조군).
# 타깃은 별도 프로세스이므로 실행 중 토글은 환경변수로: HP_REDACTION=0 python3 demo/run_demo.py
REDACTION = os.environ.get("HP_REDACTION", "1") != "0"

# 타깃 서버 메모리에 미리 올라가 있는 '다른 사용자'의 비밀 (검증 시 노출 여부 확인용)
SEED_USERS = [
    {"sid": "s-alice", "token": "9f2c4e81a7b3d065", "user": "alice", "ip": "10.0.0.23"},
    {"sid": "s-bob",   "token": "51d8e0c29b7fa364", "user": "bob",   "ip": "172.16.4.150"},
]

def real_secrets():
    out = []
    for u in SEED_USERS:
        out += [u["token"], u["user"], u["ip"]]
    return out
