#!/usr/bin/env python3
"""Generate the opensol U-Boot branch (MT6789 chain-loaded by LK, DC-1).

  make-uboot.py UBOOT_WORKTREE DC1_DTS_TMP LINUX_TREE

DC1_DTS_TMP is the preprocessed DC-1 devicetree source of a kernel build
(build dir arch/arm64/boot/dts/mediatek/.mt8781-daylight-dc1.dtb.dts.tmp);
LINUX_TREE the matching kernel source (binding headers, clock tables).

The worktree must be checked out (detached) at the base in uboot/BASE. The
script copies files from uboot/tree/ over it, makes the small edits to
existing files below, writes the defconfig, and commits one patch per
topic; the last commit (NOT FOR UPSTREAM: the DC-1 devicetree and binding
headers) is the only one not exported to uboot/patches/. Like the kernel
generators: never edit the branch by hand; change this script or
uboot/tree/ and regenerate.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(sys.argv[1])
DTS_TMP = sys.argv[2]
LINUX = sys.argv[3]
AUTHOR = "Alex Pawlowski <1180980+pawlowskialex@users.noreply.github.com>"


def git(*args, **kw):
    return subprocess.run(["git", "-C", WT, *args], check=True, text=True,
                          capture_output=True, **kw).stdout


def edit(path, old, new, count=1):
    p = os.path.join(WT, path)
    s = open(p).read()
    if s.count(old) != count:
        sys.exit(f"{path}: expected {count} match(es) of {old!r}, found {s.count(old)}")
    open(p, "w").write(s.replace(old, new))


def copy(rel):
    src = os.path.join(HERE, "tree", rel)
    dst = os.path.join(WT, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


def write(rel, text):
    dst = os.path.join(WT, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, "w").write(text)


def commit(subject, body):
    git("add", "-A")
    git("-c", "user.name=Alex Pawlowski", "-c", "user.email=1180980+pawlowskialex@users.noreply.github.com",
        "commit", "-q", "--author", AUTHOR, "-m", f"{subject}\n\n{body}")


CLK_COMMIT_BODY = """apmixedsys PLLs, topckgen fixed factors and muxes, and infracfg_ao
gates, converted from the Linux driver's tables. The audio dividers and
the multimedia and camera gate blocks are left out; nothing in U-Boot
uses them.

infracfg_ao is also the reset controller of the UFS host (HCI, UniPro,
crypto) and LVTS, with set/clear registers (reset-mediatek's
mediatek_reset_bind_set_clr()); banks and bits as in Linux and in the
vendor devicetree's reset table."""

# The series, in order: generic fixes and drivers first (they can be sent on
# their own), then the SoC, its clock and pin drivers and the board, which
# need the MT6789 bindings and the DC-1 devicetree from Linux. The last
# commit, NOT FOR UPSTREAM, stands in for those until they reach
# dts/upstream; uboot/patches/ is the series without it.

# --- 1: UFS host reset ---------------------------------------------------------

edit("drivers/ufs/ufs-mediatek.c", """static int ufs_mtk_hce_enable_notify(struct ufs_hba *hba,
				     enum ufs_notify_change_status status)
{
	struct ufs_mtk_host *host = dev_get_priv(hba->dev);

	if (status == PRE_CHANGE) {
""", """static void ufs_mtk_host_reset(struct ufs_hba *hba)
{
	struct ufs_mtk_host *host = dev_get_priv(hba->dev);

	if (host->hci_reset)
		reset_assert(host->hci_reset);
	if (host->crypto_reset)
		reset_assert(host->crypto_reset);
	if (host->unipro_reset)
		reset_assert(host->unipro_reset);

	udelay(110);

	if (host->unipro_reset)
		reset_deassert(host->unipro_reset);
	if (host->crypto_reset)
		reset_deassert(host->crypto_reset);
	if (host->hci_reset)
		reset_deassert(host->hci_reset);
}

static int ufs_mtk_hce_enable_notify(struct ufs_hba *hba,
				     enum ufs_notify_change_status status)
{
	struct ufs_mtk_host *host = dev_get_priv(hba->dev);

	if (status == PRE_CHANGE) {
		if (!host->unipro_lpm)
			ufs_mtk_host_reset(hba);

""")
commit("ufs: mediatek: reset the host controller before enabling it",
       """The driver looks up the HCI, UniPro and crypto resets but never uses
them. Pulse them before enabling the host controller, as Linux does in
ufs_mtk_hce_enable_notify(): a controller that the previous bootloader
left running does not come back after a plain HCE 1 -> 0 -> 1 (seen on
MT6789 behind LK: "Controller enable failed").

Fixes: 6cca3db2bd91 ("ufs: Add MediaTek UFS driver")""")

# --- 2: extlinux initrd for EFI kernels ------------------------------------------

