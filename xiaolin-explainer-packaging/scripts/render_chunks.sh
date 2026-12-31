#!/usr/bin/env bash
# Render the full video in resumable chunks (fresh Chrome per chunk avoids OOM on long timelines), then concat.
#   render_chunks.sh [out.mp4]        env: STEP=1800 CONC=4 FORCE=0 PYTHON=python3
# Run from the project root. Re-running skips chunks whose frame count is already complete (unless FORCE=1).
set -euo pipefail
cd "${PWD}"
OUT=${1:-video.mp4}
STEP=${STEP:-1800}
CONC=${CONC:-4}
FORCE=${FORCE:-0}

if ! [[ "$STEP" =~ ^[1-9][0-9]*$ ]]; then echo "ERROR: STEP must be a positive integer (got '$STEP')" >&2; exit 2; fi
if ! [[ "$CONC" =~ ^[1-9][0-9]*$ ]]; then echo "ERROR: CONC must be a positive integer (got '$CONC')" >&2; exit 2; fi

pick_python() {
  if [[ -n "${PYTHON:-}" ]]; then echo "$PYTHON"; return 0; fi
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys; assert sys.version_info[0] >= 3" >/dev/null 2>&1; then
      echo "$c"; return 0
    fi
  done
  echo "ERROR: Python 3 interpreter not found" >&2
  return 1
}
PY=$(pick_python)
TOTAL=$("$PY" -c "import json; print(int(round(json.load(open('src/data/shots.json', encoding='utf-8-sig'))['total']*24)))")
if ! [[ "$TOTAL" =~ ^[1-9][0-9]*$ ]]; then echo "ERROR: invalid TOTAL frames '$TOTAL'" >&2; exit 1; fi

mkdir -p chunks
: > chunks/list.txt
i=0; a=0
cnt() {
  local raw
  raw=$(ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=nb_read_packets -of default=nw=1:nk=1 "$1" 2>/dev/null | tr -d '\r\n,' || true)
  if [[ "$raw" =~ ^[0-9]+$ ]]; then echo "$raw"; else echo 0; fi
}

while (( a < TOTAL )); do
  b=$(( a + STEP - 1 )); (( b >= TOTAL )) && b=$(( TOTAL - 1 ))
  name=$(printf "c_%02d.mp4" $i)
  f="chunks/$name"
  tmp=$(printf "chunks/c_%02d.tmp.mp4" $i)
  n=$(( b - a + 1 ))
  have=0
  if [[ "$FORCE" != "1" && -f "$f" ]]; then have=$(cnt "$f"); fi
  if [[ "$have" != "$n" ]]; then
    rm -f "$f" "$tmp"
    ok=0
    for try in 1 2 3; do
      rm -f "$tmp"
      set +e
      node render.mjs video "$tmp" $a $b $CONC > "chunks/log_${i}.txt" 2>&1
      rc=$?
      set -e
      have=$(cnt "$tmp")
      if [[ "$rc" -eq 0 && "$have" == "$n" ]]; then
        mv -f "$tmp" "$f"
        ok=1
        break
      fi
      echo "chunk $i try $try failed (rc=$rc, frames=$have/$n)"
      tail -n 3 "chunks/log_${i}.txt" || true
      rm -f "$tmp"
    done
    if [[ "$ok" -ne 1 ]]; then
      echo "ERROR: chunk $i failed after 3 attempts" >&2
      exit 1
    fi
  fi
  echo "chunk $i frames $a-$b ok=$have/$n"
  echo "file '$name'" >> chunks/list.txt
  a=$(( b + 1 )); i=$(( i + 1 ))
done

ffmpeg -v error -y -f concat -safe 0 -i chunks/list.txt -c copy "$OUT"
actual=$(cnt "$OUT")
ffprobe -v error -count_packets -select_streams v:0 -show_entries stream=nb_read_packets:format=duration -of compact "$OUT"
echo "expected frames $TOTAL"
if [[ "$actual" != "$TOTAL" ]]; then
  echo "ERROR: final frame mismatch ($actual != $TOTAL)" >&2
  exit 1
fi
echo ALLDONE
