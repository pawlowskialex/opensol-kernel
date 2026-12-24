// SPDX-License-Identifier: GPL-2.0
/*
 * MediaTek MT6789, chain-loaded by the vendor bootloader (LK).
 *
 * On MT6789 phones and tablets the preloader and LK are signed and always
 * run. LK loads the kernel from the Android boot image, so U-Boot goes where
 * the kernel would and is entered with the arm64 Linux boot protocol: MMU
 * and caches off, x0 = the devicetree LK built. That tree supplies the DRAM
 * layout; U-Boot's own control devicetree describes the board, including
 * its reserved memory.
 */

#include <fdt_support.h>
#include <fdtdec.h>
#include <init.h>
#include <asm/armv8/mmu.h>
#include <asm/global_data.h>
#include <log.h>
#include <asm/system.h>
#include <asm/u-boot.h>
#include <asm/arch/mt6789.h>
#include <linux/errno.h>
#include <linux/kernel.h>
#include <linux/libfdt.h>
#include <linux/sizes.h>

DECLARE_GLOBAL_DATA_PTR;

/*
 * The DRAM window and MMIO size of the initial map, used until dram_init()
 * has read the real banks: CONFIG_MTK_MEM_MAP_DDR_BASE_PHY/_DDR_SIZE and
 * CONFIG_MTK_MEM_MAP_MMIO_SIZE.
 */
#define MT6789_DRAM_BASE	CONFIG_MTK_MEM_MAP_DDR_BASE_PHY
#define MT6789_DRAM_MAX		CONFIG_MTK_MEM_MAP_DDR_SIZE
#define MT6789_MMIO_SIZE	CONFIG_MTK_MEM_MAP_MMIO_SIZE
#define MT6789_MAX_RSV		48
#define MT6789_MAX_REGIONS	(CONFIG_NR_DRAM_BANKS + MT6789_MAX_RSV + 2)

struct mt6789_range {
	u64 start;
	u64 size;
};

/*
 * Everything below is written before relocation, when .bss is not usable
 * (the appended devicetree overlaps it), so keep it in .data.
 */
static struct mt6789_range mt6789_banks[CONFIG_NR_DRAM_BANKS] __section(".data");
static int mt6789_nbanks __section(".data");

static struct mm_region mt6789_mem_map[MT6789_MAX_REGIONS + 1] __section(".data") = {
	{
		.virt = MT6789_DRAM_BASE,
		.phys = MT6789_DRAM_BASE,
		.size = MT6789_DRAM_MAX,
		.attrs = PTE_BLOCK_MEMTYPE(MT_NORMAL) | PTE_BLOCK_OUTER_SHARE,
	}, {
		.virt = 0,
		.phys = 0,
		.size = MT6789_MMIO_SIZE,
		.attrs = PTE_BLOCK_MEMTYPE(MT_DEVICE_NGNRNE) |
			 PTE_BLOCK_NON_SHARE | PTE_BLOCK_PXN | PTE_BLOCK_UXN,
	}, {
		/* List terminator */
	}
};

struct mm_region *mem_map = mt6789_mem_map;

const void *mt6789_lk_fdt(void)
{
	phys_addr_t addr = get_prev_bl_fdt_addr();

	if (addr < MT6789_DRAM_BASE || addr >= MT6789_DRAM_BASE + MT6789_DRAM_MAX)
		return NULL;
	if (fdt_check_header((void *)addr))
		return NULL;

	return (void *)addr;
}

