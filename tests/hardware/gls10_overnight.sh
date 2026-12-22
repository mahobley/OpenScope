#!/usr/bin/env bash
# Unattended overnight GLS10 bench run (about 10 h), started once:
#   1. interruptions: every automatic scenario, cuts 0.5-30 s, twice  (~1.6 h)
#   2. warm qualification campaign, stage 1 then stage 2              (~3.7 h)
#   3. long recording run                                             (~4 h)
# A phase that fails does not stop the later ones; stage 2 runs only after
# a complete stage 1. Before phases 2 and 3 a one-trial interruption run
# "primes" the GLS10: it enables sonar if the GLS10 kept it off, which the
# campaign and long run cannot do themselves.
#
# Needs SRC and CANDIDATE set, a fresh `sudo -v`, and the dialout group
# (`newgrp dialout`). Press Ctrl+C once to stop: the current runner shuts
# down cleanly and no later phase starts.
set -u
: "${SRC:?Set SRC to the qualification checkout}" "${CANDIDATE:?Set CANDIDATE to its full SHA}"
IFACE=${IFACE:-eno2}
LONG_HOURS=${LONG_HOURS:-4}
PY="$SRC/.venv/bin/python"
HW="$SRC/tests/hardware"
ROOT="$SRC/testing_results/overnight-$(date +%Y%m%d-%H%M)"
LOG="$ROOT/overnight.log"

if ! sudo -n true 2>/dev/null; then echo "Run sudo -v first." >&2; exit 1; fi
if ! id -nG | grep -qw dialout; then echo "Run newgrp dialout first." >&2; exit 1; fi
mkdir -p "$ROOT"

note() { echo "$(date -Is) $*" | tee -a "$LOG"; }

# The campaign and long run need sudo again when they stop, hours later.
( while sleep 60; do sudo -n -v 2>/dev/null || echo "$(date -Is) sudo refresh failed" >> "$LOG"; done ) &
KEEP_SUDO=$!
STOPPED=0
trap 'STOPPED=1' INT TERM
trap 'kill "$KEEP_SUDO" 2>/dev/null' EXIT

# phase NAME COMMAND...: run one step unless stopped; returns its exit code.
phase() {
    local name=$1 rc
    shift
    if [ "$STOPPED" = 1 ]; then note "SKIP $name (stopped)"; return 130; fi
    note "START $name"
    "$@"
    rc=$?
    note "END $name exit=$rc"
    return "$rc"
}

interruptions() {
    local name=$1
    shift
    phase "$name" "$PY" "$HW/gls10_interruptions.py" --source "$SRC" --commit "$CANDIDATE" \
        --interface "$IFACE" --results "$ROOT/$name" --hardware-ready "$@"
}

prime() { interruptions "prime-$1" --scenarios blackout --durations 0.5; }

note "Overnight run on $CANDIDATE, interface $IFACE, results in $ROOT"

interruptions interruptions --durations 0.5,2,5,8,10,12,30 --repeat 2

campaign() {
    phase "campaign-stage-$1" "$PY" "$HW/gls10_campaign.py" --source "$SRC" --commit "$CANDIDATE" \
        --interface "$IFACE" --results "$ROOT/campaign" --stage "$1" --hardware-ready
}
prime campaign-1
if campaign 1; then
    prime campaign-2
    campaign 2
else
    note "SKIP campaign-stage-2 (stage 1 incomplete)"
fi

prime long-run
phase long-run "$PY" "$HW/gls10_long_run.py" --source "$SRC" --commit "$CANDIDATE" \
    --interface "$IFACE" --output "$ROOT/long-run" --hours "$LONG_HOURS" --hardware-ready

note "Finished. Summaries:"
for summary in "$ROOT"/*/summary.txt; do
    { echo; echo "== ${summary#"$ROOT"/}"; cat "$summary"; } >> "$LOG"
done
note "See $LOG"
