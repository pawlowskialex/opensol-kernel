# MT7902 over SDIO: what the vendor host driver does that mt76 doesn't (2026-11-17)

Desk research only: no device access and no kernel build. The question is
why the MT7902 never deep-sleeps under mt76 (`D2HRM1R` never reads
`0x77889901`, ready 56–353 µs after driver own, ≈27 mA whenever it is
powered: awake, in s2idle, and with Wi-Fi + BT rfkill-blocked).

Legend: **[V]** verified in the source; **[I]** inferred.

## Sources (downloaded to `/tmp/vendorsdio/`, nothing executed)

- **onn 12" Tablet Pro GPL** `onn-oss/mediatek_kernel_modules`, branch
  `onn12TabletPro-14-UP1A.231005.007-07211341`.
  - `connectivity/wlan/core/gen4-mt79xx/`: its `Android.mk` builds
    **`wlan_mt7902_sdio_mt6789`** + `wlan_sdio_reset`, exactly the
    DC-1 stock module names [V]. The power path is the same code as
    `hmtheboy154/gen4-mt7902`.
  - `connectivity/bt/linux_v2/` is `btmtk_sdio_unify`.
  - Short URL prefix used below: `W` =
    `https://github.com/onn-oss/mediatek_kernel_modules/blob/onn12TabletPro-14-UP1A.231005.007-07211341/connectivity/wlan/core/gen4-mt79xx/`,
    `B` = the same with `connectivity/bt/linux_v2/`.
- **Daylight's own stock kernel** (new find):
  `makedaylight/android_kernel_5.10_daylight_mt6789`, branch
  `daylight/mt6789_t_13.0_daylight_dc_1`. It has `drivers/mmc/host/mtk-sd.c`
  and `arch/arm64/boot/dts/mediatek/jagar.dts`. Prefix `D` =
  `https://github.com/makedaylight/android_kernel_5.10_daylight_mt6789/blob/daylight/mt6789_t_13.0_daylight_dc_1/`.
- **Mainline** `torvalds/linux` master `666539eecdf4`. Prefix `M` =
  `https://github.com/torvalds/linux/blob/666539eecdf4/drivers/`.
- Stock DT: `device-data/factory/dtbo_a-overlay.dts`.
- Not needed: Amazon MT8188. The onn tree is the exact stock module.

## Ranked differences

### 1. Deep-sleep enable ("KeepFullPwr 0") reaches the firmware differently [code V, effect I]

- **Vendor:**
  - At probe it sends **every wifi.cfg key** to the firmware with
    `CMD_ID_GET_SET_CUSTOMER_CFG` (0x70, `CMD_HEADER`/`CMD_FORMAT_V1`
    string items, 4 per command): `W/os/linux/gl_init.c#L5282` →
    `W/common/wlan_lib.c#L9089` (`wlanFeatureToFw`, sends at #L9173 and
    #L9222).
  - The stock `wifi.cfg` has `KeepFullPwr 0` (line 61) and
    `MobileLikeSuspend 1`.
  - When the vendor uses `CHIP_CONFIG` (0xCA) for KeepFullPwr, it sets the
    message size: `u2MsgSize = 13` (`W/mgmt/twt_req_fsm.c#L620`); the
    generic setter does the same at `W/os/linux/gl_wext_priv.c#L9541`.
- **mt76:** only `MCU_CE_CMD(CHIP_CONFIG)` with `data_size` left at **0**,
  `type` 0, no response checked (`M/net/wireless/mediatek/mt76/mt76_connac_mcu.c#L2044-L2064`).
  This one command is the only deep-sleep switch, at init
  (`mt7921/init.c#L167`) and in suspend (`mt7921/sdio.c#L232`). The newer
  UNI-firmware driver mt7925 sends it as `MCU_UNI_CMD(CHIP_CONFIG)`, tag
  `UNI_CHIP_CONFIG_CHIP_CFG` (2), with `data_size = strlen + 1`
  (`M/net/wireless/mediatek/mt76/mt7925/mcu.c#L1139-L1161`).
- **Why it fits:** the linux-firmware MT7902 build speaks the UNI command
  set (it needs `UNI DEV_INFO`). If it reads the CE chip-config string by
  `data_size`, deep sleep is never enabled anywhere. That would explain all
  three failing cases: awake, s2idle and rfkill [I].
- **Test** (debug kernel; read the dslp counters and `lp_event` from item 2):
  1. In `mt76_connac_mcu_chip_config()` set
     `.data_size = cpu_to_le16(strlen(cmd))`.
  2. If that doesn't help: for `is_mt7902()`, send the mt7925 layout
     (`{u8 rsv[4]; le16 tag=2; le16 len; struct mt76_connac_config}` via
     `MCU_UNI_CMD(CHIP_CONFIG)`).
  3. If that doesn't help: send the vendor path, `MCU_CE_CMD` 0x70 (add an
     enum entry `= 0x70`). The payload is the non-packed `CMD_HEADER`
     (assumes arm64 C ABI) [I]:
     - `u32 ver=0`, `u32 type=1` (SET), `u8 itemNum=1`, pad, `u16 bufLen=68`
       at offset 10, then 272 bytes from offset 12;
     - item 0 = `{u8 itemType=3 (STR), u8 strLen=11, u8 valLen=1, u8 rsv,
       char key[32]="KeepFullPwr", char val[32]="0"}`
       (`W/include/wlan_lib.h#L377-L392`).

   Optionally confirm that the parser runs at all: send
   `MCU_CE_QUERY(CHIP_CONFIG)` with `type=3` (ASCII; the vendor's get path
   is `gl_wext_priv.c#L9651`), wait for the reply and log the returned
   string.

