# 01: MT6789 / Daylight DC-1 bindings

Generator: `make-m1-bindings.py`, run in a worktree at v7.4-rc2; the branch
`opensol/01-mt6789-bindings` is taken as it is by the integration
(`docs/building.md` "Changing a patch"). 13 patches:

1. vendor prefix `daylight` (Daylight Computer Co.)
2. board compatible (`daylight,dc1`, `mediatek,mt8781`, `mediatek,mt6789`)
3–11. MT6789 compatibles for the system timer, UART, watchdog, I²C, efuse,
   MMC, pwrap, UFS host (plus its reset description) and UFS PHY
12–13. the MT6789 UFS and MMC clocks (2026-11-15, needed once unused clocks
   are switched off)

State: checkpatch / dt_binding_check clean; used by 05 and hardware-tested
with it. Review of 2026-11-22, open:
squash 10+12 and 8+13 (a compatible with its constraints), split the generic
`resets` text out of 10, let 13 extend the mt2712 `if:` block instead of
copying it, add `mediatek,mt6789-keypad`, and send 3–11 per subsystem (only
1–2 go with 05).
