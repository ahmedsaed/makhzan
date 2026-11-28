# The home server's AMD card: the core cap (2026-11-28)

The home server's RX 470/570 4 GB gets its extra power through a SATA adapter on the original
320 W supply, which has no PCIe cable. Under full load the card draws about 85–90 W, its own
power limit. What trips the supply is the **step from idle to full load at the higher core
states**, where the core voltage is higher: the first request of a window. The server then
hard-resets, with no kernel message. The proper fix is hardware (a supply with a PCIe 6-pin
connector); until then the core is capped in software.

## What changed

Until 2026-11-28 the card was held in **manual** power mode with core levels 0–2 (753 MHz) by
the udev rule `99-amdgpu-clock-limit.rules` (`kev-llamacpp.md`, "Clock-state limit"). Since then
it runs in **automatic** mode with its top core states rewritten through OverDrive:

- the kernel option `amdgpu.ppfeaturemask=0xfff7ffff` (the default mask plus OverDrive);
- `ml/deploy/home-server/amdgpu-power-cap.sh`, run at every boot by
  `99-amdgpu-power-cap.rules`, sets `auto`, writes core states 3–7 to **753 MHz / 824 mV** in
  `pp_od_clk_voltage`, commits and checks the result, and logs to the journal
  (`journalctl -t amdgpu-power-cap`). If the OverDrive table is missing or the write does not
  take, it falls back to the old manual rule, so the card is never left uncapped.

The router's guard (`llamacpp-guard.sh`) and the worker's check at every load
(`judges.check_clock_limit`) accept either state: `auto` with every `OD_SCLK` state at most
753 MHz / 824 mV, or `manual`. Anything else refuses. The install steps are in the home-server
README.

## The tests behind it

Replays of a 3,607-token pplx request (`pplx-flash-v1.3-Q4_K_S`, the router's preset settings),
each from an idle card, 20 s apart, power sampled every 0.1 s (an averaging sensor, so the
sub-second spike itself is not visible). Memory always at its stock 300 / 1,650 MHz.

| Setting | Result |
|---|---|
| automatic, core capped at 753 MHz / 824 mV, applied at boot | **10/10 survived**, 16.0 s each, avg 78 W, peak 88 W, core never above 753 MHz |
| old manual rule (core levels 0–2) | 3/3 survived, avg 79 W, peak 85 W |
| automatic, core capped at 1,022 MHz / 943 mV | GPU crashed (kernel GPU reset) on request 2 |
| automatic, core capped at 1,078 MHz / 993 mV | whole server reset at the start of the load |
| automatic, stock core, memory capped at 1,000 MHz | whole server reset at the start of the load |

- **The core clock and voltage are the lever.** Capping the memory does not help, and the old
  manual rule did not hold the memory low either (it ran at 1,650 MHz).
- **The cap costs pplx almost nothing:** 16.0 s per request at 753 MHz, against 15.5 s at
  1,022 MHz.
- **The rest of the system is not the trigger.** A whole-system stress test without pplx (CPU on
  8 threads, memory, disk, GPU compute at 85 W, 8 ↔ 85 W bursts) did not reset the server.
- **Do not raise the cap on this power feed.** At 1,022 MHz the GPU crashed at its own stock
  voltage, which points at the supply sagging, not at aggressive settings.

## The video engine is not capped

The OverDrive table caps the core states, not the video engine's own voltage. Measured under the
cap on an idle card: a full-speed VAAPI HEVC decode in the Jellyfin container lifted the core
rail to **1,150 mV** for its ~2 s, and a real-time (`-re`) decode held 900 mV for 20 s. Full-speed
decodes (Jellyfin's trickplay, fast transcodes) can still reach 1,150 mV, the voltage at which
full compute reset the server at 05:05 on 2026-11-28. So the worker's voltage guard
(`max_vddgfx_mv` = 1,050 mV, `worker.md`, "The card's voltage") and the windows' timing stay the
protection against video-engine overlap. A real-time decode (900 mV) and the memory's 1,650 MHz
state, which needs 950 mV on the same rail under load, stay under the limit. It was 1,000 mV until
2026-11-29, when the validation runs on the card showed single 0.2 s samples during our own compute
at up to 1,018 mV (5 of about 9,000 above 960 mV); the owner raised it to 1,050, still well below
the 1,150 mV of a full-speed decode.

The tests, their scripts and 0.1 s power samples were run by the owner with another session on
the server (outside this repository).
