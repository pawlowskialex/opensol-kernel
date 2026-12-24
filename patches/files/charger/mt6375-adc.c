// SPDX-License-Identifier: GPL-2.0-only
/*
 * MediaTek MT6375 charger ADC
 *
 * One-shot conversions of the charger's input and battery voltages and
 * currents, the system voltage, the die temperature and the thermistor pin.
 */

#include <linux/bitfield.h>
#include <linux/bits.h>
#include <linux/cleanup.h>
#include <linux/delay.h>
#include <linux/iio/iio.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/sysfs.h>

#include <dt-bindings/iio/adc/mediatek,mt6375-adc.h>

#define MT6375_REG_ADC_CFG1	0x1a4
#define MT6375_REG_ADC_CFG3	0x1a6
#define MT6375_REG_ADC_RPT1	0x1aa

#define MT6375_ADC_EN		BIT(7)
#define MT6375_ONESHOT_MASK	GENMASK(7, 4)

#define MT6375_CONV_TIME_US	4400
#define MT6375_POLL_US		1000
#define MT6375_TIMEOUT_US	20000

struct mt6375_adc {
	struct regmap *regmap;
	/* One conversion at a time */
	struct mutex lock;
};

static int mt6375_adc_read_channel(struct mt6375_adc *adc, unsigned int hw,
				   int *val)
{
	unsigned int cfg;
	__be16 raw;
	int ret;

	guard(mutex)(&adc->lock);

	ret = regmap_write(adc->regmap, MT6375_REG_ADC_CFG3,
			   FIELD_PREP(MT6375_ONESHOT_MASK, hw));
	if (ret)
		return ret;

	fsleep(MT6375_CONV_TIME_US);

	/* The one-shot field reads back as zero once the conversion is done */
	ret = regmap_read_poll_timeout(adc->regmap, MT6375_REG_ADC_CFG3, cfg,
				       !(cfg & MT6375_ONESHOT_MASK),
				       MT6375_POLL_US, MT6375_TIMEOUT_US);
	if (ret)
		return ret;

	ret = regmap_raw_read(adc->regmap, MT6375_REG_ADC_RPT1 + (hw - 1) * 2,
			      &raw, sizeof(raw));
	if (ret)
		return ret;

	*val = be16_to_cpu(raw);
	return IIO_VAL_INT;
}

static int mt6375_adc_read_raw(struct iio_dev *indio_dev,
			       const struct iio_chan_spec *chan,
			       int *val, int *val2, long mask)
{
	struct mt6375_adc *adc = iio_priv(indio_dev);

	switch (mask) {
	case IIO_CHAN_INFO_RAW:
		return mt6375_adc_read_channel(adc, chan->address, val);
	case IIO_CHAN_INFO_SCALE:
		switch (chan->channel) {
		case MT6375_ADC_VBUS:
			/* 6.25 mV */
			*val = 25;
			*val2 = 4;
			return IIO_VAL_FRACTIONAL;
		case MT6375_ADC_IBUS:
		case MT6375_ADC_IBAT:
			/* 2.5 mA */
			*val = 5;
			*val2 = 2;
			return IIO_VAL_FRACTIONAL;
		case MT6375_ADC_TEMP_JC:
			/* 1 degree Celsius */
			*val = 1000;
			return IIO_VAL_INT;
		default:
			/* 1.25 mV */
			*val = 5;
			*val2 = 4;
			return IIO_VAL_FRACTIONAL;
		}
	case IIO_CHAN_INFO_OFFSET:
		/* Raw 0 is -56 degrees C, as in MediaTek's driver */
		*val = -56;
		return IIO_VAL_INT;
	default:
		return -EINVAL;
	}
}

static const char * const mt6375_adc_labels[] = {
	[MT6375_ADC_VBUS] = "vbus",
	[MT6375_ADC_VSYS] = "vsys",
	[MT6375_ADC_VBAT] = "vbat",
	[MT6375_ADC_IBUS] = "ibus",
	[MT6375_ADC_IBAT] = "ibat",
	[MT6375_ADC_TEMP_JC] = "temp_jc",
	[MT6375_ADC_TS] = "ts",
	[MT6375_ADC_VREFTS] = "vref_ts",
};