edit("boot/pxe_utils.c", """		void *fdt = EFI_FDT_USE_INTERNAL;
		efi_status_t efi_ret;

		log_debug("using bootefi\\n");
		if (bootm_argv[3])
			fdt = map_sysmem(hextoul(bootm_argv[3], NULL), 0);

		efi_ret = efi_binary_run(buf, kernel_size, fdt, NULL, 0);""",
"""		void *fdt = EFI_FDT_USE_INTERNAL;
		void *initrd = NULL;
		size_t initrd_sz = 0;
		efi_status_t efi_ret;

		log_debug("using bootefi\\n");
		if (bootm_argv[3])
			fdt = map_sysmem(hextoul(bootm_argv[3], NULL), 0);

		/* an initrd loaded from its own file (not part of a FIT) */
		if (label->initrd && strcmp(label->kernel_label, label->initrd)) {
			initrd = map_sysmem(hextoul(initrd_addr_str, NULL), 0);
			initrd_sz = hextoul(initrd_filesize, NULL);
		}

		efi_ret = efi_binary_run(buf, kernel_size, fdt, initrd, initrd_sz);""")
commit("boot: pxe: pass the initrd to EFI kernels",
       """When the kernel of an extlinux/PXE label is a PE image, it is run with
efi_binary_run(), but the initrd the label names (already loaded to
ramdisk_addr_r) is not passed on, so Linux boots without it and fails to
mount its root. Hand it to efi_binary_run(), which installs it with the
Linux initrd LoadFile2 protocol. As for bootm, an initrd label equal to
the kernel label means the initrd is part of the kernel's FIT and has not
been loaded separately; that case is left as it is.

Fixes: 841abbc6d561 ("boot: pxe: support booting PE/COFF EFI applications")""")

# --- 3: regulator input supplies ----------------------------------------------------

edit("drivers/power/regulator/regulator_common.c", """#include <dm.h>
#include <log.h>
""", """#include <dm.h>
#include <log.h>
#include <dm/device_compat.h>
""")
edit("drivers/power/regulator/regulator_common.c", """int regulator_common_set_enable(const struct udevice *dev,
	struct regulator_common_plat *plat, bool enable)
{
	int ret;

	debug("%s: dev='%s', enable=%d, delay=%d, has_gpio=%d\\n", __func__,
	      dev->name, enable, plat->startup_delay_us,
	      dm_gpio_is_valid(&plat->gpio));

	/* Enable GPIO is optional */
	if (CONFIG_IS_ENABLED(DM_GPIO) && dm_gpio_is_valid(&plat->gpio)) {
		/* If previously enabled, increase count */
		if (enable && plat->enable_count > 0) {
			plat->enable_count++;
			return -EALREADY;
		}

		if (!enable) {
			if (plat->enable_count > 1) {
				/* If enabled multiple times, decrease count */
				plat->enable_count--;
				return -EBUSY;
			} else if (!plat->enable_count) {
				/* If already disabled, do nothing */
				return -EALREADY;
			}
		}

		if (enable && plat->off_on_delay_us)
			udelay(plat->off_on_delay_us);

		ret = dm_gpio_set_value(&plat->gpio, enable);
		if (ret) {
			pr_err("Can't set regulator : %s gpio to: %d\\n", dev->name,
			       enable);
			return ret;
		}

		if (enable && plat->startup_delay_us)
			udelay(plat->startup_delay_us);

		if (enable)
			plat->enable_count++;
		else
			plat->enable_count--;

	} else {
		ret = enable ? 0 : -ENOSYS;
	}

	return ret;
}""", """/* Switch the input supply ("vin-supply"), if the regulator has one. */
static int regulator_common_set_supply(struct udevice *dev, bool enable)
{
	struct udevice *vin;
	int ret;

	if (device_get_supply_regulator(dev, "vin-supply", &vin))
		return 0;

	ret = regulator_set_enable_if_allowed(vin, enable);
	if (ret)
		dev_err(dev, "can't %s vin-supply: %d\\n",
			enable ? "enable" : "disable", ret);

	return ret;
}

int regulator_common_set_enable(struct udevice *dev,
				struct regulator_common_plat *plat, bool enable)
{
	bool has_gpio = CONFIG_IS_ENABLED(DM_GPIO) &&
			dm_gpio_is_valid(&plat->gpio);
	int ret;

	debug("%s: dev='%s', enable=%d, delay=%d, has_gpio=%d\\n", __func__,
	      dev->name, enable, plat->startup_delay_us, has_gpio);

	/*
	 * Only the first enable and the last disable switch anything. Without
	 * an enable GPIO the regulator can't be switched off itself: enabling
	 * it always succeeds and disabling it reports -ENOSYS, as before.
	 */
	if (enable && plat->enable_count > 0) {
		plat->enable_count++;
		return has_gpio ? -EALREADY : 0;
	}
	if (!enable && plat->enable_count != 1) {
		/* If enabled multiple times, decrease count */
		if (plat->enable_count)
			plat->enable_count--;
		if (!has_gpio)
			return -ENOSYS;
		return plat->enable_count ? -EBUSY : -EALREADY;
	}

	/* The input supply is held while the regulator is on. */
	if (enable) {
		ret = regulator_common_set_supply(dev, true);
		if (ret)
			return ret;
	}

	/* Enable GPIO is optional */
	if (has_gpio) {
		if (enable && plat->off_on_delay_us)
			udelay(plat->off_on_delay_us);

		ret = dm_gpio_set_value(&plat->gpio, enable);
		if (ret) {
			pr_err("Can't set regulator : %s gpio to: %d\\n", dev->name,
			       enable);
			if (enable)
				regulator_common_set_supply(dev, false);
			return ret;
		}

		if (enable && plat->startup_delay_us)
			udelay(plat->startup_delay_us);
	}

	if (enable) {
		plat->enable_count++;
		return 0;
	}

	plat->enable_count--;
	ret = regulator_common_set_supply(dev, false);
	if (ret)
		return ret;

	return has_gpio ? 0 : -ENOSYS;
}""")
edit("drivers/power/regulator/regulator_common.h", """int regulator_common_set_enable(const struct udevice *dev,
	struct regulator_common_plat *plat, bool enable);""",
"""int regulator_common_set_enable(struct udevice *dev,
				struct regulator_common_plat *plat, bool enable);""")
