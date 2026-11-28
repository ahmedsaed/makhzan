#!/bin/sh
# Cap the RX 470 core at state 2 (753 MHz / 824 mV) while keeping automatic power management.
#
# Why: the card gets its extra power through a SATA adapter on the 320 W supply. At its higher core
# states the sudden step from idle to full load (the first pplx request) makes the supply sag: the GPU
# crashes at 1022 MHz and the whole server resets at 1078 MHz and above (tested 2026-11-28). At 753 MHz
# it survives, and pplx is only about 4% slower. Memory clocks stay stock.
# Needs the kernel option amdgpu.ppfeaturemask=0xfff7ffff (OverDrive). Without it this falls back to
# the old manual rule (core levels 0-2), so the card is never left uncapped.
D=${1:-/sys/class/drm/card1/device}
OD=$D/pp_od_clk_voltage
TAG=amdgpu-power-cap
if [ ! -w "$OD" ]; then
  echo manual > "$D/power_dpm_force_performance_level"
  echo "0 1 2" > "$D/pp_dpm_sclk"
  logger -t $TAG "no OverDrive table at $OD: fell back to manual mode, core levels 0-2"
  exit 0
fi
echo auto > "$D/power_dpm_force_performance_level"
echo r > "$OD"; echo c > "$OD"
for s in 3 4 5 6 7; do echo "s $s 753 824" > "$OD"; done
echo c > "$OD"
top=$(sed -n "/OD_SCLK/,/OD_MCLK/p" "$OD" | grep -E "^7:" | tr -s " ")
case "$top" in
  *753MHz*824mV*) logger -t $TAG "automatic mode; core states 3-7 capped at 753 MHz / 824 mV ($top)" ;;
  *) echo manual > "$D/power_dpm_force_performance_level"; echo "0 1 2" > "$D/pp_dpm_sclk"
     logger -t $TAG "OverDrive write did not take ($top): fell back to manual mode, core levels 0-2" ;;
esac
