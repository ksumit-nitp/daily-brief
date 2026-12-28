# Run state for ask, run-brief and daily-brief. The caller sets ROOT.
LOCK="$ROOT/out/.lock"
STATE_FILE="$ROOT/out/.run-state"
MAX_LOOKBACK_DAYS="${BRIEF_MAX_LOOKBACK_DAYS:-14}"

lock_is_live() {
  local pid
  pid="$(readlink "$LOCK" 2>/dev/null)"
  [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q run-brief
}

# The lock is a link to the process ID, so the lock and its owner appear in one step.
take_lock() {
  [ -d "$LOCK" ] && rmdir "$LOCK"
  ln -s "$$" "$LOCK" 2>/dev/null && return 0
  lock_is_live && return 1
  rm -f "$LOCK"
  ln -s "$$" "$LOCK" 2>/dev/null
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

# Sets PREV_DAY, PREV_END and SINCE for a scan that starts now.
find_window() {
  local day oldest back=1
  PREV_DAY=""
  PREV_END=""
  while IFS= read -r day; do
    [[ "$day" < "$1" ]] && [ -f "$ROOT/out/$day/index.html" ] && [ -f "$ROOT/out/$day/brief.json" ] || continue
    PREV_END="$(scan_end "$ROOT/out/$day" 2>/dev/null)" && [ -n "$PREV_END" ] && PREV_DAY="$day" && break
  done < <(cd "$ROOT/out" 2>/dev/null && ls -1dr 20??-??-?? 2>/dev/null)

  if [ -n "$PREV_DAY" ]; then
    oldest="$(date -v-"${MAX_LOOKBACK_DAYS}"d +%s)"
    SINCE="$PREV_END"
    [ "$SINCE" -lt "$oldest" ] && SINCE="$oldest"
  else
    PREV_END=""
    [ "$(date +%u)" = 1 ] && back=3
    SINCE="$(date -v-"${back}"d -v9H -v0M -v0S +%s)"
  fi
  return 0
}
