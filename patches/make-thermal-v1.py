#!/usr/bin/env python3
"""Build series 10 (MT6789 CPU frequency scaling and LVTS thermal) on v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: cpufreq: mediatek-hw: Add MT6789
  2. cpufreq: mediatek-hw: Add MT6789 support
  3. dt-bindings: thermal: mediatek: lvts: Add MT6789
  4. thermal/drivers/mediatek/lvts: Add MT6789 support
  5. thermal/drivers/mediatek/lvts: Split out the controller programming
  6. thermal/drivers/mediatek/lvts: Reprogram the controllers on resume
  7. thermal/drivers/mediatek/lvts: Wait for each configuration command

The DT side (performance controller, LVTS node, thermal zones) is in
make-dts-m2.py. Facts behind the data, read on the DC-1 (2026-11-13), are in
patches/10-mt6789-thermal/README.md:

- cpufreq-hw: the MCUPM publishes two domains at 0x11bc10 / 0x11bd30 with
  the base layout except the transition latency, which is at +0x114 (+0x110
  reads 0). CPU0-5: 500-2000 MHz in 24 steps, CPU6-7: 725-2200 MHz in 16.
- LVTS: one domain at 0x1100b000, four controllers with 4+4+4+1 sensors.
  The 48-byte calibration block at efuse 0x1a4 holds the golden temperature
  (byte 3), thirteen 16-bit count_r values (bytes 4-29) and one 24-bit
  count_rc per controller (bytes 32-47). EDATA = count_r * count_rc >> 14,
  which is what LK programs give or take its own RC measurement (within
  0.3 % on this unit). The conversion is the MT8195 one (+-250460).
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, trailers=""):
    msg = f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# ------------------------------------------------------------ 1: cpufreq binding
B = "Documentation/devicetree/bindings/cpufreq/cpufreq-mediatek-hw.yaml"
edit(B, """  compatible:
    const: mediatek,cpufreq-hw
""", """  compatible:
    enum:
      - mediatek,cpufreq-hw
      - mediatek,mt6789-cpufreq-hw
""")
commit("dt-bindings: cpufreq: mediatek-hw: Add MT6789",
       "The MT6789 CPUFREQ HW engine has the generic register layout except for\n"
       "the transition latency register, which sits at offset 0x114 instead of\n"
       "0x110. Add a compatible for it.")

# ------------------------------------------------------------ 2: cpufreq driver
D = "drivers/cpufreq/mediatek-cpufreq-hw.c"
edit(D, """static int mtk_cpufreq_hw_mt8196_init(struct mtk_cpufreq_priv *priv)
""", """static const struct mtk_cpufreq_variant cpufreq_mtk_mt6789_variant = {
	.reg_offsets = {
		[REG_FREQ_LUT_TABLE]	= 0x0,
		[REG_FREQ_ENABLE]	= 0x84,
		[REG_FREQ_PERF_STATE]	= 0x88,
		[REG_FREQ_HW_STATE]	= 0x8c,
		[REG_EM_POWER_TBL]	= 0x90,
		[REG_FREQ_LATENCY]	= 0x114,
	},
};

static int mtk_cpufreq_hw_mt8196_init(struct mtk_cpufreq_priv *priv)
""")
edit(D, """	{ .compatible = "mediatek,cpufreq-hw", .data = &cpufreq_mtk_base_variant },
""", """	{ .compatible = "mediatek,cpufreq-hw", .data = &cpufreq_mtk_base_variant },
	{ .compatible = "mediatek,mt6789-cpufreq-hw", .data = &cpufreq_mtk_mt6789_variant },
