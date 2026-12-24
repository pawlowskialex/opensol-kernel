// SPDX-License-Identifier: GPL-2.0
/*
 * MT6789 boards chain-loaded by LK (see arch/arm/mach-mediatek/mt6789).
 *
 * LK leaves the display running with its splash in scanout, and the "not
 * verified" warning on a layer above it. U-Boot uses the splash buffer as a
 * simple-framebuffer console, switches the layers above it off, and hands
 * the buffer on to Linux. The framebuffer node is pointed at the buffer the
 * bottom layer actually scans out.
 */

#include <env.h>
#include <fdt_support.h>
#include <fdtdec.h>
#include <image.h>
#include <init.h>
#include <malloc.h>
#include <membuf.h>
#include <asm/global_data.h>
#include <asm/io.h>
#include <asm/arch/mt6789.h>
#include <linux/libfdt.h>
#include <linux/sizes.h>

DECLARE_GLOBAL_DATA_PTR;

/*
 * LK's display path blends two overlay engines: OVL0_2L (2 layers) is
 * cascaded into OVL0 (4 layers), i.e. OVL0_2L's output is OVL0's
 * background. Bottom to top: OVL0_2L layer 0, 1, then OVL0 layer 0..3.
 * LK puts its splash on OVL0_2L layer 0 and the "not verified" warning on
 * an OVL0 layer above it. The engines are found in the devicetree.
 */
#define OVL_SRC_CON		0x2c
#define OVL_L_SRC_SIZE(n)	(0x38 + (n) * 0x20)
#define OVL_L_PITCH(n)		(0x44 + (n) * 0x20)
#define OVL_L_ADDR(n)		(0xf40 + (n) * 0x20)

static const struct {
	const char *compatible;
	unsigned int layers;
	const char *name;
} ovls[] = {	/* bottom to top */
	{ "mediatek,mt6789-disp-ovl-2l", 2, "OVL0_2L" },
	{ "mediatek,mt6789-disp-ovl", 4, "OVL0" },
};

/* Written before relocation: keep out of .bss. */
static u64 live_fb_addr __section(".data");
static u32 live_fb_pitch __section(".data");
static u32 live_fb_ovl __section(".data");	/* index into ovls[] */
static u32 live_fb_layer __section(".data");
static ulong ovl_base[ARRAY_SIZE(ovls)] __section(".data");
/* SRC_CON bits cleared, per engine */
static u32 layers_off[ARRAY_SIZE(ovls)] __section(".data");
static ulong lk_load_addr __section(".data");

static int fb_node(const void *fdt)
{
	return fdt_node_offset_by_compatible(fdt, -1, "simple-framebuffer");
}

/* The /reserved-memory region containing @addr: [*start, *end). */
static int fb_reservation(const void *fdt, u64 addr, u64 *start, u64 *end)
{
	int parent = fdt_path_offset(fdt, "/reserved-memory");
	int node, ac, sc, len;

	if (parent < 0)
		return -ENOENT;
	ac = fdt_address_cells(fdt, parent);
	sc = fdt_size_cells(fdt, parent);
	fdt_for_each_subnode(node, fdt, parent) {
		const fdt32_t *reg = fdt_getprop(fdt, node, "reg", &len);
		u64 s, e;

		if (!reg || len < (ac + sc) * 4)
			continue;
		s = fdt_read_number(reg, ac);
		e = s + fdt_read_number(reg + ac, sc);
		if (addr >= s && addr < e) {
			*start = s;
			*end = e;
			return 0;
		}
	}

	return -ENOENT;
}

/*
 * Draw on the bottom layer: find the lowest enabled layer that scans out a
 * buffer of the node's geometry inside the node's reservation (LK's splash),
 * and switch off every enabled layer above it (the warning), so what U-Boot
 * and then Linux draw there is what the panel shows. Only an exact match is
 * accepted; otherwise the devicetree keeps its own values and no layer is
 * touched. Only the layer enable bits are written, not the engines'.
 */