edit("drivers/power/regulator/regulator_common.h", """ * The actual resource will be enabled when the counter gets to 1 coming from 0,
 * and disabled when it reaches 0 coming from 1.
""", """ * The actual resource will be enabled when the counter gets to 1 coming from 0,
 * and disabled when it reaches 0 coming from 1. The input supply
 * ("vin-supply"), if any, is enabled before and disabled after it.
""")
commit("power: regulator: common: enable the input supply",
       """Fixed and GPIO regulators ignore their "vin-supply". A regulator fed
by another one that the previous boot stage left off then stays
unpowered, although U-Boot considers it enabled.

Hold the input supply while the regulator is on: enable it before the
regulator's first enable and disable it after its last one, like any
other consumer. For that, enable_count now also counts regulators without
an enable GPIO; their return values do not change (enabling succeeds,
disabling reports -ENOSYS). regulator_common_set_enable() takes a
non-const device, as device_get_supply_regulator() needs one; its callers
pass one already.

Seen on the Daylight DC-1 (MT6789), whose microSD I/O regulator
(regulator-gpio, no enable GPIO) is fed by a PMIC LDO that the previous
bootloader leaves off: the card did not answer CMD8.""")

# --- 4: opaque a8r8g8b8 framebuffers ---------------------------------------------------

edit("include/video.h", """	VIDEO_X2R10G10B10,
};""", """	VIDEO_X2R10G10B10,
	VIDEO_A8R8G8B8,
};""")
edit("drivers/video/video-uclass.c", """			case VIDEO_RGBA8888:
				return (colours[idx].r << 24) |
				       (colours[idx].g << 16) |
				       (colours[idx].b << 8) | 0xff;
""", """			case VIDEO_RGBA8888:
				return (colours[idx].r << 24) |
				       (colours[idx].g << 16) |
				       (colours[idx].b << 8) | 0xff;
			case VIDEO_A8R8G8B8:
				return 0xff000000 |
				       (colours[idx].r << 16) |
				       (colours[idx].g <<  8) |
				       (colours[idx].b <<  0);
""")
edit("drivers/video/simplefb.c", """	} else if (strcmp(format, "a8r8g8b8") == 0 ||
		   strcmp(format, "x8r8g8b8") == 0) {
		uc_priv->bpix = VIDEO_BPP32;
		uc_priv->format = VIDEO_X8R8G8B8;""", """	} else if (strcmp(format, "a8r8g8b8") == 0) {
		uc_priv->bpix = VIDEO_BPP32;
		uc_priv->format = VIDEO_A8R8G8B8;
	} else if (strcmp(format, "x8r8g8b8") == 0) {
		uc_priv->bpix = VIDEO_BPP32;
		uc_priv->format = VIDEO_X8R8G8B8;""")
edit("common/spl/spl_upl.c", """	case VIDEO_RGBA8888:
	case VIDEO_X8R8G8B8:
		gra->format = UPLGF_ARGB32;""", """	case VIDEO_RGBA8888:
	case VIDEO_X8R8G8B8:
	case VIDEO_A8R8G8B8:
		gra->format = UPLGF_ARGB32;""")
