// SPDX-License-Identifier: GPL-2.0-only
/*
 * ELAN MN29005 ambient light and proximity sensor
 *
 * Only the ambient light sensor is supported. The chip is idle between
 * reads: each read powers the ALS up, waits for one conversion and powers
 * it down again. The driver steps through three sensitivity ranges until
 * the result neither saturates nor drops into the low end of the range,
 * and reports counts scaled to the most sensitive range.
 *
 * There is no public datasheet; the register layout follows MediaTek's
 * GPL driver for the part (mn29xxx).
 */

#include <linux/bitfield.h>
#include <linux/bits.h>
#include <linux/i2c.h>
#include <linux/iio/iio.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/regmap.h>
#include <linux/regulator/consumer.h>
#include <linux/unaligned.h>

#define MN29005_REG_ENABLE		0x00
#define MN29005_ENABLE_MODE		GENMASK(1, 0)
#define MN29005_MODE_IDLE		0
#define MN29005_MODE_ALS		1
#define MN29005_REG_INT_CTRL		0x01
/* ALS from the clear and IR pixels, dark pixel off; 1 MHz wait clock */
#define MN29005_INT_CTRL_DEFAULT	0x0e
#define MN29005_REG_RESET		0x02
#define MN29005_RESET_POWER_OFF		BIT(0)
#define MN29005_RESET_RUN		BIT(1)
#define MN29005_REG_REV_ID		0x03
#define MN29005_ID			0x88
#define MN29005_REG_ALS_CFG		0x10
#define MN29005_ALS_CFG_GAIN		GENMASK(1, 0)
#define MN29005_ALS_CFG_INTT		GENMASK(5, 2)
#define MN29005_REG_ALS_FILT		0x11
#define MN29005_ALS_FILT_CYCLE		GENMASK(3, 0)
#define MN29005_ALS_FILT_INT_CH1	BIT(4)
#define MN29005_REG_ALS_INT		0x12
#define MN29005_REG_ALS_ILT		0x30
#define MN29005_REG_ALS_IHT		0x32
#define MN29005_REG_ALS_STATUS		0x38
#define MN29005_ALS_STATUS_SAT		GENMASK(7, 5)
#define MN29005_ALS_STATUS_CMP_H	BIT(4)
#define MN29005_ALS_STATUS_CMP_L	BIT(3)
#define MN29005_ALS_STATUS_CMP_RUN	BIT(1)
#define MN29005_ALS_STATUS_LOCK		BIT(0)
#define MN29005_REG_ALS_C1DATA		0x3b
#define MN29005_REG_MAX			0x5b

/*
 * The comparator flags mark a finished conversion: with the low threshold
 * above the high one, every result sets exactly one of them.
 */
#define MN29005_ALS_ILT			1001
#define MN29005_ALS_IHT			1000

/* Leave a range above this count, or when the ADC saturates. */
#define MN29005_COUNTS_HIGH		60000

#define MN29005_POLL_US			5000
#define MN29005_TIMEOUT_US		500000

struct mn29005_range {
	u8 gain;
	u8 intt;
	u8 cycle;
	/* Below this count, the next more sensitive range is used. */
	u16 low;
	/* Counts of this range in units of the most sensitive one */
	u16 mult;
};

/*
 * Gain x64/x8/x1 with 1024/512/128 integration steps, averaged over 2/4/16
 * cycles so that a conversion takes about the same time in every range.
 */
static const struct mn29005_range mn29005_ranges[] = {
	{ .gain = 0, .intt = 10, .cycle = 1, .low = 0, .mult = 1 },
	{ .gain = 1, .intt = 8, .cycle = 2, .low = 3000, .mult = 16 },
	{ .gain = 3, .intt = 6, .cycle = 4, .low = 1000, .mult = 512 },
};

struct mn29005_data {
	struct regmap *regmap;
	/* Serialises measurements and protects the range */
	struct mutex lock;
	unsigned int range;
};

