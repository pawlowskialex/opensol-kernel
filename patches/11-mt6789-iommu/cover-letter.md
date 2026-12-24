Subject: [PATCH 0/7] iommu/mediatek, memory: mtk-smi: Add MT6789 support
To: Yong Wu (MediaTek IOMMU/SMI); Joerg Roedel, Will Deacon, Robin Murphy (iommu); Krzysztof Kozlowski (memory); Rob Herring, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: iommu, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-6: nothing; DT patch 7: the MT6789 clock, power-domain and dtsi series

This series adds the MediaTek MT6789 (Helio G99) multimedia IOMMU and SMI,
which the display needs for DMA. Tested on the Daylight DC-1 tablet
(MT8781, an MT6789 variant).

The M4U is MT8186's design. SMI common follows MT6893 (bus_sel plus the
vendor init registers), and the larbs are of the MT6893 generation with
MT6789 outstanding-transaction tables. The DT patch adds the display SMI
and the two display larbs.

Patches 5 and 6 are generic mtk_iommu changes and can be picked up on
their own. The IOMMU core installs a device's direct mappings before the
domain is attached, while mtk_iommu_map() and mtk_iommu_iova_to_phys()
dereference the not yet allocated page table, so any device with an
IOMMU_RESV_DIRECT region crashes the kernel at probe (patch 5). Patch 6
collects reserved regions from the device tree (iommu-addresses), as other
IOMMU drivers do; the DC-1 uses that to keep the bootloader's splash
identity-mapped until the display driver takes over the overlay engine.

Patches:
  1. dt-bindings: memory: mediatek: Add MT6789 SMI
  2. dt-bindings: iommu: mediatek: Add MT6789 multimedia IOMMU
  3. memory: mtk-smi: Add MT6789 support
  4. iommu/mediatek: Add MT6789 support
  5. iommu/mediatek: Don't touch the page table before the domain is attached
  6. iommu/mediatek: Report reserved regions from the device tree
  7. arm64: dts: mediatek: mt6789: Add the display SMI and IOMMU

Testing: W=1 build of mtk_iommu.o and mtk-smi.o, checkpatch --strict
(only the MAINTAINERS note for the new header), dt_binding_check for the
three schemas, dtbs_check 0. On the DC-1 the IOMMU binds both display
larbs with nothing deferred and the boot display is undisturbed; with the
display DMA through the IOMMU and the splash identity-mapped, 8 boots
showed zero faults (without the mapping, up to 10 faults per boot).

Credit: the SoC tables come from the dc-1-pmos community port
(github.com/denysvitali/dc-1-linux-kernel), which cites the vendor MT8781
kernel. The port header is new and dual-licensed GPL-2.0-only OR
BSD-2-Clause.

Open questions for reviewers: the MT6789 data leaves PGTABLE_PA_35_EN off,
unlike MT8186; whether MT6789's M4U supports it is unverified.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
