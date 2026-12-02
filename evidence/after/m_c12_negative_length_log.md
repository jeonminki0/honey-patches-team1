# C12 음수 길이 요청 기록 수정 후 검증

## 우지민 리뷰(Claude Code 실행) 결과

Claude Code가 Ubuntu WSL2, Python 3.12.3에서 `c12_negative_length_log.py`를 실행했다. 검증 대상은 `main`(`116d24d`)에 #42, #44, #45, #46을 적용한 작업 트리이며, 리뷰 대상인 #45 커밋은 `dd18657`이다. 통합 작업 트리의 커밋 해시와 스크립트의 표준 출력 원문은 리뷰에 첨부되지 않았다. 아래 표는 리뷰에서 보고한 집계다. [우지민의 #45 리뷰](https://github.com/jeonminki0/honey-patches-team1/pull/45#pullrequestreview-6132262335)

실행 명령과 통합 재검증 결과는 승인 리뷰에 기록돼 있다. [우지민의 #45 승인 리뷰](https://github.com/jeonminki0/honey-patches-team1/pull/45#pullrequestreview-6134497941)

| 모드 | 음수 길이 요청 로그 추가 | 선언 길이가 실제 길이보다 큰 대조 요청 로그 추가 | 정상 요청 로그 추가 |
|---|---:|---:|---:|
| 미패치 | 1줄 | 1줄 | 0줄 |
| 패치 | 1줄 | 1줄 | 0줄 |
| 허니패치 | 1줄 | 1줄 | 0줄 |

기존 C12 판정은 수정 전 6건 중 2건 어김, 수정 후 6건 중 0건 어김이다. 정상 요청에는 바이트 경계, 길이 0, 멀티바이트 입력을 포함했다. 같은 통합 작업 트리에서 `run_demo`는 15/15, `run_extra`는 16/17로 C5만 실패했다. [수정 전 기록](../before/m_c12_negative_length_log.md)

## Codex 모의 검증

Codex는 HTTP 중계와 로그 기록기를 대체해 8건을 검증했다. 8건 모두 통과했고, 응답 코드, 헤더, 본문은 모의 중계 결과와 같았다.