### 2. The vendor gives firmware own only when the firmware asks ("sleepy" event) [code V, effect I]

- **Vendor:**
  - `halSetFWOwn` returns without doing anything unless
    `fgWiFiInSleepyState` or `fgForceFwOwn` (suspend) is set
    (`W/os/linux/hif/sdio/hal_api.c#L763`).
  - Every pass of the HIF thread clears the flag
    (`W/common/wlan_lib.c#L5519`, `wlanAcquirePowerControl`, called at
    `W/os/linux/gl_kal.c#L4180`). It is set again only by the firmware's
    unsolicited `EVENT_ID_SLEEPY_INFO` (0x07, `ucSleepyState=1`):
    `W/nic/nic_cmd_event.c#L4957-L4973` → `gl_kal.c#L5415`, `#L4228`.
  - So on stock every SDIO firmware own is a reply to that event. No host
    timer is involved.
- **mt76:** gives firmware own on its own idle timer. It already parses the
  same event (`MCU_EVENT_LP_INFO` = 0x07) but only traces it
  (`M/net/wireless/mediatek/mt76/mt7921/mcu.c#L236-L247`, tracepoint
  `mt792x:lp_event`). The UNI form (`UNI_EVENT_ID_SLEEP_NOTIFY` = 0x0b) is
  dropped silently (`mt7921/mcu.c` `mt7921_mcu_uni_rx_unsolicited_event`).
- **Test** (no patch):
  - `echo 1 > /sys/kernel/tracing/events/mt792x/lp_event/enable`, then watch
    awake and idle with the screen blanked.
  - Add one `dev_info`/counter for a UNI unsolicited `eid == 0x0b`.
  - **Never `state=1`**: the firmware never considers itself able to sleep.
    Look at item 1 (KeepFullPwr) or at another subsystem holding it.
  - **`state=1` seen but still no DSLP marker**: the problem is after the
    handshake (board clock or similar).
  - Repeat after each item-1 variant.

### 3. Bluetooth stays in driver own while hci0 is up [code V, effect I/secondary]

- **Vendor BT:**
  - Returns the BT function to firmware own **30 ms** after every access:
    `B/sdio/btmtksdio.c#L356-L361` and `#L396-L397`, `FW_OWN_TIMEOUT 30`
    (`B/include/sdio/btmtk_sdio.h#L132`), work in `#L225-L334`.
  - For the MT7902 it uses **no mailbox**: `patched = 1` only for the
    MT7961 (`#L1953-L1954`, `#L2562-L2563`).
