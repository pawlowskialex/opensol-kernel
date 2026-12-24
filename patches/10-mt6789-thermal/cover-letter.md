Subject: [PATCH 0/10] cpufreq/thermal: mediatek: Add MT6789 CPU frequency scaling and LVTS
To: Viresh Kumar, Rafael J. Wysocki (cpufreq); Daniel Lezcano, Zhang Rui, Lukasz Luba (thermal); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: Hector Yuan; Balsam CHIHI; linux-pm, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-7: nothing; DT patches 8-9: the MT6789 dtsi series, and the GPU node (MT6789 GPU series) for the GPU cooling map

This series adds CPU frequency scaling and LVTS thermal sensors for the
MediaTek MT6789 (Helio G99), tested on the Daylight DC-1 tablet (MT8781,
an MT6789 variant).

cpufreq-hw: MT6789 has the known layout except for the transition latency
register, which sits at +0x114. LVTS: 13 sensors on four controllers;
the efuse holds a count_rc per controller, and EDATA is scaled with it.
The generic MT8195 conversion formula applies and mainline's default
sampling intervals work, so no per-SoC timing fields are added. The DT
adds 13 thermal zones: CPU and GPU zones are passive at 85 C mapped to the
cluster's cpufreq or the GPU devfreq cooling device, every zone is
critical at 113.5 C.

Patches 5 and 6 are a generic LVTS fix and can be picked up on their own
(they apply and build on plain v7.4-rc2); patch 5 only moves the
controller programming into helpers, without functional change: when the LVTS domain loses power in
suspend, the controllers resume with reset values and every zone returns
-ENODATA, so throttling and the critical trip are gone after the first
suspend. It reruns the register programming on resume and drops the
cached thresholds so the thermal core rewrites them. It affects every SoC
whose LVTS domain can lose power in suspend.

Patch 7 is another generic LVTS fix (Fixes: f5f633b18234): the driver
wrote the configuration commands back to back without waiting for the
controller's device-access bit, so a command could be lost and the probe
failed with -EIO now and then (2 of about 60 boots here), leaving the
system without thermal zones. It now polls the bit after each command,
as MediaTek's downstream driver does.

Patches:
  1. dt-bindings: cpufreq: mediatek-hw: Add MT6789
  2. cpufreq: mediatek-hw: Add MT6789 support
  3. dt-bindings: thermal: mediatek: lvts: Add MT6789
  4. thermal/drivers/mediatek/lvts: Add MT6789 support
  5. thermal/drivers/mediatek/lvts: Split out the controller programming
  6. thermal/drivers/mediatek/lvts: Reprogram the controllers on resume
  7. thermal/drivers/mediatek/lvts: Wait for each configuration command
  8. arm64: dts: mediatek: mt6789: Add CPU frequency scaling
  9. arm64: dts: mediatek: mt6789: Add LVTS thermal sensors and zones
  10. arm64: dts: mediatek: mt8781-daylight-dc1: Describe the CPU supplies

Testing: on the DC-1 both policies come up with schedutil and a 1 us
transition latency; a fixed loop pinned to one CPU slows by 4.1x on CPU0
(expected 4.0x) and 3.06x on CPU6 (expected 3.03x) from max to min
frequency. EDATA equals count_r * count_rc >> 14 as computed (within
0.3 % of the bootloader's own RC measurement); idle zones read 31-34 C
against 30-33 C under the bootloader's setup. CPU loads heat the matching
cluster sensors; a GPU load heats the GPU zone (with soc2) most. Patches 5-6: three 60 s
s2idle cycles at the deepest SPM level, all 13 zones read after every
resume, OFFSETH/OFFSETL identical to the fresh-boot values; checkpatch
--strict and W=1 clean at each of them. In daily use since 2026-11-14 (10/10 reboots in
acceptance). Patch 7: 50 reboots without a probe failure (all
14 zones each time; the failure rate before was about 1 in 30), three
deep s2idle cycles clean.

Credit: the register layouts, init commands and calibration layout come
from the dc-1-pmos community port (github.com/denysvitali/dc-1-linux-kernel);
every value was re-read on the device.

Open questions for reviewers: lvts_ctrl_configure() computes
LVTS_CALSCALE_CONF but never writes it, so CALSCALE is 0 after the reset
on every SoC (the MT6789 bootloader leaves 0x300). Not changed here; is
that intended?

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
