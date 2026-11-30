# m. C12: 음수 length 공격이 attacker.jsonl 에 남지 않음 (수정 전)

- 기준: main `212d7b0`
- 실행 환경: Windows 11 Pro 10.0.26200 (네이티브), Python 3.13.14 / Ubuntu 22.04 (WSL2), Python 3.10.12. 두 환경 결과가 같았다
- 이슈: #39 (우지민 작성, 담당 김영석)
- 수집 스크립트: [`c12_negative_length_log.py`](c12_negative_length_log.py)

## 입력

모드마다 타깃과 프록시를 새로 띄우고, 프록시(8080) 경유 `POST /heartbeat` 두 건을 보낸 뒤 `logs/attacker.jsonl` 이 몇 줄 늘었는지 센다.

| 요청 | 본문 | 세션 |
|---|---|---|
| 음수 길이 | `{"payload":"hello","length":-1}` (C1 의 공격 입력) | `c12-<모드>-0` |
| 대조 | `{"payload":"hi","length":64}` (양수 위반) | `c12-<모드>-1` |

## 기대 결과 (실행 전)

타깃이 위반으로 보는 입력이면 양수든 음수든 공격자 로그에 1줄 남는다. 미패치 모드는 타깃이 거르지 않지만, 공격자 로그는 시도를 남기는 용도이므로 같은 기준을 쓴다.

## 실행 명령

```bash
python3 evidence/before/c12_negative_length_log.py
```

## 출력

```text
[unpatched]
  어김  음수 길이 hello/-1     200  107B  attacker.jsonl +0줄
  지킴  대조 hi/64           200   64B  attacker.jsonl +1줄
[patched]
  어김  음수 길이 hello/-1     400   13B  attacker.jsonl +0줄
  지킴  대조 hi/64           400   13B  attacker.jsonl +1줄
[honeypatched]
  지킴  음수 길이 hello/-1     200  107B  attacker.jsonl +1줄
  지킴  대조 hi/64           200   64B  attacker.jsonl +1줄

6건 중 2건 어김
```

## 관찰

1. **패치와 미패치에서 음수 길이만 빠진다.** 같은 실행의 `hi/64` 는 두 모드 모두 1줄 남는다. 패치 모드는 400 으로 막았고, 미패치 모드는 200 으로 진짜 비밀이 나갔는데(C1 대조군) 둘 다 로그에는 없다.
2. **원인은 탐지 조건과 기록 조건이 어긋난 것이다.** PR #29(C1)에서 타깃의 탐지 조건은 `length > len(payload) or length < 0` 으로 넓어졌다. 프록시는 `proxy/proxy.py` 70행에서 `over = length - payload_len`(여기서는 -1 - 5 = -6)을 계산하고, 242행에서 `to_decoy or over > 0 or malformed` 일 때만 기록한다. 음수 길이는 셋 다 아니다.
3. **허니패치는 남는다.** 미끼로 가서 `to_decoy` 조건에 걸리기 때문이다. 그래서 차이는 패치와 미패치에서만 드러난다.
4. **응답과 비밀 노출에는 영향이 없다.** 방어자가 로그만 보면 음수 길이 시도를 알 수 없다는 점만 다르다.
5. **`run_extra` 사례로 넣지 않았다.** `run_extra.py` 의 판정 키에 attacker.jsonl 기록 수가 없어서(Issue #39 본문) 따로 스크립트로 뺐다. C7, C11 과 같은 사정이다.
