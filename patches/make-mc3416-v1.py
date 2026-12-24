#!/usr/bin/env python3
"""Build series 08 (mCube MC3416 accelerometer) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces two commits:

  1. dt-bindings: iio: accel: Add mCube MC3230 family
     (moves mc3230/mc3510c out of trivial-devices so boards can describe
     mount-matrix, which the driver already reads; adds mc3416)
  2. iio: accel: mc3230: Add MC3416 support

Hardware facts (read from the part on a Daylight DC-1, 2026-11-12):
  CHIP_ID (0x18) = 0xa0, PRODUCT_CODE (0x3b) = 0x26 (the community port
  used 0x22, which this part does not report), RANGE (0x20) = 0x00 (+-2g),
  samples are 16-bit little-endian at 0x0d/0x0f/0x11 and a resting Z axis
  reads -16644 = -1.016 g at 16384 LSB/g.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
TD = "Documentation/devicetree/bindings/trivial-devices.yaml"
NB = "Documentation/devicetree/bindings/iio/accel/mcube,mc3230.yaml"
DRV = "drivers/iio/accel/mc3230.c"
KC = "drivers/iio/accel/Kconfig"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# ------------------------------------------------------------ 1: binding
edit(TD, """            # mCube 3-axis 8-bit digital accelerometer
          - mcube,mc3230
            # mCube 3-axis 8-bit digital accelerometer
          - mcube,mc3510c
""", "")
open(NB, "w").write("""# SPDX-License-Identifier: (GPL-2.0-only OR BSD-2-Clause)
%YAML 1.2
---
$id: http://devicetree.org/schemas/iio/accel/mcube,mc3230.yaml#
$schema: http://devicetree.org/meta-schemas/core.yaml#

title: mCube MC3230 family 3-axis accelerometers

maintainers:
  - Alex Pawlowski <pawlowski.alx@gmail.com>

description:
  I2C 3-axis accelerometers by mCube. The MC3230 and MC3510C report 8-bit
  samples, the MC3416 16-bit samples.

properties:
  compatible:
    enum:
      - mcube,mc3230
      - mcube,mc3416
      - mcube,mc3510c

  reg:
    maxItems: 1

  interrupts:
    maxItems: 1

  vdd-supply: true

  mount-matrix:
    description: an optional 3x3 mounting rotation matrix.

required:
  - compatible
  - reg

additionalProperties: false

examples:
  - |
    i2c {
        #address-cells = <1>;
        #size-cells = <0>;

        accelerometer@4c {
            compatible = "mcube,mc3416";
            reg = <0x4c>;
            mount-matrix = "0", "-1", "0",
                           "-1", "0", "0",
                           "0", "0", "-1";
        };
    };
""")
commit("dt-bindings: iio: accel: Add mCube MC3230 family",
       "The MC3230 and MC3510C are described as trivial devices, but the driver\n"
       "reads a mount-matrix, which a trivial device cannot carry. Give the\n"
       "family its own binding and add the 16-bit MC3416.")

# ------------------------------------------------------------ 2: driver
edit(DRV, """ * mCube MC3230 3-Axis Accelerometer
 *
 * Copyright (c) 2016 Hans de Goede <hdegoede@redhat.com>
 *
 * IIO driver for mCube MC3230; 7-bit I2C address: 0x4c.
""", """ * mCube MC3230/MC3416 3-Axis Accelerometer
 *
 * Copyright (c) 2016 Hans de Goede <hdegoede@redhat.com>
 *
 * IIO driver for mCube MC3230, MC3416 and MC3510C; 7-bit I2C address: 0x4c.
""")
edit(DRV, """#define MC3230_REG_ZOUT			0x02
""", """#define MC3230_REG_ZOUT			0x02

#define MC3416_REG_XOUT_L		0x0d
#define MC3416_REG_YOUT_L		0x0f
#define MC3416_REG_ZOUT_L		0x11
""")
edit(DRV, """#define MC3230_MODE_OPCON_STANDBY	0x03
""", """#define MC3230_MODE_OPCON_STANDBY	0x03
#define MC3416_MODE_OPCON_STANDBY	0x00