- **Mainline:** `mt7902_data.pm_runtime_supported = false`
  (`M/bluetooth/btmtksdio.c#L69-L74`; commit 7f2c3c49ba0d "Runtime PM is not
  yet supported"), so runtime PM is never enabled (`#L1226-L1243`). BT is
  returned only on close (`#L796`) and in system suspend (`#L1570-L1585`).
- **Why it is secondary:** the shared chip cannot sleep while BT holds
  driver own, but the rfkill-both and s2idle runs had BT in firmware own
  and still showed no marker. So this matters for awake power with BT up,
  and is not the whole cause.
- **Test:** set `pm_runtime_supported = true` for the MT7902 (keep
  `lp_mbox_supported = false`, which matches the vendor). Then check
  `/sys/bus/sdio/devices/*:2/power/runtime_status` = suspended and the
  dslp counters with BT on.

### 4. SDIO host clock: no difference from stock [V]

- **Mainline `mtk-sd`:** without an `sdio_wakeup` EINT it takes
  `pm_runtime_get_noresume` when the SDIO IRQ is claimed
  (`M/mmc/host/mtk-sd.c#L1738-L1779`) and sets `MSDC_CFG_CKPDN` (free-running
  clock, `#L1096`, `#L1898`). So MSDC1 clocks the card continuously while
  awake.
- **Stock does the same:**
  - Its `mtk-sd.c` time-shares DAT1 as an EINT (`state_eint`) only with
    `cap-sdio-async-int` (`D/drivers/mmc/host/mtk-sd.c#L4367-L4368`,
    `#L4462-L4476`), and `jagar.dts` has it **commented out**
    (`D/arch/arm64/boot/dts/mediatek/jagar.dts#L1130`). Without it, it also
    does `pm_runtime_get_noresume` (`mtk-sd.c#L2140-L2146`).
  - `clk-auto-power-down` is set only on mmc0, so `msdc_set_mclk` sets
    CKPDN for mmc1 too (`#L1198-L1212`).
  - The shipped dtbo agrees (no `cap-sdio-async-int`).
- In s2idle mainline force-suspends MSDC (`mtk-sd.c#L3366-L3373`), which
  gates the clock, and there was still no marker.
- Optional experiment only: clear MSDC1 `MSDC_CFG` bit 1 (0x11240000) while
  awake. Risk: lost SDIO interrupts.

### 5. Suspend handshake details [V, low]

- **Vendor:**
  - Sends legacy `CMD_ID_HIF_CTRL` (0xF6), then waits for
    `EVENT_HIF_CTRL` → `PRE_SUSPEND_DONE`
    (`W/os/linux/hif/sdio/sdio.c#L628-L638`, `hal_api.c#L3482-L3506`).
  - Then `WHLPCR_INT_EN_CLR` (`sdio.c#L640`) and forced firmware own
    (`#L642`).
  - `halSetFWOwn` also skips firmware own while interrupts are pending
    (`hal_api.c#L770`). It treats "still driver own right after
    `FW_OWN_REQ_SET`" as a failure (`include/nic/hal.h#L669-L683`).
- **mt76:** UNI `HIF_CTRL`, waits for the reply
  (`mt7921/sdio.c#L246`), and no `INT_EN_CLR` before
  `mt7921s_mcu_fw_pmctrl` (`mt7921/sdio_mcu.c#L136-L175`).
- **Test:** write `WHLPCR_INT_EN_CLR` before `mt792x_mcu_fw_pmctrl()` in
  `mt7921s_suspend` and log the `HIF_CTRL` reply. This matters for s2idle
  only, so it cannot explain the awake case.

### 6. WHIER [V, low]

- **mt76** enables only RX0/RX1/TX_DONE (`M/net/wireless/mediatek/mt76/sdio.c#L261-L264`).
- **Vendor** also enables ABNORMAL and D2H software interrupts 8–31
  (`W/include/nic/mt66xx_reg.h#L844-L857`, set at `hal_api.c` `halDevInit`).
- So firmware SER and assert notices go unseen. Not a sleep mechanism.

## Ruled out or not host-side [V]

- **Wi-Fi mailbox ACK:** `CONFIG_SUPPORT_MAILBOX_ACK=n` for the MT7902 over
  SDIO (`W/Makefile#L392`). This matches our patch 1.
- **No host clock, 32 kHz, oscillator or CONN_INFRA sleep setup** exists for
  the MT7902 in the vendor host code (`W/chips/mt7902/mt7902.c`: only DMA,
  patch download and debug). So a missing sleep clock would be a board or
  firmware matter.
- **`wlan_sdio_reset`** looks for `mediatek,mtk-wifi-reset` and
  `mtk-wifi-power` (`W/reset/reset_hif.c#L41-L60`). The stock DT has
  neither, so the module is inert on the DC-1.
- **`mediatek,mediatek_wifi_ctrl` EINT 21** is the WoWLAN IRQ only, enabled
  in suspend (`W/os/linux/hif/sdio/sdio.c#L644-L660`). It is not a
  "chip may sleep" line.
- **`state_eint`/`state_dat1`** are used only with `cap-sdio-async-int`,
  which is off on stock (item 4).
- **Init commands:**
  - `RadioCtrlEn` (radio-off command) defaults to off
    (`W/common/wlan_lib.c#L8106`).
  - `MobileLikeSuspend` only changes the WoW filter (`gl_kal.c#L8210`).
  - The PS profile (`CMD_ID_POWER_SAVE_MODE` 0x05) is per BSS, as in mt76.
- **BT patch:** the vendor Wi-Fi driver co-downloads it before the Wi-Fi RAM
  code (`W/chips/common/fw_dl.c#L2376`). Mainline loads it in btmtksdio
  setup, so make sure `hci0` was brought up once (dmesg "Device setup")
  before tests.

## Caveat on the evidence [I]

`D2HRM1R == 0x77889901` is checked by the gen4m host
(`W/os/linux/hif/sdio/hal_api.c#L580-L582`). mt76 never reads it, and the
linux-firmware MT7902 build (UNI, mt76 line) may not write it. The ≈27 mA
and the µs-fast ready time are the stronger evidence.

Extra probe that works in firmware own: the vendor reads the WF MCU PC
through SDIO debug registers after a failed driver own
(`hal_api.c#L428` → `W/chips/mt7902/dbg_mt7902.c#L782-L826`):
- write `0x48 = 1`;
- `0x44`: set bit 31, clear bits 30 and 29, bits [21:16] = 0x3F;
- read `0x40` repeatedly.

A PC that keeps changing during seconds of firmware own means the WF MCU is
running.