edit("drivers/video/video_bmp.c", """			*fb++ = cte->blue;
			*fb++ = cte->green;
			*fb++ = cte->red;
			*fb++ = 0;""", """			*fb++ = cte->blue;
			*fb++ = cte->green;
			*fb++ = cte->red;
			*fb++ = eformat == VIDEO_A8R8G8B8 ? 0xff : 0;""")
edit("drivers/video/video_bmp.c", """					} else {
						*fb++ = *bmap++;
						*fb++ = *bmap++;
						*fb++ = *bmap++;
						*fb++ = 0;
					}""", """					} else {
						*fb++ = *bmap++;
						*fb++ = *bmap++;
						*fb++ = *bmap++;
						*fb++ = eformat == VIDEO_A8R8G8B8 ?
							0xff : 0;
					}""")
# The TrueType console ORs (light text) or ANDs (dark text) the glyph into
# the background; the alpha byte must survive the AND.
edit("drivers/video/console_truetype.c", """					if (vid_priv->format == VIDEO_X2R10G10B10)
						out = val << 2 | val << 12 | val << 22;
					else
						out = val | val << 8 | val << 16;
""", """					if (vid_priv->format == VIDEO_X2R10G10B10)
						out = val << 2 | val << 12 | val << 22;
					else
						out = val | val << 8 | val << 16;
					if (vid_priv->format == VIDEO_A8R8G8B8)
						out |= 0xff000000;
""", count=2)
commit("video: draw opaque pixels on a8r8g8b8 framebuffers",
       """simple-framebuffer's "a8r8g8b8" format has an alpha channel, but
U-Boot draws it like "x8r8g8b8" and leaves 0 in the alpha byte, so every
pixel it draws is fully transparent. That goes unnoticed while the
display ignores the alpha byte. A display engine that blends the buffer
per pixel, though, shows nothing U-Boot draws, and U-Boot's clear makes
the whole buffer disappear. Linux's simpledrm treats the format as
ARGB8888 and writes alpha 0xff when it converts XRGB8888 for it.

Add VIDEO_A8R8G8B8 for "a8r8g8b8". It is drawn like X8R8G8B8, but with
0xff in the alpha byte: the console colours, the TrueType console's
glyphs (dark text is ANDed into the background, which kept alpha 0),
and BMP pixels that have no alpha of their own. "x8r8g8b8" is unchanged.

Found on the Daylight DC-1 (MT6789), whose bootloader hands over an
a8r8g8b8 buffer: on a display layer that is blended per pixel, U-Boot's
console was invisible.""")

# --- 5: PMIC functions behind the wrapper -------------------------------------------

edit("drivers/power/pmic/mtk-pwrap.c", """#include <dm/device_compat.h>
""", """#include <dm/device_compat.h>
#include <dm/lists.h>
""")
edit("drivers/power/pmic/mtk-pwrap.c", """	} else {
		dev_dbg(dev, "regulators subnode not found\\n");
	}

	return 0;
}""", """	} else {
		dev_dbg(dev, "regulators subnode not found\\n");
	}

	/* PMIC functions with drivers of their own, e.g. the keys */
	ofnode_for_each_subnode(node, pmic_node) {
		if (ofnode_name_eq(node, "regulators") ||
		    !ofnode_read_prop(node, "compatible", NULL))
			continue;
		ret = lists_bind_fdt(dev, node, NULL, NULL, false);
		if (ret)
			dev_warn(dev, "%s not bound: %d\\n",
				 ofnode_get_name(node), ret);
	}

	return 0;
}""")
edit("drivers/power/pmic/mtk-pwrap.c", """	ofnode pmic_node, regulators_node;
	int children;""", """	ofnode pmic_node, regulators_node, node;
	int children, ret;""")
commit("power: pmic: mtk-pwrap: bind the PMIC's other functions",
       """Only the regulators of the PMIC behind the wrapper are bound. Also bind
the other subnodes that have a compatible, so that drivers for the PMIC's
other functions (keys, RTC, ...) can match them. A function that fails
to bind is reported and skipped: the regulators, which storage and other
devices depend on, stay usable.""")

# --- 6, 7: keys -------------------------------------------------------------------------