#define MC3416_REG_RANGE		0x20
#define MC3416_RANGE_2G			0x00
""")
edit(DRV, """/*
 * The accelerometer has one measurement range:
 *
 * -1.5g - +1.5g (8-bit, signed)
 *
 */

struct mc3230_chip_info {
	const char *name;
	const u8 chip_id;
	const u8 product_code;
	const int scale;
};

static const struct mc3230_chip_info mc3230_chip_info = {
	.name = "mc3230",
	.chip_id = 0x01,
	.product_code = 0x19,
	/* (1.5 + 1.5) * 9.81 / (2^8 - 1) = 0.115411765 */
	.scale = 115411765,
};

static const struct mc3230_chip_info mc3510c_chip_info = {
	.name = "mc3510c",
	.chip_id = 0x23,
	.product_code = 0x10,
	/* Was obtained empirically */
	.scale = 625000000,
};
""", """/*
 * The MC3230 has one measurement range:
 *
 * -1.5g - +1.5g (8-bit, signed)
 *
 * The MC3416 resets to -2g - +2g with 16-bit signed samples.
 */

struct mc3230_chip_info {
	const char *name;
	const u8 chip_id;
	const u8 product_code;
	const int scale;
	const u8 opcon_standby;
	const u8 range_reg;
	const bool wide_samples;
	const struct iio_chan_spec *channels;
	const unsigned int num_channels;
};
""")
edit(DRV, """static const struct iio_chan_spec mc3230_channels[] = {
	MC3230_CHANNEL(MC3230_REG_XOUT, X),
	MC3230_CHANNEL(MC3230_REG_YOUT, Y),
	MC3230_CHANNEL(MC3230_REG_ZOUT, Z),
};
""", """static const struct iio_chan_spec mc3230_channels[] = {
	MC3230_CHANNEL(MC3230_REG_XOUT, X),
	MC3230_CHANNEL(MC3230_REG_YOUT, Y),
	MC3230_CHANNEL(MC3230_REG_ZOUT, Z),
};

static const struct iio_chan_spec mc3416_channels[] = {
	MC3230_CHANNEL(MC3416_REG_XOUT_L, X),
	MC3230_CHANNEL(MC3416_REG_YOUT_L, Y),
	MC3230_CHANNEL(MC3416_REG_ZOUT_L, Z),
};

static const struct mc3230_chip_info mc3230_chip_info = {
	.name = "mc3230",
	.chip_id = 0x01,
	.product_code = 0x19,
	/* (1.5 + 1.5) * 9.81 / (2^8 - 1) = 0.115411765 */
	.scale = 115411765,
	.opcon_standby = MC3230_MODE_OPCON_STANDBY,
	.channels = mc3230_channels,
	.num_channels = ARRAY_SIZE(mc3230_channels),
};

static const struct mc3230_chip_info mc3416_chip_info = {
	.name = "mc3416",
	.chip_id = 0xa0,
	.product_code = 0x26,
	/* 2 * 2 * 9.80665 / 2^16 = 0.000598550 */
	.scale = 598550,
	.opcon_standby = MC3416_MODE_OPCON_STANDBY,
	.range_reg = MC3416_REG_RANGE,
	.wide_samples = true,
	.channels = mc3416_channels,
	.num_channels = ARRAY_SIZE(mc3416_channels),
};

static const struct mc3230_chip_info mc3510c_chip_info = {
	.name = "mc3510c",
	.chip_id = 0x23,
	.product_code = 0x10,
	/* Was obtained empirically */
	.scale = 625000000,
	.opcon_standby = MC3230_MODE_OPCON_STANDBY,
	.channels = mc3230_channels,
	.num_channels = ARRAY_SIZE(mc3230_channels),
};
""")
edit(DRV, """	case IIO_CHAN_INFO_RAW:
		ret = i2c_smbus_read_byte_data(data->client, chan->address);
