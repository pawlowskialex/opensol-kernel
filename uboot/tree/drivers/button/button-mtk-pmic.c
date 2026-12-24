// SPDX-License-Identifier: GPL-2.0
/*
 * Power and home keys of MediaTek MT6358-family PMICs (MT6358, MT6366),
 * read through the PMIC wrapper. Same binding and registers as Linux's
 * mtk-pmic-keys: the first subnode of the keys node is the power key, the
 * second the home key; each has "linux,keycodes".
 */

#include <button.h>
#include <dm.h>
#include <dm/device-internal.h>
#include <dm/lists.h>
#include <power/pmic.h>
#include <dt-bindings/input/linux-event-codes.h>
#include <linux/bitops.h>

#define MT6358_TOPSTATUS	0x28

/* Debounced key status bits; a bit reads 0 while its key is pressed. */
static const u32 mt6358_key_masks[] = { BIT(1), BIT(3) };	/* power, home */

struct mtk_pmic_key_priv {
	u32 mask;
	int code;
};

static enum button_state_t mtk_pmic_key_get_state(struct udevice *dev)
{
	struct mtk_pmic_key_priv *priv = dev_get_priv(dev);
	int reg;

	if (!priv->mask)
		return BUTTON_OFF;
	reg = pmic_reg_read(dev->parent->parent, MT6358_TOPSTATUS);
	if (reg < 0)
		return reg;

	return reg & priv->mask ? BUTTON_OFF : BUTTON_ON;
}

static int mtk_pmic_key_get_code(struct udevice *dev)
{
	struct mtk_pmic_key_priv *priv = dev_get_priv(dev);

	return priv->code;
}

static int mtk_pmic_key_probe(struct udevice *dev)
{
	struct button_uc_plat *uc_plat = dev_get_uclass_plat(dev);
	struct mtk_pmic_key_priv *priv = dev_get_priv(dev);
	ofnode node;
	int i = 0;

	/* The keys node itself is only a container. */
	if (!uc_plat->label)
		return 0;

	dev_for_each_subnode(node, dev->parent) {
		if (ofnode_equal(node, dev_ofnode(dev)))
			break;
		i++;
	}
	if (i >= ARRAY_SIZE(mt6358_key_masks))
		return -EINVAL;
	priv->mask = mt6358_key_masks[i];

	return dev_read_u32(dev, "linux,keycodes", (u32 *)&priv->code);
}

static int mtk_pmic_keys_bind(struct udevice *parent)
{
	struct button_uc_plat *uc_plat;
	struct udevice *dev;
	ofnode node;
	int ret;

	dev_for_each_subnode(node, parent) {
		const char *label = ofnode_get_name(node);
		u32 code = 0;

		/* Label by function, so "button Volume Up" finds the home key */
		ofnode_read_u32(node, "linux,keycodes", &code);
		if (code == KEY_POWER)
			label = "Power";
		else if (code == KEY_VOLUMEUP)
			label = "Volume Up";
		else if (code == KEY_VOLUMEDOWN)
			label = "Volume Down";

		ret = device_bind_driver_to_node(parent, "mtk_pmic_keys", label,
						 node, &dev);
		if (ret)
			return ret;
		uc_plat = dev_get_uclass_plat(dev);
		uc_plat->label = label;
	}

	return 0;
}

static const struct button_ops mtk_pmic_key_ops = {
	.get_state = mtk_pmic_key_get_state,
	.get_code = mtk_pmic_key_get_code,
};

static const struct udevice_id mtk_pmic_keys_ids[] = {
	{ .compatible = "mediatek,mt6358-keys" },
	{ }
};

U_BOOT_DRIVER(mtk_pmic_keys) = {
	.name = "mtk_pmic_keys",
	.id = UCLASS_BUTTON,
	.of_match = mtk_pmic_keys_ids,
	.bind = mtk_pmic_keys_bind,
	.probe = mtk_pmic_key_probe,
	.ops = &mtk_pmic_key_ops,
	.priv_auto = sizeof(struct mtk_pmic_key_priv),
};