""")
commit("cpufreq: mediatek-hw: Add MT6789 support",
       "MT6789 uses the generic register layout, except that the transition\n"
       "latency is at offset 0x114 (as on MT8196, but without hybrid DVFS).\n"
       "Offset 0x110 reads as zero there.\n\n"
       "Tested on a Daylight DC-1 (MT8781, an MT6789 variant): both domains\n"
       "probe, CPU0-5 scale over 500-2000 MHz and CPU6-7 over 725-2200 MHz.\n\n"
       "The latency offset was found by the dc-1-pmos community port.",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/commit/ffc87512c0e2c1ba57313ebe30394cd38b44087f\n")

# ------------------------------------------------------------ 3: LVTS binding
# Sensor IDs in controller order (TSn_m = controller n, sensor m); the names
# give the hot spot each one follows under load (README, "Sensor placement").
SENSORS = [
    ("MT6789_TS1_0", "LITTLE_CPU0"), ("MT6789_TS1_1", "LITTLE_CPU1"),
    ("MT6789_TS1_2", "LITTLE_CPU2"), ("MT6789_TS1_3", "LITTLE_CPU3"),
    ("MT6789_TS2_0", "BIG_CPU0"), ("MT6789_TS2_1", "BIG_CPU1"),
    ("MT6789_TS2_2", "BIG_CPU2"), ("MT6789_TS2_3", "BIG_CPU3"),
    ("MT6789_TS3_0", "GPU"), ("MT6789_TS3_1", "SOC1"),
    ("MT6789_TS3_2", "SOC2"), ("MT6789_TS3_3", "SOC3"),
    ("MT6789_TS4_0", "SOC4"),
]
IDS = ["MT6789_" + n for _, n in SENSORS]

H = "include/dt-bindings/thermal/mediatek,lvts-thermal.h"
edit(H, "#define MT7987_CPU\t\t0\n",
     "".join(f"#define {n}\t{i}\n" for i, n in enumerate(IDS)) + "\n#define MT7987_CPU\t\t0\n")
Y = "Documentation/devicetree/bindings/thermal/mediatek,lvts-thermal.yaml"
edit(Y, """    enum:
      - mediatek,mt7987-lvts-ap
""", """    enum:
      - mediatek,mt6789-lvts
      - mediatek,mt7987-lvts-ap
""")
edit(Y, """            enum:
              - mediatek,mt8188-lvts-ap
""", """            enum:
              - mediatek,mt6789-lvts
              - mediatek,mt8188-lvts-ap
""")
commit("dt-bindings: thermal: mediatek: lvts: Add MT6789",
       "MT6789 has a single LVTS domain with 13 sensors on four controllers\n"
       "and one calibration block in the efuse. Add its compatible and the\n"
       "sensor IDs.")

# ------------------------------------------------------------ 4: LVTS driver
L = "drivers/thermal/mediatek/lvts_thermal.c"
edit(L, "#include <linux/thermal.h>\n",
     "#include <linux/thermal.h>\n#include <linux/unaligned.h>\n")
edit(L, """	u8 valid_sensor_mask;
	int offset;
	enum lvts_msr_mode mode;
};
""", """	u8 valid_sensor_mask;
	int offset;
	enum lvts_msr_mode mode;
	/*
	 * Byte offset of the controller's 24-bit RC count in the calibration
	 * stream, for platforms that program EDATA as count_r * count_rc / 2^14.
	 * Zero when EDATA is the fused per-sensor value as is.
	 */
	u8 count_rc_offset;
};
""")
edit(L, """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;
	int i, ret;
	u32 gt;

	/* A zero value for gt means that device has invalid efuse data */
	gt = (((u32 *)efuse_calibration)[0] >> lvts_data->gt_calib_bit_offset) & 0xff;
""", """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;
	u32 gt, count_rc = 0;
	int i, ret;

	/* A zero value for gt means that device has invalid efuse data */
	gt = (((u32 *)efuse_calibration)[0] >> lvts_data->gt_calib_bit_offset) & 0xff;

	if (lvts_ctrl_data->count_rc_offset) {
		if (lvts_ctrl_data->count_rc_offset + 3 > calib_len)
			return -EINVAL;

		count_rc = get_unaligned_le24(efuse_calibration +
					      lvts_ctrl_data->count_rc_offset);
		/* Without the RC count the sensor values are meaningless */
		if (!count_rc)
			gt = 0;
	}
