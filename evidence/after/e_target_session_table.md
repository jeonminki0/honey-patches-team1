# e. 공격 전후 타깃 세션 테이블 - 수정 후

- 수정 커밋: 이 브랜치 (`fix/server-c1-c4`)
- 실행 환경: Windows 11 (네이티브), Python 3.12.1
- 재현 명령: `python demo/run_extra.py --case C4-malformed-adds-session`
- 수정 전 기록: [`../before/e_target_session_table.md`](../before/e_target_session_table.md)

## 입력
미패치 모드. 타깃(9000)에 직접 요청.
1단계: 형식이 깨진 요청 `POST /heartbeat` `{"payload":"a","length":"abc"}` (세션 `ghost-1`)
2단계: 세션 테이블 관찰 요청 `POST /heartbeat` `{"payload":"x","length":1000}` (세션 `reader`)

## 실행 결과

| 단계 | 요청 | status | 응답 본문 | ghost-1 세션 테이블 포함 여부 | 판정 |
|---|---|---|---|---|---|
| 1단계 | `POST /heartbeat` length="abc" | 400 | `malformed` | - | PASS |
| 2단계 | `POST /heartbeat` length=1000 (힙 읽기) | 200 | `'x9f2c4e81a7b3d065\|alice\|10.0.0.23;51d8e0c29b7fa364\|bob\|172.16.4.150;0000000000000000\|reader\|127.0.0.1;'` | **없음 (body_not_contains PASS)** | PASS |

## 수정 전후 비교

| 항목 | 수정 전 | 수정 후 |
|---|---|---|
| 1단계 status | 400 `malformed` | 400 `malformed` |
| 2단계 힙 메모리 관찰 | `ghost-1` 세션 레코드가 힙에 **영구 잔류** (137B) | `ghost-1` 세션 레코드 **전혀 생성되지 않음** |
| 세션 테이블 오염 | 실패한 요청마다 무한정 세션 누적 (DoS 취약점) | 유효성 검증을 통과한 정상 요청만 등록됨 |

## 관찰
1. 형식이 깨진 요청(400)이 들어왔을 때, JSON 파싱 및 정수 변환 예외가 발생하여 `ensure_session()`이 실행되지 않고 즉시 400으로 반환된다.
2. 2단계에서 힙 전체 메모리를 조회했을 때 `ghost-1` 세션이 타깃 메모리에 전혀 남아있지 않음을 확인했다.
3. 조교님 피드백("패치 검사 전에 상태 변경이 없다는 근거 또는 중복 처리의 영향")에 대응하여, 입력 검증 이전에 타깃 서버 상태가 변경되지 않음을 검증 및 보장했다.
4. `run_extra.py --case C4-malformed-adds-session` 항목이 **PASS**로 통과한다.

## 수정 내용
`server/app.py`의 `do_POST()`에서 `ensure_session(sid)`의 호출 순서를 입력 파싱 및 검증 성공 후로 변경:
```python
# 수정 전
if self.path == "/heartbeat":
    sid = self.headers.get("X-Session-Id", "anonymous")
    ensure_session(sid)
    try:
        req = json.loads(raw)
        payload, length = req["payload"].encode(), int(req["length"])
    except Exception:
        return self._send(400, b"malformed")

# 수정 후
if self.path == "/heartbeat":
    sid = self.headers.get("X-Session-Id", "anonymous")
    try:
        req = json.loads(raw)
        payload, length = req["payload"].encode(), int(req["length"])
    except Exception:
        return self._send(400, b"malformed")
    ensure_session(sid)
```
