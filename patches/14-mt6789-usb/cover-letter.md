Subject: [PATCH 0/10] usb: musb: mediatek: MT6789 support, OTG fixes and runtime PM
To: Greg Kroah-Hartman, Bin Liu (MUSB); Chunfeng Yun, Min Guo (MediaTek USB/T-PHY); Vinod Koul, Neil Armstrong (phy); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: linux-usb, linux-phy, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-8: nothing; DT patches 9-10: the MT6789 dtsi series and the MT6375 series (the role switch links to its USB-C connector)

This enables the MUSB dual-role USB 2.0 port of the MediaTek MT6789 (Helio
G99) on the Daylight DC-1 tablet (MT8781, an MT6789 variant), whose
USB-C port is managed by an MT6375 TCPC.

On the DC-1, VBUS does not reach the U2 PHY's session detection, so MUSB
never saw a valid session; the T-PHY gets an optional property to force
the VBUS session signals (patches 2-3). The MUSB binding gains a graph
port, since the role switch could only be described with a connector
child (patch 1).

Patches 4-8 fix MUSB on MediaTek and can be picked up separately from the
MT6789 enablement; patch 7 carries a Fixes: tag for the original glue. 4: the host session was started while the PHY still
reported a B-device. 5: in OTG mode only the gadget driver started MUSB,
so a host role set with no gadget bound ran with interrupts masked
(exports musb_start()). 6: rebinding a configfs gadget restarted the
controller as a B-device and dropped the host session. 7: the glue's exit
dropped the core's runtime PM reference a second time and disabled clocks
its probe had enabled; a plain fix for every MediaTek MUSB SoC. 8: runtime
and system PM in the glue, so the clocks are gated while the controller
is suspended; otherwise the USB MAC clock and USBPLL block the SoC's deep
sleep. Patches 5 and 6 change MUSB core behaviour shared by all glue
layers.

Patches:
  1. dt-bindings: usb: mediatek,musb: Add MT6789 and a graph port
  2. dt-bindings: phy: mediatek,tphy: Add MT6789 and forced VBUS-valid
  3. phy: mediatek: tphy: Optionally force the VBUS session signals
  4. usb: musb: mediatek: Set the PHY mode before starting a session
  5. usb: musb: mediatek: Start the controller for the host role
  6. usb: musb: gadget: Leave a host session alone on gadget (un)binding
  7. usb: musb: mediatek: Balance runtime PM and clocks on removal
  8. usb: musb: mediatek: Gate the clocks while the controller is suspended
  9. arm64: dts: mediatek: mt6789: Add the USB controller
 10. arm64: dts: mediatek: mt8781-daylight-dc1: Enable USB

Testing: W=1, dt_binding_check (musb, tphy), dtbs_check 0, checkpatch
--strict clean. On the DC-1: device mode on a Mac at 480 Mbit/s with ECM
networking and SSH over USB; host mode with a hub chain, USB Ethernet and
a card reader, also with the hub attached at boot (enumerated through the
gadget rebind); unplugging disconnects all devices; device mode works
again afterwards. With the role set to none the controller and glue
runtime-suspend and the USB clock and USBPLL turn off; s2idle reaches the
SPM's deep-sleep steps, and USB works after resume. DMA (Inventra) works
without a patch.

Credit: the forced VBUS session bits come from the dc-1-pmos community's
T-PHY patch (github.com/denysvitali/dc-1-linux-kernel).

Open questions for reviewers: mediatek,force-vbus-valid on the T-PHY port
describes board wiring (VBUS goes to the TCPC, not to the PHY); is the
T-PHY the right place for it, or should it live elsewhere?

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