static int mn29005_power_off(struct mn29005_data *data)
{
	int ret;

	ret = regmap_write(data->regmap, MN29005_REG_RESET,
			   MN29005_RESET_POWER_OFF);
	if (ret)
		return ret;

	return regmap_write(data->regmap, MN29005_REG_ENABLE,
			    FIELD_PREP(MN29005_ENABLE_MODE, MN29005_MODE_IDLE));
}

/* Clear the comparator flags so that they mark the next conversion. */
static int mn29005_restart_comparator(struct mn29005_data *data)
{
	int ret;

	ret = regmap_write(data->regmap, MN29005_REG_ALS_STATUS,
			   MN29005_ALS_STATUS_LOCK);
	if (ret)
		return ret;

	return regmap_write(data->regmap, MN29005_REG_ALS_STATUS,
			    MN29005_ALS_STATUS_CMP_RUN);
}

static bool mn29005_conversion_done(unsigned int status)
{
	return !(status & MN29005_ALS_STATUS_CMP_H) !=
	       !(status & MN29005_ALS_STATUS_CMP_L);
}

static int mn29005_measure(struct mn29005_data *data,
			   const struct mn29005_range *r, u16 *counts,
			   bool *saturated)
{
	struct regmap *map = data->regmap;
	unsigned int status;
	u8 buf[5];
	int ret;

	ret = regmap_write(map, MN29005_REG_RESET, MN29005_RESET_RUN);
	if (ret)
		return ret;

	ret = mn29005_restart_comparator(data);
	if (ret)
		goto power_off;

	ret = regmap_write(map, MN29005_REG_RESET, MN29005_RESET_POWER_OFF);
	if (ret)
		goto power_off;

	ret = regmap_write(map, MN29005_REG_ALS_CFG,
			   FIELD_PREP(MN29005_ALS_CFG_INTT, r->intt) |
			   FIELD_PREP(MN29005_ALS_CFG_GAIN, r->gain));
	if (ret)
		goto power_off;

	ret = regmap_write(map, MN29005_REG_ALS_FILT,
			   MN29005_ALS_FILT_INT_CH1 |
			   FIELD_PREP(MN29005_ALS_FILT_CYCLE, r->cycle));
	if (ret)
		goto power_off;

	ret = regmap_write(map, MN29005_REG_ENABLE,
			   FIELD_PREP(MN29005_ENABLE_MODE, MN29005_MODE_ALS));
	if (ret)
		goto power_off;

	ret = regmap_write(map, MN29005_REG_RESET, MN29005_RESET_RUN);
	if (ret)
		goto power_off;

	ret = regmap_read_poll_timeout(map, MN29005_REG_ALS_STATUS, status,
				       mn29005_conversion_done(status),
				       MN29005_POLL_US, MN29005_TIMEOUT_US);
	if (ret)
		goto power_off;

	ret = regmap_bulk_read(map, MN29005_REG_ALS_STATUS, buf, sizeof(buf));
	if (ret)
		goto power_off;

	*saturated = buf[0] & MN29005_ALS_STATUS_SAT;
	*counts = get_unaligned_le16(&buf[MN29005_REG_ALS_C1DATA -
					  MN29005_REG_ALS_STATUS]);

	ret = mn29005_restart_comparator(data);

power_off:
	if (ret) {
		mn29005_power_off(data);
		return ret;
	}

	return mn29005_power_off(data);
}

static int mn29005_read_light(struct mn29005_data *data, int *val)
{
	const struct mn29005_range *r;
	unsigned int tries;
	bool saturated;
	u16 counts;
	int ret;

	guard(mutex)(&data->lock);

	for (tries = 0; tries < ARRAY_SIZE(mn29005_ranges); tries++) {
		r = &mn29005_ranges[data->range];

		ret = mn29005_measure(data, r, &counts, &saturated);
		if (ret)
			return ret;

		if ((saturated || counts > MN29005_COUNTS_HIGH) &&
		    data->range < ARRAY_SIZE(mn29005_ranges) - 1)
			data->range++;
		else if (counts < r->low)
			data->range--;
		else
			break;
	}

	*val = counts * r->mult;

	return IIO_VAL_INT;
}

