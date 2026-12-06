# 추가 사례 실행 결과 (13주차 반례 탐색)

명령: `python3 demo/run_extra.py`

| 사례 | 담당 | 모드 | 단계 | 항목 | 기대(실행 전) | 실제 | 판정 |
|---|---|---|---|---|---|---|---|
| EX-demo-target-direct | 김태우 | unpatched | 1 | status | 200 | 200 | PASS |
| EX-demo-target-direct | 김태우 | unpatched | 1 | len | 5 | 5 | PASS |
| EX-demo-target-direct | 김태우 | unpatched | 1 | leaks | 0 | 0 | PASS |
| EX-demo-target-direct | 김태우 | unpatched | 1 | body | "hello" | "hello" | PASS |
| EX-demo-target-direct | 김태우 | patched | 1 | status | 200 | 200 | PASS |
| EX-demo-target-direct | 김태우 | patched | 1 | len | 5 | 5 | PASS |
| EX-demo-target-direct | 김태우 | patched | 1 | leaks | 0 | 0 | PASS |
| EX-demo-target-direct | 김태우 | patched | 1 | body | "hello" | "hello" | PASS |
| EX-demo-target-direct | 김태우 | honeypatched | 1 | status | 200 | 200 | PASS |
| EX-demo-target-direct | 김태우 | honeypatched | 1 | len | 5 | 5 | PASS |
| EX-demo-target-direct | 김태우 | honeypatched | 1 | leaks | 0 | 0 | PASS |
| EX-demo-target-direct | 김태우 | honeypatched | 1 | body | "hello" | "hello" | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 1 | status | 200 | 200 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 1 | forks | 1 | 1 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 1 | leaks | 0 | 0 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 2 | status | 200 | 200 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 2 | len | 4 | 4 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 2 | forks | 0 | 0 | PASS |
| EX-pool-followup-decoy | 우지민 | honeypatched | 2 | route | "decoy" | "decoy" | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 1 | status | 200 | 200 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 1 | len | 64 | 64 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 1 | forks | 1 | 1 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 1 | route | "decoy" | "decoy" | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 1 | leaks | 0 | 0 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 2 | status | 200 | 200 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 2 | len | 64 | 64 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 2 | forks | 1 | 1 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 2 | route | "decoy" | "decoy" | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 2 | leaks | 0 | 0 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 3 | status | 400 | 400 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 3 | forks | 0 | 0 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 3 | route | "target" | "target" | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 3 | leaks | 0 | 0 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 4 | status | 200 | 200 | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 4 | body | "hello" | "hello" | PASS |
| C6-pool-exhaustion | 우지민 | honeypatched | 4 | route | "target" | "target" | PASS |
| C2-health-fingerprint | 김영석 | honeypatched | 2 | status | 200 | 200 | PASS |
| C2-health-fingerprint | 김영석 | honeypatched | 2 | forks | 1 | 1 | PASS |
| C2-health-fingerprint | 김영석 | honeypatched | 2 | leaks | 0 | 0 | PASS |
| C2-health-fingerprint | 김영석 | honeypatched | 3 | same_as_step | 1 | "404 'not found'" | PASS |
| C3-restore-external | 김영석 | honeypatched | 2 | status | 404 | 404 | PASS |
| C3-restore-external | 김영석 | honeypatched | 3 | status | 200 | 200 | PASS |
| C3-restore-external | 김영석 | honeypatched | 3 | len | 64 | 64 | PASS |
| C3-restore-external | 김영석 | honeypatched | 3 | leaks | 0 | 0 | PASS |
| C3-restore-external | 김영석 | honeypatched | 3 | route | "decoy" | "decoy" | PASS |
| C8-fork-external | 김영석 | honeypatched | 1 | status | 200 | 200 | PASS |
| C8-fork-external | 김영석 | honeypatched | 1 | route | "target" | "target" | PASS |
| C8-fork-external | 김영석 | honeypatched | 2 | status | 404 | 404 | PASS |
| C8-fork-external | 김영석 | honeypatched | 2 | forks | 0 | 0 | PASS |
| C8-fork-external | 김영석 | honeypatched | 3 | status | 200 | 200 | PASS |
| C8-fork-external | 김영석 | honeypatched | 3 | route | "target" | "target" | PASS |
| C8-fork-external | 김영석 | honeypatched | 3 | body_contains | "s-alice" | "포함" | PASS |
| C9-request-target | 김영석 | honeypatched | 1 | status | 404 | 404 | PASS |
| C9-request-target | 김영석 | honeypatched | 1 | body | "not found" | "not found" | PASS |
| C9-request-target | 김영석 | honeypatched | 2 | same_as_step | 1 | "404 'not found'" | PASS |
| C9-request-target | 김영석 | honeypatched | 3 | status | 404 | 404 | PASS |
| C9-request-target | 김영석 | honeypatched | 3 | body | "not found" | "not found" | PASS |
| C9-request-target | 김영석 | honeypatched | 4 | same_as_step | 3 | "404 'not found'" | PASS |
| C9-request-target | 김영석 | honeypatched | 4 | status | 404 | 404 | PASS |
| C9-request-target | 김영석 | honeypatched | 4 | body | "not found" | "not found" | PASS |
| C5-session-spoofing | 이현우 | honeypatched | 1 | status | 200 | 200 | PASS |
| C5-session-spoofing | 이현우 | honeypatched | 1 | route | "target" | "target" | PASS |
| C5-session-spoofing | 이현우 | honeypatched | 3 | status | 200 | 200 | PASS |
| C5-session-spoofing | 이현우 | honeypatched | 3 | route | "target" | "decoy" | **FAIL** |
| C5-session-spoofing | 이현우 | honeypatched | 3 | body_contains | "s-alice" | "없음" | **FAIL** |
| C1-negative-length | 전민기 | unpatched | 1 | status | 200 | 200 | PASS |
| C1-negative-length | 전민기 | unpatched | 1 | leaks | ">0" | 6 | PASS |
| C1-negative-length | 전민기 | unpatched | 1 | route | "target" | "target" | PASS |
| C1-negative-length | 전민기 | patched | 1 | status | 400 | 400 | PASS |
| C1-negative-length | 전민기 | patched | 1 | leaks | 0 | 0 | PASS |
| C1-negative-length | 전민기 | patched | 1 | forks | 0 | 0 | PASS |
| C1-negative-length | 전민기 | patched | 1 | route | "target" | "target" | PASS |
| C1-negative-length | 전민기 | honeypatched | 1 | status | 200 | 200 | PASS |
| C1-negative-length | 전민기 | honeypatched | 1 | leaks | 0 | 0 | PASS |
| C1-negative-length | 전민기 | honeypatched | 1 | forks | 1 | 1 | PASS |
| C1-negative-length | 전민기 | honeypatched | 1 | route | "decoy" | "decoy" | PASS |
| CTRL-zero-length | 전민기 | unpatched | 1 | status | 200 | 200 | PASS |
| CTRL-zero-length | 전민기 | unpatched | 1 | len | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | unpatched | 1 | leaks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | unpatched | 1 | forks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | unpatched | 1 | route | "target" | "target" | PASS |
| CTRL-zero-length | 전민기 | patched | 1 | status | 200 | 200 | PASS |
| CTRL-zero-length | 전민기 | patched | 1 | len | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | patched | 1 | leaks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | patched | 1 | forks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | patched | 1 | route | "target" | "target" | PASS |
| CTRL-zero-length | 전민기 | honeypatched | 1 | status | 200 | 200 | PASS |
| CTRL-zero-length | 전민기 | honeypatched | 1 | len | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | honeypatched | 1 | leaks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | honeypatched | 1 | forks | 0 | 0 | PASS |
| CTRL-zero-length | 전민기 | honeypatched | 1 | route | "target" | "target" | PASS |
| C4-malformed-adds-session | 전민기 | unpatched | 1 | status | 400 | 400 | PASS |
| C4-malformed-adds-session | 전민기 | unpatched | 2 | status | 200 | 200 | PASS |
| C4-malformed-adds-session | 전민기 | unpatched | 2 | body_not_contains | "ghost-1" | "없음" | PASS |

