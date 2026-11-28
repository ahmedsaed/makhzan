#!/bin/sh
# The llama.cpp router's entrypoint (compose.yml, service "llamacpp"): it refuses to start unless
# the AMD card's core is capped, then runs llama-server with the arguments given.
#
# Why: at its higher core clocks and voltages the card's power feed (a SATA adapter on the
# original 320 W supply) sags on the step from idle to full load and hard-resets the whole server
# (docs/ai/gpu-power-cap.md). The host caps the core one of two ways (amdgpu-power-cap.sh, run by
# the udev rule 99-amdgpu-power-cap.rules at every boot):
#   - automatic mode, with OverDrive rewriting core states 3-7 to 753 MHz / 824 mV. Accepted only
#     if every OD_SCLK state in pp_od_clk_voltage is at most MAX_MHZ and MAX_MV.
#   - its fallback, manual mode with core levels 0-2. sysfs cannot show that mask, so "manual" is
#     necessary, not sufficient: the script writes both together.
# Any other mode, or an unreadable or uncapped OverDrive table, refuses. Containers see the host's
# /sys read-only, and both files are world-readable, so the check needs no mount.
#
# A refusal is an exit, which `restart: unless-stopped` repeats: a restart loop with this
# message in `docker compose logs llamacpp`, never an uncapped card.
# GUARD_SYSFS and LLAMA_SERVER exist for the tests only; compose sets neither.
# The worker checks the same at every load (makhzan_ml.worker.judges.check_clock_limit).
set -u
MAX_MHZ=753
MAX_MV=824

# True when the OverDrive table ($1) lists at least one core state and none above the cap. Every
# non-blank line under OD_SCLK must be exactly "N:   MHZMHz   MVmV" (no leading space, no CR):
# anything else fails, as in judges.od_sclk_states, so the router and the worker agree.
od_capped() {
  [ -r "$1" ] || return 1
  awk -v mhz="$MAX_MHZ" -v mv="$MAX_MV" '
    /^OD_SCLK:/ { s = 1; next }
    /^[A-Z_]+:/ { s = 0 }
    s && NF {
      if ($0 !~ /^[0-9]+: +[0-9]+MHz +[0-9]+mV$/) { bad = 1; next }
      n++; f = $2; v = $3; sub(/MHz$/, "", f); sub(/mV$/, "", v)
      if (f + 0 > mhz || v + 0 > mv) bad = 1
    }
    END { exit (n > 0 && !bad) ? 0 : 1 }' "$1"
}

found=0
for f in "${GUARD_SYSFS:-/sys}"/class/drm/card*/device/power_dpm_force_performance_level; do
  [ -r "$f" ] || continue
  found=1
  mode=$(cat "$f")
  case "$mode" in
    manual) ;;
    auto)
      od="${f%/*}/pp_od_clk_voltage"
      if ! od_capped "$od"; then
        echo "llamacpp-guard: $f reads 'auto' but $od is missing, unreadable or has a core" \
          "state above ${MAX_MHZ} MHz / ${MAX_MV} mV: the power-cap udev rule" \
          "(99-amdgpu-power-cap.rules) is not applied. Refusing to start." >&2
        exit 1
      fi
      ;;
    *)
      echo "llamacpp-guard: $f reads '$mode', neither 'auto' with the OverDrive cap nor" \
        "'manual': the power-cap udev rule (99-amdgpu-power-cap.rules) is not applied." \
        "Refusing to start." >&2
      exit 1
      ;;
  esac
done
if [ "$found" = 0 ]; then
  echo "llamacpp-guard: no AMD card's clock mode found under ${GUARD_SYSFS:-/sys}/class/drm." \
    "Refusing to start." >&2
  exit 1
fi
exec "${LLAMA_SERVER:-/app/llama-server}" "$@"