static void find_live_fb(const void *fdt)
{
	int node = fb_node(fdt);
	u32 w, h, stride, o, n;
	const fdt32_t *reg;
	u64 base, rs, re;
	bool found = false;
	int ac;

	if (node < 0)
		return;
	w = fdtdec_get_uint(fdt, node, "width", 0);
	h = fdtdec_get_uint(fdt, node, "height", 0);
	stride = fdtdec_get_uint(fdt, node, "stride", 0);
	reg = fdt_getprop(fdt, node, "reg", NULL);
	if (!w || !h || !reg)
		return;
	ac = fdt_address_cells(fdt, fdt_parent_offset(fdt, node));
	base = fdt_read_number(reg, ac);
	if (fb_reservation(fdt, base, &rs, &re))
		return;

	for (o = 0; o < ARRAY_SIZE(ovls); o++) {
		int ovl = fdt_node_offset_by_compatible(fdt, -1,
							ovls[o].compatible);
		ulong b;
		u32 en;

		if (ovl < 0)
			continue;
		b = fdtdec_get_addr_size_auto_noparent(fdt, ovl, "reg", 0,
						       NULL, true);
		if (b == FDT_ADDR_T_NONE)
			continue;
		ovl_base[o] = b;
		en = readl(b + OVL_SRC_CON);

		for (n = 0; n < ovls[o].layers; n++) {
			u64 addr = readl(b + OVL_L_ADDR(n));
			u32 pitch = readl(b + OVL_L_PITCH(n)) & 0xffff;

			if (!(en & BIT(n)))
				continue;
			if (found) {	/* a layer above ours */
				layers_off[o] |= BIT(n);
				continue;
			}
			if (readl(b + OVL_L_SRC_SIZE(n)) != (h << 16 | w))
				continue;
			if (pitch != w * 4 && pitch != stride)
				continue;
			if (addr < rs || addr + (u64)pitch * h > re)
				continue;
			live_fb_addr = addr;
			live_fb_pitch = pitch;
			live_fb_ovl = o;
			live_fb_layer = n;
			found = true;
		}
	}

	for (o = 0; found && o < ARRAY_SIZE(ovls); o++)
		if (layers_off[o])
			clrbits_le32(ovl_base[o] + OVL_SRC_CON, layers_off[o]);
}

static int fixup_fb(void *fdt, bool inplace)
{
	int node = fb_node(fdt);
	int parent, ac, sc, i = 0, ret;
	fdt32_t reg[4];
	u32 size;

	if (node < 0 || !live_fb_addr)
		return 0;
	parent = fdt_parent_offset(fdt, node);
	ac = fdt_address_cells(fdt, parent);
	sc = fdt_size_cells(fdt, parent);
	if (ac < 1 || ac > 2 || sc < 1 || sc > 2)
		return -EINVAL;

	if (ac == 2)
		reg[i++] = cpu_to_fdt32(live_fb_addr >> 32);
	reg[i++] = cpu_to_fdt32(live_fb_addr);
	if (sc == 2)
		reg[i++] = 0;
	size = fdtdec_get_uint(fdt, node, "height", 0) * live_fb_pitch;
	reg[i++] = cpu_to_fdt32(size);

	if (inplace) {
		ret = fdt_setprop_inplace(fdt, node, "reg", reg, i * sizeof(*reg));
		ret = ret ?: fdt_setprop_inplace_u32(fdt, node, "stride", live_fb_pitch);
	} else {
		ret = fdt_setprop(fdt, node, "reg", reg, i * sizeof(*reg));
		ret = ret ?: fdt_setprop_u32(fdt, node, "stride", live_fb_pitch);
	}

	return ret;
}

/*
 * Before relocation: point the control devicetree's framebuffer at the live
 * buffer, and note where LK loaded U-Boot (PC-relative, so the run-time
 * address). A failure leaves the framebuffer node as it is.
 */