static int mt6789_parse_memory(const void *fdt)
{
	int ac = fdt_address_cells(fdt, 0);
	int sc = fdt_size_cells(fdt, 0);
	int node, len, i, n = 0;

	for (node = fdt_node_offset_by_prop_value(fdt, -1, "device_type",
						  "memory", sizeof("memory"));
	     node >= 0;
	     node = fdt_node_offset_by_prop_value(fdt, node, "device_type",
						  "memory", sizeof("memory"))) {
		const fdt32_t *reg = fdt_getprop(fdt, node, "reg", &len);

		if (!reg)
			continue;
		len /= sizeof(*reg);
		for (i = 0; i + ac + sc <= len; i += ac + sc) {
			u64 start = fdt_read_number(reg + i, ac);
			u64 size = fdt_read_number(reg + i + ac, sc);

			if (!size || n == CONFIG_NR_DRAM_BANKS)
				continue;
			mt6789_banks[n].start = start;
			mt6789_banks[n].size = size;
			n++;
		}
	}
	if (!n)
		return -ENODATA;

	/* Lowest bank first: U-Boot's ram_base/ram_size describe bank 0. */
	for (i = 1; i < n; i++) {
		struct mt6789_range b = mt6789_banks[i];
		int j = i;

		for (; j > 0 && mt6789_banks[j - 1].start > b.start; j--)
			mt6789_banks[j] = mt6789_banks[j - 1];
		mt6789_banks[j] = b;
	}
	mt6789_nbanks = n;

	return 0;
}

/*
 * Collect the regions of /reserved-memory (with "reg") and, if wanted, the
 * memory reservation block. With @nomap_only, only the "no-map" regions:
 * those are what Linux leaves unmapped, and what U-Boot must not map either
 * (secure-world and coprocessor memory; speculative accesses to it are not
 * safe).
 */
static int mt6789_add_range(struct mt6789_range *r, int n, int max,
			    u64 start, u64 size)
{
	if (!size)
		return n;
	if (n == max) {
		/* Not fatal, but a region would be mapped or overlapped. */
		log_err("MT6789: more than %d reserved regions, 0x%llx+0x%llx ignored\n",
			max, start, size);
		return n;
	}
	r[n].start = start;
	r[n].size = size;

	return n + 1;
}

static int mt6789_reserved(const void *fdt, struct mt6789_range *r, int n,
			   int max, bool nomap_only)
{
	int parent, node, ac, sc, len, i;

	if (!fdt)
		return n;

	if (!nomap_only) {
		int count = fdt_num_mem_rsv(fdt);

		for (i = 0; i < count; i++) {
			u64 addr, size;

			if (!fdt_get_mem_rsv(fdt, i, &addr, &size))
				n = mt6789_add_range(r, n, max, addr, size);
		}
	}

	parent = fdt_path_offset(fdt, "/reserved-memory");
	if (parent < 0)
		return n;
	ac = fdt_address_cells(fdt, parent);
	sc = fdt_size_cells(fdt, parent);

	fdt_for_each_subnode(node, fdt, parent) {
		const fdt32_t *reg;

		if (!fdtdec_get_is_enabled(fdt, node))
			continue;
		if (nomap_only && !fdt_getprop(fdt, node, "no-map", NULL))
			continue;
		reg = fdt_getprop(fdt, node, "reg", &len);
		if (!reg)
			continue;
		len /= sizeof(*reg);
		for (i = 0; i + ac + sc <= len; i += ac + sc)
			n = mt6789_add_range(r, n, max,
					     fdt_read_number(reg + i, ac),
					     fdt_read_number(reg + i + ac, sc));
	}

	return n;
}

static void mt6789_sort(struct mt6789_range *r, int n)
{
	int i, j;

	for (i = 1; i < n; i++) {
		struct mt6789_range x = r[i];

		for (j = i; j > 0 && r[j - 1].start > x.start; j--)
			r[j] = r[j - 1];
		r[j] = x;
	}
}

/*
 * Map each DRAM bank as normal memory, minus the no-map reserved regions of
 * the control devicetree. Simple-framebuffer maps its own buffer when it
 * probes, so a no-map framebuffer still works. A region that holds LK's
 * devicetree stays mapped: U-Boot reads that tree after relocation.
 */