static int mt6375_adc_read_label(struct iio_dev *indio_dev,
				 const struct iio_chan_spec *chan, char *label)
{
	return sysfs_emit(label, "%s\n", mt6375_adc_labels[chan->channel]);
}

static const struct iio_info mt6375_adc_info = {
	.read_raw = mt6375_adc_read_raw,
	.read_label = mt6375_adc_read_label,
};

#define MT6375_ADC_CHAN(_id, _type, _hw, _extra) {			\
	.type = _type,							\
	.channel = MT6375_ADC_##_id,					\
	.address = _hw,							\
	.indexed = 1,							\
	.info_mask_separate = BIT(IIO_CHAN_INFO_RAW) |			\
			      BIT(IIO_CHAN_INFO_SCALE) | (_extra),	\
}

/* The address is the hardware channel */
static const struct iio_chan_spec mt6375_adc_channels[] = {
	MT6375_ADC_CHAN(VBUS, IIO_VOLTAGE, 1, 0),
	MT6375_ADC_CHAN(VSYS, IIO_VOLTAGE, 3, 0),
	MT6375_ADC_CHAN(VBAT, IIO_VOLTAGE, 4, 0),
	MT6375_ADC_CHAN(IBUS, IIO_CURRENT, 5, 0),
	MT6375_ADC_CHAN(IBAT, IIO_CURRENT, 6, 0),
	MT6375_ADC_CHAN(TEMP_JC, IIO_TEMP, 8, BIT(IIO_CHAN_INFO_OFFSET)),
	MT6375_ADC_CHAN(TS, IIO_VOLTAGE, 10, 0),
	MT6375_ADC_CHAN(VREFTS, IIO_VOLTAGE, 9, 0),
};

static void mt6375_adc_disable(void *data)
{
	struct mt6375_adc *adc = data;

	regmap_clear_bits(adc->regmap, MT6375_REG_ADC_CFG1, MT6375_ADC_EN);
}

static int mt6375_adc_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct iio_dev *indio_dev;
	struct mt6375_adc *adc;
	unsigned int cfg;
	int ret;

	indio_dev = devm_iio_device_alloc(dev, sizeof(*adc));
	if (!indio_dev)
		return -ENOMEM;

	adc = iio_priv(indio_dev);

	adc->regmap = dev_get_regmap(dev->parent, NULL);
	if (!adc->regmap)
		return dev_err_probe(dev, -ENODEV, "Failed to get regmap\n");

	ret = devm_mutex_init(dev, &adc->lock);
	if (ret)
		return ret;

	ret = regmap_read(adc->regmap, MT6375_REG_ADC_CFG1, &cfg);
	if (ret)
		return dev_err_probe(dev, ret, "Failed to read the ADC state\n");

	/* Leave the ADC as found: the bootloader may keep it on */
	if (!(cfg & MT6375_ADC_EN)) {
		ret = regmap_set_bits(adc->regmap, MT6375_REG_ADC_CFG1,
				      MT6375_ADC_EN);
		if (ret)
			return dev_err_probe(dev, ret, "Failed to enable the ADC\n");

		ret = devm_add_action_or_reset(dev, mt6375_adc_disable, adc);
		if (ret)
			return ret;
	}

	indio_dev->name = "mt6375-adc";
	indio_dev->info = &mt6375_adc_info;
	indio_dev->modes = INDIO_DIRECT_MODE;
	indio_dev->channels = mt6375_adc_channels;
	indio_dev->num_channels = ARRAY_SIZE(mt6375_adc_channels);

	return devm_iio_device_register(dev, indio_dev);
}

static const struct of_device_id mt6375_adc_of_match[] = {
	{ .compatible = "mediatek,mt6375-adc" },
	{ }
};
MODULE_DEVICE_TABLE(of, mt6375_adc_of_match);

static struct platform_driver mt6375_adc_driver = {
	.driver = {
		.name = "mt6375-adc",
		.of_match_table = mt6375_adc_of_match,
	},
	.probe = mt6375_adc_probe,
};
module_platform_driver(mt6375_adc_driver);

MODULE_DESCRIPTION("MediaTek MT6375 charger ADC driver");
MODULE_LICENSE("GPL");