""")
edit(L, """		if (gt) {
			lvts_ctrl->calibration[i] = calib;
""", """		if (count_rc)
			calib = ((u64)calib * count_rc) >> 14;

		if (gt) {
			lvts_ctrl->calibration[i] = calib;
""")
edit(L, "static const u32 mt7987_init_cmds[] = {\n", """/*
 * MT6789 keeps the RC calibration of the sensing devices in manual mode
 * (RG_TSV2F_CTRL_6 = 0) and takes the RC counts from the efuse instead.
 */
static const u32 mt6789_init_cmds[] = {
	0xC1030300, 0xC1030420, 0xC1030500, 0xC10307A6, 0xC1030CFC,
	0xC1030A8C, 0xC103098D, 0xC10308F1, 0xC1030E00, 0xC1030D10,
	0xC10306F8
};

static const u32 mt7987_init_cmds[] = {
""")

ctrl = []
for c in range(4):
    n = 4 if c < 3 else 1
    sens = ",\n".join(
        f"\t\t\t{{ .dt_id = {IDS[c * 4 + k]},\n\t\t\t  .cal_offsets = {{ {4 + 2 * (c * 4 + k)}, {5 + 2 * (c * 4 + k)} }} }}"
        for k in range(n))
    mask = ", ".join("1" if k < n else "0" for k in range(4))
    ctrl.append(f"""\t{{
\t\t.lvts_sensor = {{
{sens}
\t\t}},
\t\tVALID_SENSOR_MAP({mask}),
\t\t.offset = {c * 0x100:#x},
\t\t.mode = LVTS_MSR_FILTERED_MODE,
\t\t.count_rc_offset = {32 + 4 * c},
\t}}""")
edit(L, "static const struct lvts_ctrl_data mt8186_lvts_data_ctrl[] = {\n",
     """/*
 * MT6789 calibration stream (efuse 0x1a4, 48 bytes):
 *
 *   byte 3      : golden temperature
 *   bytes 4-29  : 16-bit little-endian count_r of the 13 sensors, in order
 *   bytes 32-47 : 24-bit count_rc of controllers 0-3 (32-bit slots)
 */
static const struct lvts_ctrl_data mt6789_lvts_data_ctrl[] = {
""" + ",\n".join(ctrl) + "\n};\n\nstatic const struct lvts_ctrl_data mt8186_lvts_data_ctrl[] = {\n")

edit(L, "static const struct lvts_data mt7987_lvts_ap_data = {\n", """static const struct lvts_data mt6789_lvts_data = {
	.lvts_ctrl	= mt6789_lvts_data_ctrl,
	.conn_cmd	= default_conn_cmds,
	.init_cmd	= mt6789_init_cmds,
	.num_lvts_ctrl	= ARRAY_SIZE(mt6789_lvts_data_ctrl),
	.num_conn_cmd	= ARRAY_SIZE(default_conn_cmds),
	.num_init_cmd	= ARRAY_SIZE(mt6789_init_cmds),
	.temp_factor	= LVTS_COEFF_A_MT8195,
	.temp_offset	= LVTS_COEFF_B_MT8195,
	.gt_calib_bit_offset = 24,
	/* typical count_r (35000) * count_rc (2750) >> 14 */
	.def_calibration = 5874,
	.num_cal_offsets = 2,
	.ops = &lvts_platform_ops_mt7988,
};

static const struct lvts_data mt7987_lvts_ap_data = {
""")
edit(L, """	{ .compatible = "mediatek,mt7987-lvts-ap", .data = &mt7987_lvts_ap_data },
""", """	{ .compatible = "mediatek,mt6789-lvts", .data = &mt6789_lvts_data },
	{ .compatible = "mediatek,mt7987-lvts-ap", .data = &mt7987_lvts_ap_data },
""")
commit("thermal/drivers/mediatek/lvts: Add MT6789 support",
       "MT6789 has one LVTS domain: four controllers with 4, 4, 4 and 1\n"
       "sensors. Its calibration block holds a 16-bit count_r per sensor and\n"
       "a 24-bit count_rc per controller, and the EDATA reference value is\n"
       "count_r * count_rc / 2^14 with the RC calibration in manual mode.\n"
       "Add an optional per-controller count_rc offset for that and the\n"
       "MT6789 platform data. The conversion is the MT8195 one.\n\n"
       "Tested on a Daylight DC-1 (MT8781, an MT6789 variant): the computed\n"
       "EDATA values are within 0.3 % of the ones the bootloader programs\n"
       "after measuring the RC counts itself; at idle the 13 sensors read\n"
       "31-34 C (30-33 C on the bootloader-initialised controller) and they\n"
       "follow CPU load per cluster.\n\n"
       "The controller layout, init commands and calibration layout follow\n"
       "the dc-1-pmos community port; every value was re-read on the device.",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/blob/40b46d6fc4e6bfe08dd52b1d7fbe682e41ed9d06/drivers/thermal/mediatek/lvts_thermal.c\n")


# ------------------------------------------------------------ 5: LVTS resume
# The deepest MT6789 suspend level powers the infra domain off; the LVTS
# controllers come back with reset values (2026-11-16, docs/power.md) and
# every zone then reads -ENODATA. Reprogram them on resume.
# 1. lvts_ctrl_start(): split the final sensor-map write into a helper usable on resume
edit(L, '''static int lvts_ctrl_start(struct device *dev, struct lvts_ctrl *lvts_ctrl)
{
	struct lvts_sensor *lvts_sensors = lvts_ctrl->sensors;
	struct thermal_zone_device *tz;
	u32 sensor_map = 0;
	int i;
	/*
	 * Bitmaps to enable each sensor on immediate and filtered modes, as
	 * described in MSRCTL1 and MONCTL0 registers below, respectively.
	 */
	u32 sensor_imm_bitmap[] = { BIT(4), BIT(5), BIT(6), BIT(9) };
	u32 sensor_filt_bitmap[] = { BIT(0), BIT(1), BIT(2), BIT(3) };

	u32 *sensor_bitmap = lvts_ctrl->mode == LVTS_MSR_IMMEDIATE_MODE ?
			     sensor_imm_bitmap : sensor_filt_bitmap;

	lvts_for_each_valid_sensor(i, lvts_ctrl) {
''', '''/*
 * Enable the measurement of every sensor that is associated with a thermal
 * zone.
 */
static void lvts_ctrl_enable_sensors(struct lvts_ctrl *lvts_ctrl)
{
	/*
	 * Bitmaps to enable each sensor on immediate and filtered modes, as
	 * described in MSRCTL1 and MONCTL0 registers below, respectively.
	 */
	static const u32 sensor_imm_bitmap[] = { BIT(4), BIT(5), BIT(6), BIT(9) };
	static const u32 sensor_filt_bitmap[] = { BIT(0), BIT(1), BIT(2), BIT(3) };
	const u32 *sensor_bitmap = lvts_ctrl->mode == LVTS_MSR_IMMEDIATE_MODE ?
				   sensor_imm_bitmap : sensor_filt_bitmap;
	u32 sensor_map = 0;
	int i;

	lvts_for_each_valid_sensor(i, lvts_ctrl)
		if (lvts_ctrl->sensors[i].tz)
			sensor_map |= sensor_bitmap[i];

	/*
	 * The initialization of the thermal zones give us
	 * which sensor point to enable. If any thermal zone
	 * was not described in the device tree, it won't be
	 * enabled here in the sensor map.
	 */
	if (lvts_ctrl->mode == LVTS_MSR_IMMEDIATE_MODE) {
		/*
		 * LVTS_MSRCTL1 : Measurement control
		 *
		 * Bits:
		 *
		 * 9: Ignore MSRCTL0 config and do immediate measurement on sensor3
		 * 6: Ignore MSRCTL0 config and do immediate measurement on sensor2
		 * 5: Ignore MSRCTL0 config and do immediate measurement on sensor1
		 * 4: Ignore MSRCTL0 config and do immediate measurement on sensor0
		 *
		 * That configuration will ignore the filtering and the delays
		 * introduced in MONCTL1 and MONCTL2
		 */
		writel(sensor_map, LVTS_MSRCTL1(lvts_ctrl->base));
	} else {
		/*
		 * Bits:
		 *      9: Single point access flow
		 *    0-3: Enable sensing point 0-3
		 */
		writel(sensor_map | BIT(9), LVTS_MONCTL0(lvts_ctrl->base));
	}
}

static int lvts_ctrl_start(struct device *dev, struct lvts_ctrl *lvts_ctrl)
{
	struct lvts_sensor *lvts_sensors = lvts_ctrl->sensors;
	struct thermal_zone_device *tz;
	int i;

	lvts_for_each_valid_sensor(i, lvts_ctrl) {
''')
edit(L, '''		lvts_sensors[i].tz = tz;

		/*
		 * This sensor was correctly associated with a thermal
		 * zone, let's set the corresponding bit in the sensor
		 * map, so we can enable the temperature monitoring in
		 * the hardware thermal controller.
		 */
		sensor_map |= sensor_bitmap[i];
	}

	/*
	 * The initialization of the thermal zones give us
	 * which sensor point to enable. If any thermal zone
	 * was not described in the device tree, it won't be
	 * enabled here in the sensor map.
	 */
	if (lvts_ctrl->mode == LVTS_MSR_IMMEDIATE_MODE) {
		/*
		 * LVTS_MSRCTL1 : Measurement control
		 *
		 * Bits:
		 *
		 * 9: Ignore MSRCTL0 config and do immediate measurement on sensor3
		 * 6: Ignore MSRCTL0 config and do immediate measurement on sensor2
		 * 5: Ignore MSRCTL0 config and do immediate measurement on sensor1
		 * 4: Ignore MSRCTL0 config and do immediate measurement on sensor0
		 *
		 * That configuration will ignore the filtering and the delays
		 * introduced in MONCTL1 and MONCTL2
		 */
		writel(sensor_map, LVTS_MSRCTL1(lvts_ctrl->base));
	} else {
		/*
		 * Bits:
		 *      9: Single point access flow
		 *    0-3: Enable sensing point 0-3
		 */
		writel(sensor_map | BIT(9), LVTS_MONCTL0(lvts_ctrl->base));
	}

	return 0;
}
''', '''		lvts_sensors[i].tz = tz;
	}

	lvts_ctrl_enable_sensors(lvts_ctrl);

	return 0;
}
''')
# 2. hardware init helper, used at probe and on resume
edit(L, '''static int lvts_domain_init(struct device *dev, struct lvts_domain *lvts_td,
					const struct lvts_data *lvts_data)
{''', '''/*
 * Program a controller from scratch. Its registers don't survive a power
 * down of the domain it sits in, which the SoC may do in system suspend.
 *
 * Initialization steps:
 *
 * - Enable the clock
 * - Connect to the LVTS
 * - Initialize the LVTS
 * - Prepare the calibration data
 * - Select monitored sensors
 * [ Configure sampling ]
 * [ Configure the interrupt ]
 */
static int lvts_ctrl_hw_init(struct device *dev, struct lvts_ctrl *lvts_ctrl)
{
	int ret;

	ret = lvts_ctrl_set_enable(lvts_ctrl, true);
	if (ret) {
		dev_dbg(dev, "Failed to enable LVTS clock");
		return ret;
	}

	ret = lvts_ctrl_connect(dev, lvts_ctrl);
	if (ret) {
		dev_dbg(dev, "Failed to connect to LVTS controller");
		return ret;
	}

	ret = lvts_ctrl_initialize(dev, lvts_ctrl);
	if (ret) {
		dev_dbg(dev, "Failed to initialize controller");
		return ret;
	}

	ret = lvts_ctrl_calibrate(dev, lvts_ctrl);
	if (ret) {
		dev_dbg(dev, "Failed to calibrate controller");
		return ret;
	}

	ret = lvts_ctrl_configure(dev, lvts_ctrl);
	if (ret)
		dev_dbg(dev, "Failed to configure controller");

	return ret;
}

static int lvts_domain_init(struct device *dev, struct lvts_domain *lvts_td,
					const struct lvts_data *lvts_data)
{''')
edit(L, '''		lvts_ctrl = &lvts_td->lvts_ctrl[i];

		/*
		 * Initialization steps:
		 *
		 * - Enable the clock
		 * - Connect to the LVTS
		 * - Initialize the LVTS
		 * - Prepare the calibration data
		 * - Select monitored sensors
		 * [ Configure sampling ]
		 * [ Configure the interrupt ]
		 * - Start measurement
		 */
		ret = lvts_ctrl_set_enable(lvts_ctrl, true);
		if (ret) {
			dev_dbg(dev, "Failed to enable LVTS clock");
			return ret;
		}

		ret = lvts_ctrl_connect(dev, lvts_ctrl);
		if (ret) {
			dev_dbg(dev, "Failed to connect to LVTS controller");
			return ret;
		}

		ret = lvts_ctrl_initialize(dev, lvts_ctrl);
		if (ret) {
			dev_dbg(dev, "Failed to initialize controller");
			return ret;
		}

		ret = lvts_ctrl_calibrate(dev, lvts_ctrl);
		if (ret) {
			dev_dbg(dev, "Failed to calibrate controller");
			return ret;
		}

		ret = lvts_ctrl_configure(dev, lvts_ctrl);
		if (ret) {
			dev_dbg(dev, "Failed to configure controller");
			return ret;
		}
''', '''		lvts_ctrl = &lvts_td->lvts_ctrl[i];

		ret = lvts_ctrl_hw_init(dev, lvts_ctrl);
		if (ret)
			return ret;
''')
commit("thermal/drivers/mediatek/lvts: Split out the controller programming",
       "Move the register programming of a controller out of\n"
       "lvts_domain_init() into lvts_ctrl_hw_init(), and the sensor map write\n"
       "out of lvts_ctrl_start() into lvts_ctrl_enable_sensors(), which builds\n"
       "the map from the sensors that have a thermal zone. The next patch runs\n"
       "both again on resume.\n\n"
       "No functional change.")
# 3. resume: program the controllers again instead of only re-enabling them
edit(L, '''	for (i = 0; i < lvts_td->num_lvts_ctrl; i++) {
		lvts_ctrl_set_enable(&lvts_td->lvts_ctrl[i], true);
		usleep_range(100, 200);
		lvts_ctrl_monitor_enable(dev, &lvts_td->lvts_ctrl[i], true);
	}

	return 0;
}''', '''	for (i = 0; i < lvts_td->num_lvts_ctrl; i++) {
		struct lvts_ctrl *lvts_ctrl = &lvts_td->lvts_ctrl[i];

		ret = lvts_ctrl_hw_init(dev, lvts_ctrl);
		if (ret)
			goto err_disable_clk;

		/*
		 * The thresholds may be gone with the rest of the registers:
		 * make the next lvts_set_trips() write them again.
		 */
		lvts_ctrl->low_thresh = INT_MIN;
		lvts_ctrl->high_thresh = INT_MIN;

		lvts_ctrl_enable_sensors(lvts_ctrl);
		usleep_range(100, 200);
		lvts_ctrl_monitor_enable(dev, lvts_ctrl, true);
	}

	return 0;

err_disable_clk:
	clk_disable_unprepare(lvts_td->clk);
	return ret;
}''')
commit("thermal/drivers/mediatek/lvts: Reprogram the controllers on resume",
       "The LVTS controllers can sit in a power domain that the SoC switches\n"
       "off in system suspend; on MT6789 the deepest suspend-to-idle level\n"
       "powers the infra domain down. The controllers then resume with\n"
       "their reset values: no calibration data, no sensor configuration,\n"
       "measurements stopped. lvts_resume() only re-enables the controller\n"
       "clock and the monitoring, so every thermal zone reads -ENODATA from\n"
       "the first suspend on, and thermal throttling and the critical trip\n"
       "are silently gone.\n\n"
       "Run lvts_ctrl_hw_init() and lvts_ctrl_enable_sensors() again in\n"
       "lvts_resume(), and forget the cached thresholds so that the thermal\n"
       "core's update after resume writes them again (lvts_set_trips() skips\n"
       "the write when they look unchanged, which would leave the threshold\n"
       "interrupts at reset values). Reprogramming a controller that kept its\n"
       "state is harmless: these are the same writes as at probe, without the\n"
       "domain reset.\n\n"
       "Tested on a Daylight DC-1 (MT8781, an MT6789 variant): after each of\n"
       "three suspend cycles at the deepest level all 13 zones read\n"
       "plausible temperatures; without this change they read -ENODATA\n"
       "after the first one.")

# ------------------------------------------------------------ 6: LVTS config writes
edit(L, """static void lvts_write_config(struct lvts_ctrl *lvts_ctrl, const u32 *cmds, int nr_cmds)
{
	int i;

	/*
	 * Configuration register
	 */
	for (i = 0; i < nr_cmds; i++) {
		writel(cmds[i], LVTS_CONFIG(lvts_ctrl->base));
		usleep_range(2, 4);
	}
}
""", """/*
 * LVTS_CONFIG : Configuration register
 *
 * Bits:
 *
 *   24 : Device access: set with a command, cleared by the controller once
 *        the command has gone out to the sensing devices
 */
#define LVTS_CONFIG_ACCESS		BIT(24)
#define LVTS_CONFIG_TIMEOUT_US		200

static int lvts_write_config(struct lvts_ctrl *lvts_ctrl, const u32 *cmds, int nr_cmds)
{
	u32 value;
	int i, ret;

	for (i = 0; i < nr_cmds; i++) {
		writel(cmds[i], LVTS_CONFIG(lvts_ctrl->base));

		/* A command written before the last one went out is lost */
		ret = readl_poll_timeout(LVTS_CONFIG(lvts_ctrl->base), value,
					 !(value & LVTS_CONFIG_ACCESS), 2,
					 LVTS_CONFIG_TIMEOUT_US);
		if (ret)
			return ret;
	}

	return 0;
}
""")
edit(L, """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;
	u32 id;

	lvts_write_config(lvts_ctrl, lvts_data->conn_cmd, lvts_data->num_conn_cmd);
""", """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;
	u32 id;
	int ret;

	ret = lvts_write_config(lvts_ctrl, lvts_data->conn_cmd,
				lvts_data->num_conn_cmd);
	if (ret) {
		dev_err(dev, "Timeout connecting to the sensing devices\\n");
		return ret;
	}
""")
edit(L, """	id = readl(LVTS_ID(lvts_ctrl->base));
	if (!(id & BIT(7)))
		return -EIO;
""", """	id = readl(LVTS_ID(lvts_ctrl->base));
	if (!(id & BIT(7))) {
		dev_err(dev, "No connection to the sensing devices (ID %#x)\\n", id);
		return -EIO;
	}
""")
edit(L, """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;

	lvts_write_config(lvts_ctrl, lvts_data->init_cmd, lvts_data->num_init_cmd);

	return 0;
}
""", """	const struct lvts_data *lvts_data = lvts_ctrl->lvts_data;
	int ret;

	ret = lvts_write_config(lvts_ctrl, lvts_data->init_cmd,
				lvts_data->num_init_cmd);
	if (ret)
		dev_err(dev, "Timeout initializing the sensing devices\\n");

	return ret;
}
""")
commit("thermal/drivers/mediatek/lvts: Wait for each configuration command",
       "A command written to LVTS_CONFIG goes out to the sensing devices over\n"
       "the controller's serial interface; bit 24 stays set until it has gone\n"
       "out. lvts_write_config() writes the next command after a 2-4 us sleep\n"
       "without looking at that bit, so a command can be lost when the\n"
       "previous one is still going out. The connection check then reads an\n"
       "LVTS_ID without the valid bit and the probe fails with -EIO, which\n"
       "leaves the system without thermal zones. On a Daylight DC-1 (MT8781,\n"
       "an MT6789 variant) this happened on 2 of about 60 boots, while 200\n"
       "unbind/bind cycles on a running system never failed.\n\n"
       "Poll the bit after each command, for up to 200 us, as MediaTek's\n"
       "downstream driver does, and report a timeout or a missing connection.",
       trailers="Fixes: f5f633b18234 (\"thermal/drivers/mediatek: Add the Low Voltage Thermal Sensor driver\")\n"
                "Cc: stable@vger.kernel.org\n")