copy("drivers/button/button-mtk-pmic.c")
edit("drivers/button/Kconfig", """config BUTTON_QCOM_PMIC
""", """config BUTTON_MTK_PMIC
	bool "MediaTek PMIC power and home keys"
	depends on BUTTON && DM_PMIC_MTK_PWRAP
	help
	  Enable support for the power and home keys of MediaTek MT6358-family
	  PMICs (MT6358, MT6366) behind the PMIC wrapper
	  ("mediatek,mt6358-keys").

config BUTTON_QCOM_PMIC
""")
edit("drivers/button/Makefile", """obj-$(CONFIG_BUTTON_QCOM_PMIC) += button-qcom-pmic.o
""", """obj-$(CONFIG_BUTTON_MTK_PMIC) += button-mtk-pmic.o
obj-$(CONFIG_BUTTON_QCOM_PMIC) += button-qcom-pmic.o
""")
commit("button: add MediaTek PMIC keys driver",
       """The power and home keys of MT6358-family PMICs (MT6358, MT6366), so
that phones and tablets can drive bootmenu with them. Same binding and
registers as Linux's mtk-pmic-keys: the first subnode of the keys node is
the power key, the second the home key, read from the debounced key
status bits in TOPSTATUS through the PMIC wrapper (0 = pressed).

Buttons are labelled by their linux,keycodes ("Power", "Volume Up",
"Volume Down"), so that "button" commands in an environment name the
function, whichever PMIC key a board wires to it.""")

copy("drivers/button/button-mtk-keypad.c")
edit("drivers/button/Kconfig", """config BUTTON_MTK_PMIC
""", """config BUTTON_MTK_KEYPAD
	bool "MediaTek keypad buttons"
	depends on BUTTON && ARCH_MEDIATEK && CLK
	help
	  Enable support for the keys of the matrix keypad found on MediaTek
	  SoCs since MT6779 ("mediatek,mt6779-keypad"), one button per entry
	  of the keymap.

config BUTTON_MTK_PMIC
""")
edit("drivers/button/Makefile", """obj-$(CONFIG_BUTTON_MTK_PMIC) += button-mtk-pmic.o
""", """obj-$(CONFIG_BUTTON_MTK_KEYPAD) += button-mtk-keypad.o
obj-$(CONFIG_BUTTON_MTK_PMIC) += button-mtk-pmic.o
""")
commit("button: add MediaTek keypad driver",
       """The keys of the matrix keypad of MediaTek SoCs since MT6779
("mediatek,mt6779-keypad"), one button per linux,keymap entry, so that
phones and tablets can drive bootmenu with their volume keys.

As Linux's mt6779-keypad does, the driver enables the "kpd" clock, sets
the debounce time from debounce-delay-ms (default 16 ms) and selects the
rows and columns in use. It reads single-key mode, in which key (row,
col) is number row * 9 + col and its state is bit number % 16 of the
32-bit MEM register number / 16 (0 = pressed). Double-key mode
(mediatek,keys-per-group = 2) is not supported.""")

# --- 8: reset-mediatek set/clear registers ------------------------------------------

edit("arch/arm/include/asm/arch-mediatek/reset.h", """struct udevice;

int mediatek_reset_bind(struct udevice *pdev, u32 regofs, u32 num_regs);
""", """struct udevice;

/**
 * struct mediatek_reset_desc - resets with set and clear registers
 * @bank_ofs:	offset of each bank's set register: writing a reset's bit
 *		there asserts it, writing it to the clear register 4 bytes
 *		above deasserts it
 * @nr_banks:	number of entries in @bank_ofs
 * @idx_map:	bank * 32 + bit of each reset ID of the binding
 * @nr_idx:	number of entries in @idx_map
 */
struct mediatek_reset_desc {
	const u16 *bank_ofs;
	u32 nr_banks;
	const u16 *idx_map;
	u32 nr_idx;
};

int mediatek_reset_bind(struct udevice *pdev, u32 regofs, u32 num_regs);
int mediatek_reset_bind_set_clr(struct udevice *pdev,
				const struct mediatek_reset_desc *desc);
""")
edit("drivers/reset/reset-mediatek.c", """#include <linux/bitops.h>
#include <linux/err.h>

struct mediatek_reset_priv {
	struct regmap *regmap;
	u32 regofs;
	u32 nr_resets;
};

static int mediatek_reset_assert(struct reset_ctl *reset_ctl)
{
	struct mediatek_reset_priv *priv = dev_get_priv(reset_ctl->dev);
	int id = reset_ctl->id;

	if (id >= priv->nr_resets)
		return -EINVAL;
""", """#include <asm/arch-mediatek/reset.h>
#include <linux/bitops.h>
#include <linux/err.h>

struct mediatek_reset_priv {
	struct regmap *regmap;
	u32 regofs;
	u32 nr_resets;
	const struct mediatek_reset_desc *desc;	/* set/clear registers */
};

static int mediatek_reset_set_clr(struct mediatek_reset_priv *priv,
				  unsigned long id, bool assert)
{
	const struct mediatek_reset_desc *desc = priv->desc;
	u32 bank, bit;

	if (id >= desc->nr_idx)
		return -EINVAL;
	bank = desc->idx_map[id] / 32;
	bit = desc->idx_map[id] % 32;
	if (bank >= desc->nr_banks)
		return -EINVAL;

	return regmap_write(priv->regmap,
			    desc->bank_ofs[bank] + (assert ? 0 : 4), BIT(bit));
}

static int mediatek_reset_assert(struct reset_ctl *reset_ctl)
{
	struct mediatek_reset_priv *priv = dev_get_priv(reset_ctl->dev);
	int id = reset_ctl->id;

	if (priv->desc)
		return mediatek_reset_set_clr(priv, id, true);
	if (id >= priv->nr_resets)
		return -EINVAL;
""")
edit("drivers/reset/reset-mediatek.c", """static int mediatek_reset_deassert(struct reset_ctl *reset_ctl)
{
	struct mediatek_reset_priv *priv = dev_get_priv(reset_ctl->dev);
	int id = reset_ctl->id;

	if (id >= priv->nr_resets)
		return -EINVAL;
""", """static int mediatek_reset_deassert(struct reset_ctl *reset_ctl)
{
	struct mediatek_reset_priv *priv = dev_get_priv(reset_ctl->dev);
	int id = reset_ctl->id;

	if (priv->desc)
		return mediatek_reset_set_clr(priv, id, false);
	if (id >= priv->nr_resets)
		return -EINVAL;
""")
edit("drivers/reset/reset-mediatek.c", """	if (!priv->regofs && !priv->nr_resets)
		return -EINVAL;""", """	if (!priv->regofs && !priv->nr_resets && !priv->desc)
		return -EINVAL;""")