static void mt6789_build_mem_map(void)
{
	struct mt6789_range rsv[MT6789_MAX_RSV];
	struct mm_region *m = mt6789_mem_map;
	const void *lk = mt6789_lk_fdt();
	int nrsv, b, i, n = 0;

	nrsv = mt6789_reserved(gd->fdt_blob, rsv, 0, MT6789_MAX_RSV, true);
	if (lk) {
		u64 s = (ulong)lk, e = s + fdt_totalsize(lk);

		for (i = 0; i < nrsv; i++) {
			if (rsv[i].start < e && rsv[i].start + rsv[i].size > s)
				rsv[i--] = rsv[--nrsv];
		}
	}
	mt6789_sort(rsv, nrsv);

	for (b = 0; b < mt6789_nbanks; b++) {
		u64 cur = mt6789_banks[b].start;
		u64 end = cur + mt6789_banks[b].size;

		for (i = 0; i <= nrsv && n < MT6789_MAX_REGIONS - 1; i++) {
			/* Map [cur, stop), then skip the region. */
			u64 stop = i < nrsv ? max(rsv[i].start, cur) : end;
			u64 next = i < nrsv ? rsv[i].start + rsv[i].size : end;

			stop = min(stop, end);
			if (stop > cur) {
				m[n].virt = cur;
				m[n].phys = cur;
				m[n].size = stop - cur;
				m[n].attrs = PTE_BLOCK_MEMTYPE(MT_NORMAL) |
					     PTE_BLOCK_OUTER_SHARE;
				n++;
			}
			cur = max(cur, min(next, end));
		}
	}

	m[n].virt = 0;
	m[n].phys = 0;
	m[n].size = MT6789_MMIO_SIZE;
	m[n].attrs = PTE_BLOCK_MEMTYPE(MT_DEVICE_NGNRNE) | PTE_BLOCK_NON_SHARE |
		     PTE_BLOCK_PXN | PTE_BLOCK_UXN;
	n++;
	memset(&m[n], 0, sizeof(m[n]));
}

int dram_init(void)
{
	const void *lk = mt6789_lk_fdt();
	int ret = -ENODATA;

	/* LK patches the real DRAM size into its tree; ours only has a guess. */
	if (lk)
		ret = mt6789_parse_memory(lk);
	if (ret)
		ret = mt6789_parse_memory(gd->fdt_blob);
	if (ret)
		return ret;

	gd->ram_base = mt6789_banks[0].start;
	gd->ram_size = mt6789_banks[0].size;
	mt6789_build_mem_map();

	return 0;
}

int dram_init_banksize(void)
{
	int i;

	for (i = 0; i < mt6789_nbanks; i++) {
		gd->dram[i].start = mt6789_banks[i].start;
		gd->dram[i].size = mt6789_banks[i].size;
	}

	return 0;
}

/*
 * Relocate below 4 GiB (DMA masters such as MSDC are 32-bit) and below every
 * reserved region, from both trees: the framebuffer LK is still scanning out
 * sits right below 4 GiB, and LK may reserve memory our tree doesn't know.
 * Leave headroom for what U-Boot allocates below its own image.
 */
phys_addr_t board_get_usable_ram_top(phys_size_t total_size)
{
	struct mt6789_range rsv[2 * MT6789_MAX_RSV];
	u64 top = min_t(u64, gd->ram_base + gd->ram_size, SZ_4G);
	u64 need = ALIGN(total_size, SZ_1M) + SZ_128M;
	bool moved;
	int n, i;

	n = mt6789_reserved(gd->fdt_blob, rsv, 0, ARRAY_SIZE(rsv), false);
	n = mt6789_reserved(mt6789_lk_fdt(), rsv, n, ARRAY_SIZE(rsv), false);

	do {
		moved = false;
		for (i = 0; i < n; i++) {
			u64 s = rsv[i].start, e = s + rsv[i].size;

			if (s < top && e > top - need) {
				top = ALIGN_DOWN(s, SZ_2M);
				moved = true;
			}
		}
	} while (moved && top > gd->ram_base + need);

	return top;
}

void reset_cpu(void)
{
	psci_system_reset();
}

int print_cpuinfo(void)
{
	printf("CPU:   MediaTek MT6789\n");
	return 0;
}