""", """	case IIO_CHAN_INFO_RAW:
		if (data->chip_info->wide_samples) {
			ret = i2c_smbus_read_word_data(data->client, chan->address);
			if (ret < 0)
				return ret;
			*val = sign_extend32(ret, 15);
			return IIO_VAL_INT;
		}

		ret = i2c_smbus_read_byte_data(data->client, chan->address);
""")
edit(DRV, """	indio_dev->channels = mc3230_channels;
	indio_dev->num_channels = ARRAY_SIZE(mc3230_channels);
""", """	indio_dev->channels = chip_info->channels;
	indio_dev->num_channels = chip_info->num_channels;
""")
edit(DRV, """	ret = mc3230_set_opcon(data, MC3230_MODE_OPCON_WAKE);
	if (ret < 0)
		return ret;
""", """	/* The scale is for the -2g - +2g range: set it, which needs standby */
	if (chip_info->range_reg) {
		ret = mc3230_set_opcon(data, chip_info->opcon_standby);
		if (ret < 0)
			return ret;

		ret = i2c_smbus_write_byte_data(client, chip_info->range_reg,
						MC3416_RANGE_2G);
		if (ret < 0)
			return ret;
	}

	ret = mc3230_set_opcon(data, MC3230_MODE_OPCON_WAKE);
	if (ret < 0)
		return ret;
""")
edit(DRV, "\t\tmc3230_set_opcon(data, MC3230_MODE_OPCON_STANDBY);\n",
     "\t\tmc3230_set_opcon(data, chip_info->opcon_standby);\n")
edit(DRV, """	iio_device_unregister(indio_dev);

	mc3230_set_opcon(iio_priv(indio_dev), MC3230_MODE_OPCON_STANDBY);
""", """	struct mc3230_data *data = iio_priv(indio_dev);

	iio_device_unregister(indio_dev);

	mc3230_set_opcon(data, data->chip_info->opcon_standby);
""")
edit(DRV, "\treturn mc3230_set_opcon(data, MC3230_MODE_OPCON_STANDBY);\n",
     "\treturn mc3230_set_opcon(data, data->chip_info->opcon_standby);\n")
edit(DRV, """	{ .name = "mc3230", .driver_data = (kernel_ulong_t)&mc3230_chip_info },
""", """	{ .name = "mc3230", .driver_data = (kernel_ulong_t)&mc3230_chip_info },
	{ .name = "mc3416", .driver_data = (kernel_ulong_t)&mc3416_chip_info },
""")
edit(DRV, """	{ .compatible = "mcube,mc3230", &mc3230_chip_info },
""", """	{ .compatible = "mcube,mc3230", &mc3230_chip_info },
	{ .compatible = "mcube,mc3416", &mc3416_chip_info },
""")
edit(DRV, 'MODULE_DESCRIPTION("mCube MC3230 3-Axis Accelerometer driver");',
     'MODULE_DESCRIPTION("mCube MC3230/MC3416 3-Axis Accelerometer driver");')
edit(KC, """	  Say yes here to build support for the mCube MC3230 low-g tri-axial
	  digital accelerometer.
""", """	  Say yes here to build support for the mCube MC3230, MC3416 and
	  MC3510C low-g tri-axial digital accelerometers.
""")
commit("iio: accel: mc3230: Add MC3416 support",
       "The MC3416 is register compatible with the MC3230 for mode control and\n"
       "identification, but reports 16-bit little-endian samples in register\n"
       "pairs starting at 0x0d, has a selectable range (+-2g at reset), and\n"
       "uses 0 rather than 3 for standby. Set the +-2g range at probe, in\n"
       "standby as the chip requires, so that the scale holds whatever an\n"
       "earlier user left in the register.\n\n"
       "The chip and product codes are as read from the part on a Daylight\n"
       "DC-1. At rest the Z axis reads -16644, 1.016 g at the +-2g scale.")