edit("drivers/reset/reset-mediatek.c", """	priv = malloc(sizeof(struct mediatek_reset_priv));
	if (!priv)
		return -ENOMEM;

	priv->regofs = regofs;
	priv->nr_resets = num_regs * 32;
	dev_set_priv(rst_dev, priv);

	return 0;
}
""", """	priv = calloc(1, sizeof(struct mediatek_reset_priv));
	if (!priv)
		return -ENOMEM;

	priv->regofs = regofs;
	priv->nr_resets = num_regs * 32;
	dev_set_priv(rst_dev, priv);

	return 0;
}

/**
 * mediatek_reset_bind_set_clr() - bind a reset controller with set/clear
 *				   registers to a clock controller
 * @pdev:	the clock controller; its node is the reset controller's
 * @desc:	the banks and the mapping of reset IDs to their bits
 *
 * Return: 0 on success, a negative error code otherwise
 */
int mediatek_reset_bind_set_clr(struct udevice *pdev,
				const struct mediatek_reset_desc *desc)
{
	struct mediatek_reset_priv *priv;
	struct udevice *rst_dev;
	int ret;

	ret = device_bind_driver_to_node(pdev, "mediatek_reset", "reset",
					 dev_ofnode(pdev), &rst_dev);
	if (ret)
		return ret;

	priv = calloc(1, sizeof(*priv));
	if (!priv)
		return -ENOMEM;

	priv->desc = desc;
	dev_set_priv(rst_dev, priv);

	return 0;
}
""")
commit("reset: mediatek: support set/clear reset registers",
       """Many MediaTek SoCs (MT6795, MT8183 and later, MT6789) have reset
controllers with separate set and clear registers: writing a reset's bit
to a bank's set register asserts it, writing it to the clear register 4
bytes above deasserts it. Their bindings number the resets densely, and
a table maps each ID to its bank and bit. Linux's clk-mtk reset code
calls this MTK_RST_SET_CLR.

Add mediatek_reset_bind_set_clr() for clock drivers of such SoCs, with
the bank offsets and the index map as Linux has them. The existing
read-modify-write mode of mediatek_reset_bind() is unchanged; its private
data is now zeroed, as the new field must read NULL there.""")

# --- SoC support -----------------------------------------------------------------

edit("arch/arm/mach-mediatek/Kconfig", """config TARGET_MT8183
""", """config TARGET_MT6789
	bool "MediaTek MT6789 SoC, chain-loaded by LK"
	select ARM64
	select BOARD_LATE_INIT
	select LINUX_KERNEL_IMAGE_HEADER
	select MTK_MEM_MAP_FROM_DT
	select OF_BOARD_FIXUP
	select POSITION_INDEPENDENT
	select SAVE_PREV_BL_FDT_ADDR
	help
	  The MediaTek MT6789 (Helio G99, also sold as MT8781) is an ARM64
	  SoC with two Cortex-A76 and six Cortex-A55 cores. On phones and
	  tablets its signed preloader and LK bootloader always run. U-Boot
	  is loaded by LK from the Android boot image in place of the kernel,
	  takes the DRAM layout from the devicetree LK passes, and uses the
	  display LK left running as its console.

config TARGET_MT8183
""")

edit("arch/arm/mach-mediatek/Kconfig", """	default "mt7988" if TARGET_MT7988
	default "mt8183" if TARGET_MT8183
""", """	default "mt7988" if TARGET_MT7988
	default "mt6789" if TARGET_MT6789
	default "mt8183" if TARGET_MT8183
""")

