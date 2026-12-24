// SPDX-License-Identifier: GPL-2.0-only
/*
 * Richtek RT4539 6-channel WLED backlight driver
 *
 * Copyright (c) 2026 Alex Pawlowski <pawlowski.alx@gmail.com>
 *
 * Datasheet: Richtek DS4539-01 (August 2022)
 */

#include <linux/backlight.h>
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/mod_devicetable.h>
#include <linux/property.h>
#include <linux/regmap.h>

#define RT4539_REG_CURRENT		0x02
#define RT4539_REG_BRIGHTNESS_CFG	0x03
#define RT4539_REG_BRIGHTNESS_MSB	0x04
#define RT4539_REG_BRIGHTNESS_LSB	0x05
#define RT4539_REG_CONTROL		0x07
#define RT4539_REG_ENABLE		0x0b

#define RT4539_BRIGHTNESS_BITS_MASK	GENMASK(2, 0)
#define RT4539_BRIGHTNESS_BITS_12	0x4
#define RT4539_SOURCE_MASK		GENMASK(1, 0)
#define RT4539_SOURCE_I2C		0x1
#define RT4539_FB_EN_MASK		GENMASK(6, 1)
#define RT4539_BL_EN			BIT(7)

#define RT4539_NUM_SINKS		6
#define RT4539_MAX_BRIGHTNESS		4095

/* ILED = 10.04 mA + (code - 0x2f) * 0.12 mA, codes 0x2f..0xff */
#define RT4539_CURRENT_MIN_UA		10040
#define RT4539_CURRENT_MAX_UA		35000
#define RT4539_CURRENT_STEP_UA		120
#define RT4539_CURRENT_MIN_CODE		0x2f

/* Time from EN high until the registers can be written */
#define RT4539_EN_DELAY_MS		20

struct rt4539 {
	struct regmap *regmap;
	struct gpio_desc *enable_gpio;
	u8 sinks;
	u8 current_code;
	bool enabled;
};

static const struct regmap_config rt4539_regmap_config = {
	.reg_bits = 8,
	.val_bits = 8,
	/* 0xff programs the one-time-programmable memory: keep it out of reach */
	.max_register = RT4539_REG_ENABLE,
};

static int rt4539_write_brightness(struct rt4539 *rt, unsigned int brightness)
{
	u8 val[2] = { brightness >> 8, brightness & 0xff };

	/* The new level only takes effect after both registers are written */
	return regmap_bulk_write(rt->regmap, RT4539_REG_BRIGHTNESS_MSB,
				 val, ARRAY_SIZE(val));
}

static int rt4539_power_on(struct rt4539 *rt, unsigned int brightness)
{
	int ret;

	gpiod_set_value_cansleep(rt->enable_gpio, 1);
	msleep(RT4539_EN_DELAY_MS);

	ret = regmap_write(rt->regmap, RT4539_REG_CURRENT, rt->current_code);
	if (ret)
		goto err;

	ret = regmap_update_bits(rt->regmap, RT4539_REG_BRIGHTNESS_CFG,
				 RT4539_BRIGHTNESS_BITS_MASK,
				 RT4539_BRIGHTNESS_BITS_12);
	if (ret)
		goto err;

	ret = regmap_update_bits(rt->regmap, RT4539_REG_CONTROL,
				 RT4539_SOURCE_MASK, RT4539_SOURCE_I2C);
	if (ret)
		goto err;

	ret = regmap_update_bits(rt->regmap, RT4539_REG_ENABLE,
				 RT4539_BL_EN | RT4539_FB_EN_MASK, rt->sinks);
	if (ret)
		goto err;

	ret = rt4539_write_brightness(rt, brightness);
	if (ret)
		goto err;

	ret = regmap_update_bits(rt->regmap, RT4539_REG_ENABLE,
				 RT4539_BL_EN, RT4539_BL_EN);
	if (ret)
		goto err;

	rt->enabled = true;
	return 0;

err:
	gpiod_set_value_cansleep(rt->enable_gpio, 0);
	return ret;
}

static int rt4539_power_off(struct rt4539 *rt)
{
	int ret;

	ret = regmap_update_bits(rt->regmap, RT4539_REG_ENABLE,
				 RT4539_BL_EN, 0);
	gpiod_set_value_cansleep(rt->enable_gpio, 0);
	rt->enabled = false;

	return ret;
}

