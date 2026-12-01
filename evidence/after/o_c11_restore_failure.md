# C11 상태 복원 중계 실패 전후 검증

## 우지민 리뷰(Claude Code 실행) 결과

Claude Code가 Ubuntu WSL2, Python 3.12.3에서 `main`(`116d24d`)에 #42, #44, #45를 적용한 뒤 #46 적용 전후를 실제 프로세스로 비교했다. 리뷰 대상인 #46 커밋은 `3d5fbd5`이며, 통합 작업 트리의 커밋 해시는 공개 리뷰에 기재되지 않았다. [우지민의 #46 리뷰](https://github.com/jeonminki0/honey-patches-team1/pull/46#pullrequestreview-6132274580)

| 확인 항목 | #46 적용 전 | #46 적용 후 |
|---|---|---|
| 최종 응답 | 400, `bad heartbeat` | 400, `bad heartbeat`. 상태 코드, `Content-Type`, `Content-Length`, 본문이 패치 모드와 같음 |
| 방어자 로그 | 복원 실패와 포트 회수 기록 없음 | `fork_fail`에 `ConnectionRefusedError` 또는 `TimeoutError`, `release`에 `reason=restore_fail`, `ok=true` 기록 |
| 미끼 포트 | 12초 후에도 풀에 1개만 남음 | 새 PID로 복귀. 연결 거부 0.3초, 무응답 3.3초 |
| 미끼 배정 직후 연결 거부 응답 시간 | 47ms | 39ms |
| 미끼 무응답 시 응답 시간 | 5044ms | 2035ms |
| 평상시 응답 시간 중앙값 | 17ms | 18ms |

#46을 포함한 통합 작업 트리의 결과는 `run_demo` 15/15, `run_extra` 16/17(C5만 실패), 미끼 풀 확인 5종 통과, 고정 미끼 장애 비교 3건 중 0건 어김, 제어 포트 비교 9건 중 0건 어김이다.

미끼가 응답하지 않으면 `RESTORE_TIMEOUT`(2초)만큼 공격 응답이 지연된다. WSL2 측정에서 평상시 응답 시간 중앙값은 18ms, 무응답 시에는 2035ms였다.

## Codex의 Windows TCP 측정

Codex가 Windows 11 빌드 26200, Python 3.13.14에서 수신 대기하지 않는 로컬 TCP 포트에 별도로 연결했다. 10초 타임아웃은 3회 모두 2037~2041ms 뒤 `ConnectionRefusedError`, 2초 타임아웃은 3회 모두 2000~2010ms 뒤 `TimeoutError`였다. 이 값은 Windows TCP 연결 단계에서 측정했다. Windows의 실제 프록시 응답 시간은 미확인이다.
