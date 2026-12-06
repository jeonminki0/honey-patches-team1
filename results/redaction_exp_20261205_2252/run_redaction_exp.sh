#!/bin/bash
# 14주차 redaction 켬/끔 본 측정 (측정 기준: 최종보고서 4.5, 2026-12-02 고정)
# 사용: bash run_redaction_exp.sh <저장소 경로>
set -u -o pipefail
REPO="${1:?저장소 경로}"
cd "$REPO" || exit 1
OUT="results/redaction_exp_$(date +%Y%m%d_%H%M)"
mkdir -p "$OUT"
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$OUT/run.log"; }

# 0. 환경 기록
{
  echo "date: $(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "commit: $(git rev-parse --short HEAD) ($(git log -1 --format=%s))"
  echo "code_since_1a0019d: $(git diff --name-only 1a0019d HEAD | tr '\n' ' ')"
  echo "dirty: $(git status --porcelain --untracked-files=no | wc -l | tr -d ' ') files"
  echo "os: macOS $(sw_vers -productVersion) ($(uname -m))"
  echo "python: $(python3 --version 2>&1)"
  echo "power: $(pmset -g batt | head -1)"
} | tee "$OUT/env.txt"

# 0-1. 포트 비어 있는지
for p in 8080 8081 9000 9101 9102; do
  if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then
    log "포트 $p 사용 중 → 중단. 남은 프로세스 정리 후 다시 실행"; exit 1
  fi
done

# 1. 측정 직전 확인 (기준: 켬 15/15, 끔 13/15)
log "사전 확인 run_demo 켬"
python3 demo/run_demo.py > "$OUT/precheck_on.txt" 2>&1; tail -1 "$OUT/precheck_on.txt" | tee -a "$OUT/run.log"
log "사전 확인 run_demo 끔"
HP_REDACTION=0 python3 demo/run_demo.py > "$OUT/precheck_off.txt" 2>&1; tail -1 "$OUT/precheck_off.txt" | tee -a "$OUT/run.log"
grep -q "15/15" "$OUT/precheck_on.txt" && grep -q "13/15" "$OUT/precheck_off.txt" \
  || { log "사전 확인이 기준과 다름 → 중단 (측정하지 않음)"; exit 1; }

# 2. 응답 시간: 켬→끔 블록 3쌍 (블록 = --rounds 5, 공격·정상 각 10건)
for i in 1 2 3; do
  log "블록 on_$i"
  python3 evidence/after/fork_timing.py --rounds 5 2>&1 | tee "$OUT/timing_on_$i.txt" \
    || { log "on_$i 실패(공격 응답 200 아님) → 블록 무효. 원인 기록 후 이 블록부터 다시"; exit 1; }
  log "블록 off_$i"
  HP_REDACTION=0 python3 evidence/after/fork_timing.py --rounds 5 2>&1 | tee "$OUT/timing_off_$i.txt" \
    || { log "off_$i 실패(공격 응답 200 아님) → 블록 무효. 원인 기록 후 이 블록부터 다시"; exit 1; }
done

# 3. 판정·노출 수: 조건당 run_demo 10회 (켬·끔 번갈아)
for i in $(seq 1 10); do
  log "run_demo on_$i / off_$i"
  python3 demo/run_demo.py > "$OUT/demo_on_$i.txt" 2>&1
  HP_REDACTION=0 python3 demo/run_demo.py > "$OUT/demo_off_$i.txt" 2>&1
  echo "on_$i: $(tail -1 "$OUT/demo_on_$i.txt")  off_$i: $(tail -1 "$OUT/demo_off_$i.txt")" | tee -a "$OUT/run.log"
done

log "끝. 결과 폴더: $OUT"