int board_fix_fdt(void *fdt)
{
	asm("adrp %0, _start\n\tadd %0, %0, :lo12:_start" : "=r" (lk_load_addr));

	find_live_fb(fdt);
	fixup_fb(fdt, true);

	return 0;
}

/*
 * Development aid: with fdt_bootlog=1 in the environment, the console output
 * so far goes into /chosen/opensol,u-boot-log of the tree passed to Linux,
 * so a test boot can be checked without looking at the panel. Only the tail
 * that fits into the tree's free space (CONFIG_SYS_FDT_PAD less a margin)
 * is kept.
 */
static void add_bootlog(void *blob)
{
	int chosen, len, room;
	char *buf;

	if (!IS_ENABLED(CONFIG_CONSOLE_RECORD) || env_get_yesno("fdt_bootlog") != 1)
		return;
	chosen = fdt_find_or_add_subnode(blob, 0, "chosen");
	if (chosen < 0)
		return;
	buf = malloc(SZ_64K);
	if (!buf)
		return;
	len = membuf_get((struct membuf *)&gd->console_out, buf, SZ_64K - 1);
	buf[len] = '\0';

	/* Leave room for the fixups that follow (initrd, memreserve). */
	room = fdt_totalsize(blob) - fdt_off_dt_strings(blob) -
	       fdt_size_dt_strings(blob) - SZ_4K;
	for (; room > 0; room /= 2) {
		int skip = len > room ? len - room : 0;

		if (!fdt_setprop(blob, chosen, "opensol,u-boot-log", buf + skip,
				 len - skip + 1))
			break;
	}
	free(buf);
}

int ft_board_setup(void *blob, struct bd_info *bd)
{
	add_bootlog(blob);

	return fixup_fb(blob, false);
}

/*
 * Export what LK put in its tree, for the boot scripts:
 *   lk_bootargs       the command line LK built
 *   lk_initrd_start   the ramdisk LK loaded (vendor_boot + boot ramdisks
 *   lk_initrd_size    and bootconfig)
 */
static void import_lk(void)
{
	const void *lk = mt6789_lk_fdt();
	const fdt32_t *s, *e;
	const char *args;
	int chosen, ls, le;

	if (!lk)
		return;
	chosen = fdt_path_offset(lk, "/chosen");
	if (chosen < 0)
		return;

	args = fdt_getprop(lk, chosen, "bootargs", NULL);
	if (args)
		env_set("lk_bootargs", args);

	s = fdt_getprop(lk, chosen, "linux,initrd-start", &ls);
	e = fdt_getprop(lk, chosen, "linux,initrd-end", &le);
	if (s && e && (ls == 4 || ls == 8) && (le == 4 || le == 8)) {
		u64 start = fdt_read_number(s, ls / 4);
		u64 end = fdt_read_number(e, le / 4);

		if (end > start) {
			env_set_hex("lk_initrd_start", start);
			env_set_hex("lk_initrd_size", end - start);
		}
	}
}

/*
 * Development aid: a FIT appended to U-Boot inside the boot image's kernel
 * payload, at a fixed offset from where LK loaded U-Boot. Exported as
 * payload_addr.
 */
static void find_payload(void)
{
	ulong addr;

	if (!CONFIG_MT6789_LK_PAYLOAD_OFFSET || !lk_load_addr)
		return;
	addr = lk_load_addr + CONFIG_MT6789_LK_PAYLOAD_OFFSET;
	if (!fit_check_format((void *)addr, IMAGE_SIZE_INVAL))
		env_set_hex("payload_addr", addr);
}

int board_late_init(void)
{
	if (live_fb_addr)
		printf("Display: %s layer %u at 0x%llx (pitch %u); layers switched off: %s 0x%x, %s 0x%x\n",
		       ovls[live_fb_ovl].name, live_fb_layer,
		       live_fb_addr, live_fb_pitch, ovls[0].name, layers_off[0],
		       ovls[1].name, layers_off[1]);
	else
		printf("Display: no live layer matched; using the devicetree's buffer\n");
	import_lk();
	find_payload();

	return 0;
}