edit("arch/arm/mach-mediatek/Kconfig", """	default "mt7986" if TARGET_MT7986
	default "mt8183" if TARGET_MT8183
	default "mt8512" if TARGET_MT8512
""", """	default "mt7986" if TARGET_MT7986
	default "mt6789" if TARGET_MT6789
	default "mt8183" if TARGET_MT8183
	default "mt8512" if TARGET_MT8512
""")

edit("arch/arm/mach-mediatek/Kconfig", """	default 0x200000000 if TARGET_MT7987 || TARGET_MT7988 || TARGET_MT8188 || TARGET_MT8195
""", """	default 0x200000000 if TARGET_MT6789 || TARGET_MT7987 || TARGET_MT7988 || TARGET_MT8188 || TARGET_MT8195
""")

edit("arch/arm/mach-mediatek/Kconfig", """config MTK_MEM_MAP_DDR_BASE_PHY
""", """config MTK_MEM_MAP_FROM_DT
	bool
	help
	  The SoC code builds the memory map at run time from the DRAM banks
	  and reserved memory in the devicetree, instead of using the fixed
	  map in armv8-mem-map.c. The MTK_MEM_MAP_* values below then only
	  describe the map used until DRAM is known.

config MTK_MEM_MAP_DDR_BASE_PHY
""")

edit("arch/arm/mach-mediatek/Kconfig", """config MTK_BROM_HEADER_INFO
""", """if TARGET_MT6789

config LNX_KRNL_IMG_TEXT_OFFSET_BASE
	default TEXT_BASE

config MT6789_LK_PAYLOAD_OFFSET
	hex "Offset of a FIT image appended to U-Boot"
	default 0x0
	help
	  Development aid. If not zero, U-Boot looks for a FIT image this
	  far past the address LK loaded it to, i.e. appended to U-Boot in
	  the boot image's kernel payload, and puts its address in the
	  payload_addr environment variable. It must lie beyond everything
	  U-Boot touches before relocation (image, .bss, early stack).

endif

config MTK_BROM_HEADER_INFO
""")

edit("arch/arm/mach-mediatek/Makefile", """obj-$(CONFIG_ARM64) += armv8-mem-map.o
""", """ifndef CONFIG_MTK_MEM_MAP_FROM_DT
obj-$(CONFIG_ARM64) += armv8-mem-map.o
endif
""")
edit("arch/arm/mach-mediatek/Makefile", """obj-$(CONFIG_TARGET_MT8183) += mt8183/
""", """obj-$(CONFIG_TARGET_MT6789) += mt6789/
obj-$(CONFIG_TARGET_MT8183) += mt8183/
""")
for f in ("arch/arm/mach-mediatek/mt6789/Makefile",
          "arch/arm/mach-mediatek/mt6789/init.c",
          "arch/arm/include/asm/arch-mediatek/mt6789.h",
          "include/configs/mt6789.h"):
    copy(f)

commit("arm: mediatek: add MT6789 chain-loaded by LK",
       """On MT6789 phones and tablets the signed preloader and LK always run,
and LK loads the kernel from the Android boot image. Add the SoC as a
target that takes the kernel's place there: it is entered with the arm64
Linux boot protocol (Linux image header, position independent), reads
the DRAM layout from the devicetree LK passes in x0, and relocates below
4 GiB and below every reserved region of either devicetree.

The memory map is built at run time: the DRAM banks minus the no-map
reserved regions of the control devicetree, which Linux leaves unmapped
as well (they belong to the secure world and to coprocessors). The new
MTK_MEM_MAP_FROM_DT leaves out the fixed map of armv8-mem-map.c; the
MTK_MEM_MAP_* values describe the map used until DRAM is known.

The control devicetree is U-Boot's own; the board fixes it up before
relocation (OF_BOARD_FIXUP).""")

# --- clocks -----------------------------------------------------------------------

subprocess.run([sys.executable, "-I", os.path.join(HERE, "gen-clk-mt6789.py"), LINUX,
                os.path.join(WT, "drivers/clk/mediatek/clk-mt6789.c")], check=True)
edit("drivers/clk/mediatek/Makefile", """obj-$(CONFIG_TARGET_MT8183) += clk-mt8183.o
""", """obj-$(CONFIG_TARGET_MT6789) += clk-mt6789.o
obj-$(CONFIG_TARGET_MT8183) += clk-mt8183.o
""")
commit("clk: mediatek: add MT6789 clock driver",
       CLK_COMMIT_BODY)

# --- pins -------------------------------------------------------------------------

subprocess.run([sys.executable, "-I", os.path.join(HERE, "gen-pinctrl-mt6789.py"), LINUX,
                os.path.join(WT, "drivers/pinctrl/mediatek/pinctrl-mt6789.c")], check=True)