static int rt4539_update_status(struct backlight_device *bl)
{
	struct rt4539 *rt = bl_get_data(bl);
	unsigned int brightness = backlight_get_brightness(bl);

	if (!brightness)
		return rt->enabled ? rt4539_power_off(rt) : 0;

	if (!rt->enabled)
		return rt4539_power_on(rt, brightness);

	return rt4539_write_brightness(rt, brightness);
}

static const struct backlight_ops rt4539_backlight_ops = {
	.options = BL_CORE_SUSPENDRESUME,
	.update_status = rt4539_update_status,
};

static int rt4539_parse_dt(struct device *dev, struct rt4539 *rt)
{
	u32 sources[RT4539_NUM_SINKS];
	u32 current_ua;
	int count, i, ret;

	count = device_property_count_u32(dev, "led-sources");
	if (count < 1 || count > RT4539_NUM_SINKS)
		return dev_err_probe(dev, -EINVAL, "invalid led-sources\n");

	ret = device_property_read_u32_array(dev, "led-sources", sources, count);
	if (ret)
		return dev_err_probe(dev, ret, "failed to read led-sources\n");

	for (i = 0; i < count; i++) {
		if (sources[i] >= RT4539_NUM_SINKS)
			return dev_err_probe(dev, -EINVAL,
					     "invalid LED sink %u\n", sources[i]);
		/* FB1_EN is bit 1 */
		rt->sinks |= BIT(sources[i] + 1);
	}

	ret = device_property_read_u32(dev, "led-max-microamp", &current_ua);
	if (ret)
		return dev_err_probe(dev, ret, "missing led-max-microamp\n");
	if (current_ua < RT4539_CURRENT_MIN_UA ||
	    current_ua > RT4539_CURRENT_MAX_UA)
		return dev_err_probe(dev, -EINVAL,
				     "led-max-microamp out of range: %u\n",
				     current_ua);

	rt->current_code = RT4539_CURRENT_MIN_CODE +
		DIV_ROUND_CLOSEST(current_ua - RT4539_CURRENT_MIN_UA,
				  RT4539_CURRENT_STEP_UA);

	return 0;
}

static int rt4539_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct backlight_properties props = {
		.type = BACKLIGHT_RAW,
		.scale = BACKLIGHT_SCALE_LINEAR,
		.max_brightness = RT4539_MAX_BRIGHTNESS,
	};
	struct backlight_device *bl;
	const char *name = NULL;
	struct rt4539 *rt;
	u32 brightness = 0;
	int ret;

	rt = devm_kzalloc(dev, sizeof(*rt), GFP_KERNEL);
	if (!rt)
		return -ENOMEM;

	ret = rt4539_parse_dt(dev, rt);
	if (ret)
		return ret;

	rt->regmap = devm_regmap_init_i2c(client, &rt4539_regmap_config);
	if (IS_ERR(rt->regmap))
		return dev_err_probe(dev, PTR_ERR(rt->regmap),
				     "failed to init regmap\n");

	/* Start from a known, powered-down state */
	rt->enable_gpio = devm_gpiod_get_optional(dev, "enable", GPIOD_OUT_LOW);
	if (IS_ERR(rt->enable_gpio))
		return dev_err_probe(dev, PTR_ERR(rt->enable_gpio),
				     "failed to get enable GPIO\n");

	device_property_read_u32(dev, "default-brightness", &brightness);
	props.brightness = min_t(u32, brightness, RT4539_MAX_BRIGHTNESS);
	device_property_read_string(dev, "label", &name);

	bl = devm_backlight_device_register(dev, name ?: dev_name(dev), dev, rt,
					    &rt4539_backlight_ops, &props);
	if (IS_ERR(bl))
		return dev_err_probe(dev, PTR_ERR(bl),
				     "failed to register backlight\n");

	i2c_set_clientdata(client, bl);

	return backlight_update_status(bl);
}

static void rt4539_remove(struct i2c_client *client)
{
	struct backlight_device *bl = i2c_get_clientdata(client);

	bl->props.brightness = 0;
	backlight_update_status(bl);
}

static const struct of_device_id rt4539_of_match[] = {
	{ .compatible = "richtek,rt4539" },
	{ }
};
MODULE_DEVICE_TABLE(of, rt4539_of_match);

static struct i2c_driver rt4539_driver = {
	.driver = {
		.name = "rt4539",
		.of_match_table = rt4539_of_match,
	},
	.probe = rt4539_probe,
	.remove = rt4539_remove,
};
module_i2c_driver(rt4539_driver);

MODULE_AUTHOR("Alex Pawlowski <pawlowski.alx@gmail.com>");
MODULE_DESCRIPTION("Richtek RT4539 WLED backlight driver");
MODULE_LICENSE("GPL");