## 요약

| 사례 | 모드 | 판정 |
|---|---|---|
| EX-demo-target-direct | unpatched | PASS |
| EX-demo-target-direct | patched | PASS |
| EX-demo-target-direct | honeypatched | PASS |
| EX-pool-followup-decoy | honeypatched | PASS |
| C6-pool-exhaustion | honeypatched | PASS |
| C2-health-fingerprint | honeypatched | PASS |
| C3-restore-external | honeypatched | PASS |
| C8-fork-external | honeypatched | PASS |
| C9-request-target | honeypatched | PASS |
| C5-session-spoofing | honeypatched | **FAIL** |
| C1-negative-length | unpatched | PASS |
| C1-negative-length | patched | PASS |
| C1-negative-length | honeypatched | PASS |
| CTRL-zero-length | unpatched | PASS |
| CTRL-zero-length | patched | PASS |
| CTRL-zero-length | honeypatched | PASS |
| C4-malformed-adds-session | unpatched | PASS |

**16/17 통과** (사례×모드 기준)

## 반례 후보 (FAIL)

### C5-session-spoofing / honeypatched  (redact.json, 담당 이현우, 세션 식별)
- 설명: 공격자(attacker-9)가 X-Session-Id 헤더를 user-normal로 바꿔 공격한 뒤, 진짜 user-normal의 요청이 어디로 가는지 본다. 진짜 사용자는 타깃으로 가서 진짜 파일을 받아야 한다. 지금 단계 구성으로는 HTTP 수준에서 둘을 구분할 정보가 헤더뿐이므로, 수정 방식(예: 프록시가 발급하는 세션 값)에 맞춰 1·3단계에 그 값을 추가할 수 있다. 기대 결과는 바꾸지 않는다. 근거: evidence/before/f_session_spoofing.md
- 3단계 `route`: 기대 "target" / 실제 "decoy"
- 3단계 `body_contains`: 기대 "s-alice" / 실제 "없음"
- 마지막 단계 응답: status 200, 99바이트, 비밀 0건, route decoy, attacker.jsonl 기록 1건, 본문 앞부분 `'sid,user,token,ip\ns-marta,marta,19cdb835c44c1b84,3'`