edit("drivers/pinctrl/mediatek/Makefile", """obj-$(CONFIG_TARGET_MT8188) += pinctrl-mt8188.o
""", """obj-$(CONFIG_TARGET_MT6789) += pinctrl-mt6789.o
obj-$(CONFIG_TARGET_MT8188) += pinctrl-mt8188.o
""")
commit("pinctrl: mediatek: add MT6789 pin controller",
       """The 188 GPIOs of MT6789 with their register field tables, converted from
the Linux driver. Pins take the I/O type that matches Linux's pull type:
pull-up/pull-down registers, or PUPD/R1/R0 for the MSDC pins. The virtual
EINT-only pins and the enhanced-drive fields are left out.""")

# --- board ------------------------------------------------------------------------

for f in ("board/mediatek/mt6789/Makefile", "board/mediatek/mt6789/MAINTAINERS",
          "board/mediatek/mt6789/mt6789.c", "board/mediatek/mt6789/mt6789.env",
          "arch/arm/dts/mt8781-daylight-dc1-u-boot.dtsi",
          "doc/board/mediatek/daylight-dc1.rst"):
    copy(f)
edit("doc/board/mediatek/index.rst", """   mt7621
""", """   daylight-dc1
   mt7621
""")

write("configs/daylight_dc1_defconfig", open(os.path.join(HERE, "daylight_dc1_defconfig")).read())

commit("board: mediatek: add MT6789 board, Daylight DC-1",
       """Board code for MT6789 devices chain-loaded by LK, and a defconfig and
documentation for the Daylight DC-1 tablet:

- the console is the panel: a simple-framebuffer on the splash buffer
  LK leaves in scanout (the bottom overlay layer). The layers LK stacks
  above it (the "not verified" warning) are switched off, and the node
  is pointed at the buffer the bottom layer scans out, in the control
  devicetree (board_fix_fdt()) and in the one passed to Linux;
- input is the volume and power keys (PMIC and keypad buttons through
  button-kbd); holding Volume Up while U-Boot starts opens a boot menu;
- LK's command line and ramdisk are exported to the environment
  (lk_bootargs, lk_initrd_start, lk_initrd_size);
- storage: UFS (ufs-mediatek with its M-PHY) and the microSD slot. The
  environment loads the removable-media EFI loader of an EFI system
  partition with bootefi, then falls back to extlinux.conf on the
  userdata partition (sysboot): standard boot can't reach either, as
  both lie beyond the first 30 partitions of the Android GPT. The
  microSD card is booted with standard boot, from the menu;
- the watchdog LK leaves running is fed;
- for development, a FIT appended to U-Boot in the boot image is booted
  with LK's ramdisk (MT6789_LK_PAYLOAD_OFFSET), and the console log can
  be passed on to Linux in /chosen (fdt_bootlog).

The control devicetree is the board's Linux devicetree.""")

# --- NOT FOR UPSTREAM: devicetree ---------------------------------------------------

# The DC-1 devicetree is not in Linux yet, so it is not in dts/upstream
# either. Until it is, use the kernel build's preprocessed source, without
# the cpp line markers.
lines = [l for l in open(DTS_TMP) if not l.startswith("# ")]
dts, blank = [], False
for l in lines:
    if not l.strip():
        if blank:
            continue
        blank = True
    else:
        blank = False
    dts.append(l)
write("arch/arm/dts/mt8781-daylight-dc1.dts",
      "// SPDX-License-Identifier: (GPL-2.0-only OR MIT)\n"
      "// Generated by opensol uboot/make-uboot.py from the opensol kernel tree's\n"
      "// arch/arm64/boot/dts/mediatek/mt8781-daylight-dc1.dts (preprocessed).\n"
      + "".join(dts).lstrip("\n"))
edit("arch/arm/dts/Makefile", """dtb-$(CONFIG_ARCH_MEDIATEK) += \\
""", """dtb-$(CONFIG_TARGET_MT6789) += mt8781-daylight-dc1.dtb

dtb-$(CONFIG_ARCH_MEDIATEK) += \\
""")
for h in ("clock/mediatek,mt6789-clk.h", "reset/mediatek,mt6789-resets.h"):
    write("dts/upstream/include/dt-bindings/" + h,
          open(os.path.join(LINUX, "include/dt-bindings", h)).read())
commit("NOT FOR UPSTREAM: arm: dts: add Daylight DC-1",
       """The DC-1 devicetree from the opensol kernel tree, preprocessed, and
the MT6789 clock and reset binding headers. They stand in for the
dts/upstream sync that will bring them once they are in Linux. This
commit is last so that the series below it can be exported without it.""")

print(git("log", "--oneline", "-16"))
