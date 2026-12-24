// SPDX-License-Identifier: GPL-2.0-only
/*
 * MediaTek MT6375 USB OTG boost regulator
 *
 * The MT6375 charger's converter runs as a boost to supply VBUS.
 */

#include <linux/bits.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/regulator/driver.h>

#define MT6375_REG_TM_PAS_CODE1	0x107
#define MT6375_REG_CHG_TOP1	0x120
#define MT6375_REG_CHG_TOP2	0x121
#define MT6375_REG_CHG_VSYS	0x129
#define MT6375_REG_OTG_V	0x131
#define MT6375_REG_OTG_C	0x132
#define MT6375_REG_CHG_DUMY0	0x135
#define MT6375_REG_CHG_HD_BUCK5	0x140

#define MT6375_OTG_EN		BIT(2)
#define MT6375_OTG_CV_MASK	GENMASK(5, 0)
#define MT6375_OTG_CC_MASK	GENMASK(2, 0)
#define MT6375_TM_PAS_CODE	0x69

/*
 * The converter runs as a buck while charging and as a boost while supplying
 * VBUS; switching frequency, compensation clamp, ramp offset and the VSYS
 * bleeder are set differently for each. Two of these registers are only
 * writable with the test-mode pass code set.
 */
static const struct {
	unsigned int reg;
	unsigned int mask;
	unsigned int buck;
	unsigned int boost;
} mt6375_otg_boost_params[] = {
	{ MT6375_REG_CHG_TOP2, GENMASK(7, 6), 1, 0 },
	{ MT6375_REG_CHG_DUMY0, GENMASK(1, 0), 0, 3 },
	{ MT6375_REG_CHG_HD_BUCK5, GENMASK(7, 6), 1, 3 },
	{ MT6375_REG_CHG_VSYS, BIT(7), 1, 0 },
};

static int mt6375_otg_set_boost_params(struct regmap *regmap, bool boost)
{
	unsigned int val;
	int i, ret, ret2;

	ret = regmap_write(regmap, MT6375_REG_TM_PAS_CODE1, MT6375_TM_PAS_CODE);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(mt6375_otg_boost_params); i++) {
		val = boost ? mt6375_otg_boost_params[i].boost :
			      mt6375_otg_boost_params[i].buck;
		ret = regmap_update_bits(regmap, mt6375_otg_boost_params[i].reg,
					 mt6375_otg_boost_params[i].mask,
					 val << __ffs(mt6375_otg_boost_params[i].mask));
		if (ret)
			break;
	}

	ret2 = regmap_write(regmap, MT6375_REG_TM_PAS_CODE1, 0);

	return ret ?: ret2;
}

static int mt6375_otg_enable(struct regulator_dev *rdev)
{
	int ret;

	ret = mt6375_otg_set_boost_params(rdev->regmap, true);
	if (ret)
		return ret;

	ret = regulator_enable_regmap(rdev);
	if (ret)
		mt6375_otg_set_boost_params(rdev->regmap, false);

	return ret;
}

static int mt6375_otg_disable(struct regulator_dev *rdev)
{
	int ret;

	ret = regulator_disable_regmap(rdev);
	if (ret)
		return ret;

	return mt6375_otg_set_boost_params(rdev->regmap, false);
}

static const struct regulator_ops mt6375_otg_ops = {
	.enable = mt6375_otg_enable,
	.disable = mt6375_otg_disable,
	.is_enabled = regulator_is_enabled_regmap,
	.list_voltage = regulator_list_voltage_linear,
	.set_voltage_sel = regulator_set_voltage_sel_regmap,
	.get_voltage_sel = regulator_get_voltage_sel_regmap,
	.set_current_limit = regulator_set_current_limit_regmap,
	.get_current_limit = regulator_get_current_limit_regmap,
};

static const unsigned int mt6375_otg_cc_ua[] = {
	500000, 700000, 1100000, 1300000, 1800000, 2100000, 2400000,
};

static const struct regulator_desc mt6375_otg_desc = {
	.name = "mt6375-usb-otg-vbus",
	.of_match = "usb-otg-vbus-regulator",
	.ops = &mt6375_otg_ops,
	.owner = THIS_MODULE,
	.type = REGULATOR_VOLTAGE,
	.min_uV = 4850000,
	.uV_step = 25000,
	.linear_min_sel = 20,
	.n_voltages = 47,
	.vsel_reg = MT6375_REG_OTG_V,
	.vsel_mask = MT6375_OTG_CV_MASK,
	.curr_table = mt6375_otg_cc_ua,
	.n_current_limits = ARRAY_SIZE(mt6375_otg_cc_ua),
	.csel_reg = MT6375_REG_OTG_C,
	.csel_mask = MT6375_OTG_CC_MASK,
	.enable_reg = MT6375_REG_CHG_TOP1,
	.enable_mask = MT6375_OTG_EN,
};

static int mt6375_otg_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct regulator_config cfg = { };
	struct regulator_dev *rdev;

	/* Its node is a child of the sub-PMIC's, found by its name */
	cfg.dev = dev->parent;
	cfg.regmap = dev_get_regmap(dev->parent, NULL);
	if (!cfg.regmap)
		return dev_err_probe(dev, -ENODEV, "Failed to get regmap\n");

	rdev = devm_regulator_register(dev, &mt6375_otg_desc, &cfg);
	if (IS_ERR(rdev))
		return dev_err_probe(dev, PTR_ERR(rdev),
				     "Failed to register regulator\n");

	return 0;
}

static const struct platform_device_id mt6375_otg_id_table[] = {
	{ .name = "mt6375-otg-regulator" },
	{ }
};
MODULE_DEVICE_TABLE(platform, mt6375_otg_id_table);

static struct platform_driver mt6375_otg_driver = {
	.driver = {
		.name = "mt6375-otg-regulator",
	},
	.id_table = mt6375_otg_id_table,
	.probe = mt6375_otg_probe,
};
module_platform_driver(mt6375_otg_driver);

MODULE_DESCRIPTION("MediaTek MT6375 USB OTG boost regulator driver");
MODULE_LICENSE("GPL");
