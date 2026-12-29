# Names and run state for the scripts in this folder. The caller sets ROOT.
LABEL="com.$(id -un).daily-brief"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
MARKS_LABEL="$LABEL-marks"
MARKS_PLIST="$HOME/Library/LaunchAgents/$MARKS_LABEL.plist"
RUN_LOCK="$ROOT/out/.run-lock"
STATE_FILE="$ROOT/out/.run-state"
MAX_LOOKBACK_DAYS="${BRIEF_MAX_LOOKBACK_DAYS:-14}"

# Prints the time that the installed popup of this folder asks from.
ask_from() {
  [ -f "$PLIST" ] \
    && [ "$(plutil -extract ProgramArguments.1 raw "$PLIST" 2>/dev/null)" = "$ROOT/bin/ask" ] \
    && plutil -extract ProgramArguments.2 raw "$PLIST" 2>/dev/null
}

lock_is_live() {
  [ -f "$RUN_LOCK" ] || return 1
  python3 - "$RUN_LOCK" <<'LOCK_CHECK'
import fcntl
import sys

with open(sys.argv[1], "rb") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
sys.exit(1)
LOCK_CHECK
}

# Keep the descriptor open in the runner. The OS releases the lock when it exits.
take_lock() {
  exec 9>>"$RUN_LOCK" || return 1
  python3 - <<'LOCK_TAKE'
import fcntl
import sys

try:
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(1)
LOCK_TAKE
}

write_state() {
  printf '%s %s %s\n' "$DAY" "$1" "$(date +%s)" >"$STATE_FILE.tmp" && mv "$STATE_FILE.tmp" "$STATE_FILE"
}

# Prints running, failed or published for the newest run of a day, or nothing.
run_state() {
  local day="" status=""
  read -r day status _ 2>/dev/null <"$STATE_FILE"
  [ "$day" = "$1" ] || return 0
  if [ "$status" = running ] && ! lock_is_live; then status=failed; fi
  echo "$status"
}

state_time() { date -r "$(cut -d' ' -f3 "$STATE_FILE")" +%H:%M; }

scan_end() {
  if [ -f "$1/scan.json" ]; then
    python3 -c 'import json, sys; print(int(json.load(open(sys.argv[1]))["until"]))' "$1/scan.json"
  else
    stat -f %m "$1/brief.json"
  fi
}

# Sets PREV_DAY, PREV_END, OLDEST and SINCE for a scan that starts now.
find_window() {
  local day back=1
  PREV_DAY=""
  PREV_END=""
  OLDEST="$(date -v-"${MAX_LOOKBACK_DAYS}"d +%s)"
  while IFS= read -r day; do
    [[ "$day" < "$1" ]] && [ -f "$ROOT/out/$day/index.html" ] && [ -f "$ROOT/out/$day/brief.json" ] || continue
    PREV_END="$(scan_end "$ROOT/out/$day" 2>/dev/null)" && [ -n "$PREV_END" ] && PREV_DAY="$day" && break
  done < <(cd "$ROOT/out" 2>/dev/null && ls -1dr 20??-??-?? 2>/dev/null)

  if [ -n "$PREV_DAY" ]; then
    SINCE="$PREV_END"
    [ "$SINCE" -lt "$OLDEST" ] && SINCE="$OLDEST"
  else
    PREV_END=""
    [ "$(date +%u)" = 1 ] && back=3
    SINCE="$(date -v-"${back}"d -v9H -v0M -v0S +%s)"
  fi
  return 0
}