static int mn29005_read_raw(struct iio_dev *indio_dev,
			    struct iio_chan_spec const *chan,
			    int *val, int *val2, long mask)
{
	struct mn29005_data *data = iio_priv(indio_dev);

	switch (mask) {
	case IIO_CHAN_INFO_RAW:
		return mn29005_read_light(data, val);
	default:
		return -EINVAL;
	}
}

static const struct iio_info mn29005_info = {
	.read_raw = mn29005_read_raw,
};

static const struct iio_chan_spec mn29005_channels[] = {
	{
		.type = IIO_LIGHT,
		.info_mask_separate = BIT(IIO_CHAN_INFO_RAW),
	},
};

static const struct regmap_config mn29005_regmap_config = {
	.reg_bits = 8,
	.val_bits = 8,
	.max_register = MN29005_REG_MAX,
};

static int mn29005_init(struct mn29005_data *data)
{
	__le16 thresholds[2] = {
		cpu_to_le16(MN29005_ALS_ILT),
		cpu_to_le16(MN29005_ALS_IHT),
	};
	int ret;

	ret = mn29005_power_off(data);
	if (ret)
		return ret;

	ret = regmap_write(data->regmap, MN29005_REG_INT_CTRL,
			   MN29005_INT_CTRL_DEFAULT);
	if (ret)
		return ret;

	/* Interrupt output off */
	ret = regmap_write(data->regmap, MN29005_REG_ALS_INT, 0);
	if (ret)
		return ret;

	return regmap_bulk_write(data->regmap, MN29005_REG_ALS_ILT,
				 thresholds, sizeof(thresholds));
}

static int mn29005_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct mn29005_data *data;
	struct iio_dev *indio_dev;
	u8 id[2];
	int ret;

	indio_dev = devm_iio_device_alloc(dev, sizeof(*data));
	if (!indio_dev)
		return -ENOMEM;

	data = iio_priv(indio_dev);
	data->range = 1;

	ret = devm_mutex_init(dev, &data->lock);
	if (ret)
		return ret;

	data->regmap = devm_regmap_init_i2c(client, &mn29005_regmap_config);
	if (IS_ERR(data->regmap))
		return dev_err_probe(dev, PTR_ERR(data->regmap),
				     "failed to init regmap\n");

	ret = devm_regulator_get_enable(dev, "vdd");
	if (ret)
		return dev_err_probe(dev, ret, "failed to enable vdd\n");

	ret = regmap_bulk_read(data->regmap, MN29005_REG_REV_ID, id, sizeof(id));
	if (ret)
		return dev_err_probe(dev, ret, "failed to read the chip ID\n");

	if (id[0] != MN29005_ID)
		dev_info(dev, "unknown chip ID 0x%02x\n", id[0]);

	ret = mn29005_init(data);
	if (ret)
		return dev_err_probe(dev, ret, "failed to initialise\n");

	indio_dev->name = "mn29005";
	indio_dev->info = &mn29005_info;
	indio_dev->channels = mn29005_channels;
	indio_dev->num_channels = ARRAY_SIZE(mn29005_channels);
	indio_dev->modes = INDIO_DIRECT_MODE;

	return devm_iio_device_register(dev, indio_dev);
}

static const struct i2c_device_id mn29005_id[] = {
	{ "mn29005" },
	{ }
};
MODULE_DEVICE_TABLE(i2c, mn29005_id);

static const struct of_device_id mn29005_of_match[] = {
	{ .compatible = "elan,mn29005" },
	{ }
};
MODULE_DEVICE_TABLE(of, mn29005_of_match);

static struct i2c_driver mn29005_driver = {
	.driver = {
		.name = "mn29005",
		.of_match_table = mn29005_of_match,
	},
	.probe = mn29005_probe,
	.id_table = mn29005_id,
};
module_i2c_driver(mn29005_driver);

MODULE_AUTHOR("Alex Pawlowski <pawlowski.alx@gmail.com>");
MODULE_DESCRIPTION("ELAN MN29005 ambient light sensor driver");
MODULE_LICENSE("GPL");
