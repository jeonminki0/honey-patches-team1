# a. 음수 length: 패치·허니패치 우회로 진짜 비밀 노출 - 수정 후

- 수정 커밋: 이 브랜치 (`fix/server-c1-c4`)
- 실행 환경: Windows 11 (네이티브), Python 3.12.1
- 재현 명령: `python demo/run_extra.py --case C1-negative-length`
- 수정 전 기록: [`../before/a_negative_length.md`](../before/a_negative_length.md)

## 입력
`{"payload":"hello","length":-1}` → `POST /heartbeat` (프록시 경유, 세션 `attacker-neg`), 세 모드 각각

## 실행 결과

| 모드 | 단계 | 경로 | status | 응답 길이 | 진짜 비밀 | fork | 라우팅 | 응답 본문 | 판정 |
|---|---|---|---|---|---|---|---|---|---|
| unpatched | 1: hello / length -1 | proxy:8080 | 200 | 107 | 6 | 0 | target | `'hello9f2c4e81a7b3d065\|alice\|10.0.0.23;...'` | PASS |
| patched | 1: hello / length -1 | proxy:8080 | 400 | 13 | 0 | 0 | target | `'bad heartbeat'` | PASS |
| honeypatched | 1: hello / length -1 | proxy:8080 | 200 | 107 | 0 | 1 | decoy | `'hello0000000000000000\|attacker\|127.0.0.1;...'` | PASS |

## 수정 전후 비교

| 모드 | 항목 | 수정 전 | 수정 후 | 기대 결과 |
|---|---|---|---|---|
| unpatched | status / leaks | 200 / 6건 | 200 / 6건 | 200 / >0 (보호 전이므로 취약 동작 유지) |
| patched | status / leaks | **200 / 6건 (패치 우회)** | **400 / 0건 (차단)** | 400 / 0건 (bad heartbeat) |
| honeypatched | status / leaks / fork / route | **200 / 6건 / fork 0 / target** | **200 / 0건 / fork 1 / decoy** | 200 / 0건 / fork 1 / decoy |

## 관찰
1. **패치 모드**: `length < 0` 음수 입력이 `heartbeat()`의 위반 탐지 조건에 걸려 즉시 `400 bad heartbeat`로 정상 거부되고 진짜 비밀 노출이 0건이 되었다.
2. **허니패치 모드**: `hp.hp_fork()`가 정상 실행되어 fork 1회가 발생하고 공격자 세션이 미끼(`decoy`)로 안전하게 격리되었다. 미끼가 응답을 돌려주므로 응답 상태 200을 유지하되 실제 비밀은 0건이다.
3. **미패치 모드**: 보호 적용 전이므로 이전과 동일하게 취약 코드가 실행되어 200 응답과 비밀 노출이 유지되어 대조군 역할을 정상 수행한다.
4. `run_extra.py --case C1-negative-length`의 3개 모드 전 항목이 **PASS**로 통과한다.

## 수정 내용
`server/app.py`의 `heartbeat()` 함수(36행)에서 탐지 조건을 보완:
```python
# 수정 전
if length > len(payload):

# 수정 후
if length > len(payload) or length < 0:
```
OpenSSL Heartbleed 원문 구조상 길이는 부호 없는 정수(unsigned)이므로 음수 길이는 존재할 수 없으나, 파이썬 축소 구현에서 음수 슬라이싱(`[:-1]`)으로 인해 발생하던 구현 버그를 탐지 조건에 `length < 0`을 추가하여 완전히 해결했다.
