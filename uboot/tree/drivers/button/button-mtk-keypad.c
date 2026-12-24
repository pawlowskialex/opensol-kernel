// SPDX-License-Identifier: GPL-2.0
/*
 * MediaTek matrix keypad (MT6779 and later, e.g. MT6789) as buttons.
 * Same binding and register layout as Linux's mt6779-keypad: one button
 * per "linux,keymap" entry; single-key mode, where key (row, col) is
 * number row * 9 + col and its state bit is bit (number % 16) of the
 * 32-bit memory register number / 16 (0 = pressed).
 */

#include <button.h>
#include <clk.h>
#include <dm.h>
#include <malloc.h>
#include <asm/io.h>
#include <dm/device_compat.h>
#include <dm/device-internal.h>
#include <dm/lists.h>
#include <dt-bindings/input/linux-event-codes.h>
#include <linux/bitfield.h>
#include <linux/bitops.h>

#define MTK_KPD_MEM		0x0004
#define MTK_KPD_MEM_KEYS	16	/* key bits per 32-bit MEM register */
#define MTK_KPD_DEBOUNCE	0x0018
#define MTK_KPD_DEBOUNCE_MASK	GENMASK(13, 0)
#define MTK_KPD_DEBOUNCE_MAX_MS	256
#define MTK_KPD_SEL		0x0020
#define MTK_KPD_SEL_COL		GENMASK(15, 10)
#define MTK_KPD_SEL_ROW		GENMASK(9, 4)
#define MTK_KPD_SEL_COLMASK(c)	GENMASK((c) + 9, 10)
#define MTK_KPD_SEL_ROWMASK(r)	GENMASK((r) + 3, 4)
/* Single-key mode numbers the keys row by row, 9 per row. */
#define MTK_KPD_KEYS_PER_ROW	9

struct mtk_keypad_priv {
	void __iomem *base;
};

/* Per key (child device) */
struct mtk_keypad_key {
	unsigned int number;
	int code;
};

static enum button_state_t mtk_keypad_get_state(struct udevice *dev)
{
	struct mtk_keypad_key *key = dev_get_plat(dev);
	struct mtk_keypad_priv *priv;
	u32 mem;

	if (!key)
		return BUTTON_OFF;
	priv = dev_get_priv(dev->parent);
	mem = readl(priv->base + MTK_KPD_MEM +
		    key->number / MTK_KPD_MEM_KEYS * 4);

	return mem & BIT(key->number % MTK_KPD_MEM_KEYS) ?
	       BUTTON_OFF : BUTTON_ON;
}

static int mtk_keypad_get_code(struct udevice *dev)
{
	struct mtk_keypad_key *key = dev_get_plat(dev);

	return key ? key->code : -ENODATA;
}

static const char *mtk_keypad_label(int code, unsigned int row, unsigned int col)
{
	char buf[24];

	switch (code) {
	case KEY_VOLUMEUP:
		return "Volume Up";
	case KEY_VOLUMEDOWN:
		return "Volume Down";
	case KEY_POWER:
		return "Power";
	}
	snprintf(buf, sizeof(buf), "Key %u,%u", row, col);

	return strdup(buf);
}

static int mtk_keypad_bind(struct udevice *parent)
{
	u32 rows, cols, map[64];
	int n, i, ret;

	n = dev_read_size(parent, "linux,keymap");
	if (n <= 0)
		return 0;
	n /= sizeof(u32);
	if (n > ARRAY_SIZE(map))
		return -E2BIG;
	ret = dev_read_u32(parent, "keypad,num-rows", &rows);
	ret = ret ?: dev_read_u32(parent, "keypad,num-columns", &cols);
	ret = ret ?: dev_read_u32_array(parent, "linux,keymap", map, n);
	if (ret)
		return ret;

	for (i = 0; i < n; i++) {
		unsigned int row = map[i] >> 24, col = (map[i] >> 16) & 0xff;
		struct button_uc_plat *uc_plat;
		struct mtk_keypad_key *key;
		struct udevice *dev;
		char name[24];

		if (row >= rows || col >= cols)
			return -EINVAL;
		key = calloc(1, sizeof(*key));
		if (!key)
			return -ENOMEM;
		key->number = row * MTK_KPD_KEYS_PER_ROW + col;
		key->code = map[i] & 0xffff;
		snprintf(name, sizeof(name), "kpd-%u-%u", row, col);
		ret = device_bind_driver(parent, "mtk_keypad_key", strdup(name), &dev);
		if (ret)
			return ret;
		dev_set_plat(dev, key);
		uc_plat = dev_get_uclass_plat(dev);
		uc_plat->label = mtk_keypad_label(key->code, row, col);
	}

	return 0;
}

/*
 * Scan the rows and columns in use, as Linux does: clock on, debounce time
 * from "debounce-delay-ms" (default 16 ms) in units of 1/32 ms.
 */
static int mtk_keypad_probe(struct udevice *dev)
{
	struct mtk_keypad_priv *priv = dev_get_priv(dev);
	u32 rows, cols, debounce;
	struct clk clk;
	int ret;

	priv->base = dev_read_addr_ptr(dev);
	if (!priv->base)
		return -EINVAL;
	if (dev_read_u32(dev, "keypad,num-rows", &rows) ||
	    dev_read_u32(dev, "keypad,num-columns", &cols))
		return -EINVAL;
	if (dev_read_u32_default(dev, "mediatek,keys-per-group", 1) != 1) {
		dev_err(dev, "double-key mode is not supported\n");
		return -EOPNOTSUPP;
	}
	debounce = dev_read_u32_default(dev, "debounce-delay-ms", 16);
	if (debounce > MTK_KPD_DEBOUNCE_MAX_MS) {
		dev_err(dev, "debounce time %u ms exceeds %u ms\n", debounce,
			MTK_KPD_DEBOUNCE_MAX_MS);
		return -EINVAL;
	}

	ret = clk_get_by_name(dev, "kpd", &clk);
	if (!ret)
		ret = clk_enable(&clk);
	if (ret) {
		dev_err(dev, "can't enable the kpd clock: %d\n", ret);
		return ret;
	}

	writel(debounce * 32 & MTK_KPD_DEBOUNCE_MASK,
	       priv->base + MTK_KPD_DEBOUNCE);
	clrsetbits_le32(priv->base + MTK_KPD_SEL, MTK_KPD_SEL_ROW,
			MTK_KPD_SEL_ROWMASK(rows));
	clrsetbits_le32(priv->base + MTK_KPD_SEL, MTK_KPD_SEL_COL,
			MTK_KPD_SEL_COLMASK(cols));

	return 0;
}

static const struct button_ops mtk_keypad_ops = {
	.get_state = mtk_keypad_get_state,
	.get_code = mtk_keypad_get_code,
};

static const struct udevice_id mtk_keypad_ids[] = {
	{ .compatible = "mediatek,mt6779-keypad" },
	{ }
};

U_BOOT_DRIVER(mtk_keypad) = {
	.name = "mtk_keypad",
	.id = UCLASS_BUTTON,
	.of_match = mtk_keypad_ids,
	.bind = mtk_keypad_bind,
	.probe = mtk_keypad_probe,
	.ops = &mtk_keypad_ops,
	.priv_auto = sizeof(struct mtk_keypad_priv),
};

U_BOOT_DRIVER(mtk_keypad_key) = {
	.name = "mtk_keypad_key",
	.id = UCLASS_BUTTON,
	.ops = &mtk_keypad_ops,
};
