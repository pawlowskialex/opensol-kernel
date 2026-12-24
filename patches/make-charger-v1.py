#!/usr/bin/env python3
"""Build series 15 (MediaTek MT6375 sub-PMIC charger) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: mfd: Add MediaTek MT6375
  2. mfd: mt6370: Take the chip specifics from match data
  3. mfd: mt6370: Add MediaTek MT6375 support
  4. iio: adc: Add MediaTek MT6375 charger ADC
  5. power: supply: core: Add power_supply_for_each_supplicant()
  6. power: supply: Add MediaTek MT6375 charger
  7. regulator: Add MediaTek MT6375 USB OTG boost regulator
  8. usb: typec: tcpci: Program the alert mask in tcpci_init()
  9. usb: typec: tcpm: Add MediaTek MT6375 TCPC driver
 10. power: supply: bq27xxx: Don't report full while unsupplied
 11. i2c: mt65xx: Only take the bus supply from the controller's node
 12. dt-bindings: power: supply: richtek,rt9471: Add secondary-charger mode
 13. power: supply: rt9471: Support use as a secondary charger
 14. power: supply: mt6375: Stop charging outside the battery's temperature range
 15. dt-bindings: power: supply: mediatek,mt6375-charger: Add a parallel charger
 16. power: supply: mt6375: Charge in parallel with a secondary charger
 17. MAINTAINERS: Add an entry for the MediaTek MT6375 drivers

Written from the register map of MediaTek's GPL vendor driver (5.15
kernel_device_modules, Richtek) and modelled on the in-tree MT6370 drivers;
see docs/power.md "Series 15". The charger takes its charge limits from the
monitored battery and its input limits from the Type-C/PD contract (the
TCPC's TCPM power supply), falling back to the BC1.2 port type.
"""
import shutil
import subprocess
import sys

sys.path.insert(0, "/opensol/patches")
from maintainers import add_entry  # noqa: E402

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "/opensol/patches/files/charger/"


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


shutil.copy(F + "mediatek,mt6375.yaml", "Documentation/devicetree/bindings/mfd/")
shutil.copy(F + "mediatek,mt6375-charger.yaml", "Documentation/devicetree/bindings/power/supply/")
shutil.copy(F + "mediatek,mt6375-tcpc.yaml", "Documentation/devicetree/bindings/usb/")
shutil.copy(F + "mediatek,mt6375-adc.h", "include/dt-bindings/iio/adc/")
commit("dt-bindings: mfd: Add MediaTek MT6375",
       "The MT6375 is a sub-PMIC with a switching battery charger, a USB OTG\n"
       "boost, a USB Type-C/PD port controller and an ADC, reached over I2C and\n"
       "sharing one interrupt line. Describe the device, its ADC, its charger,\n"
       "its OTG boost regulator and its port controller.\n\n"
       "The chip also has a fuel gauge. It is not described: the vendor device\n"
       "tree of the Daylight DC-1 has no node for it either, and the board uses\n"
       "the battery pack's own gauge.")

run("git", "apply", F + "mt6370-chip-data.patch")
commit("mfd: mt6370: Take the chip specifics from match data",
       "The MediaTek MT6375 has the register layout of the MT6370: register\n"
       "banks behind separate I2C addresses, the bank in the upper byte of the\n"
       "regmap address, the device information at 0x100 and sixteen interrupt\n"
       "status and mask registers. It differs in the number and addresses of\n"
       "its banks, its interrupt registers, its vendor ID and its functions.\n\n"
       "Move what differs into match data: the regmap and interrupt chip\n"
       "configurations, the I2C address of each bank, the accepted vendor IDs\n"
       "and the cells, with the backlight cell, which depends on the vendor ID\n"
       "within the MT6370 family, behind a flag.\n\n"
       "No functional change.")

run("git", "apply", F + "mt6370-mt6375.patch")
edit("drivers/mfd/Kconfig", """config MFD_MT6370
	tristate "MediaTek MT6370 SubPMIC"
""", """config MFD_MT6370
	tristate "MediaTek MT6370 and MT6375 SubPMIC"
""")
edit("drivers/mfd/Kconfig", """	  controller complies with the latest USB Type-C and PD standards.

	  This driver can also be built as a module. If so, the module
	  will be called "mt6370".
""", """	  controller complies with the latest USB Type-C and PD standards.

	  It also supports the MediaTek MT6375 SubPMIC: a single cell battery
	  charger with BC1.2 detection and a USB OTG boost, an ADC, and a USB
	  Type-C & PD port controller.

	  This driver can also be built as a module. If so, the module
	  will be called "mt6370".
""")
commit("mfd: mt6370: Add MediaTek MT6375 support",
       "The MediaTek MT6375 is a sub-PMIC with a switching battery charger, a\n"
       "USB OTG boost, a USB Type-C/PD port controller, an ADC and a fuel\n"
       "gauge. It answers on five I2C addresses, one per register bank, its\n"
       "interrupt status and mask registers start at 0x1D0 and 0x1F0, and its\n"
       "interrupt status is cleared by writing ones.\n\n"
       "Add it as a variant of the MT6370, with the ADC, the charger, the OTG\n"
       "boost regulator and the Type-C port controller as cells. The fuel\n"
       "gauge is not supported.")

shutil.copy(F + "mt6375-adc.c", "drivers/iio/adc/")
edit("drivers/iio/adc/Kconfig", "config MEDIATEK_MT6577_AUXADC\n", """config MEDIATEK_MT6375_ADC
	tristate "MediaTek MT6375 charger ADC"
	depends on MFD_MT6370
	help
	  Say Y here to enable the ADC of the MediaTek MT6375 charger: input and
	  battery voltages and currents, system voltage, die temperature and
	  the thermistor pin.

	  This driver can also be built as a module. If so, the module will be
	  called "mt6375-adc".

config MEDIATEK_MT6577_AUXADC
""")
edit("drivers/iio/adc/Makefile", "obj-$(CONFIG_MEDIATEK_MT6370_ADC) += mt6370-adc.o\n",
     "obj-$(CONFIG_MEDIATEK_MT6370_ADC) += mt6370-adc.o\nobj-$(CONFIG_MEDIATEK_MT6375_ADC) += mt6375-adc.o\n")
commit("iio: adc: Add MediaTek MT6375 charger ADC",
       "The MT6375 charger has an ADC for its input and battery voltages and\n"
       "currents, the system voltage, the die temperature and the thermistor\n"
       "pin. Add a driver for its one-shot conversions.")

PSC = "drivers/power/supply/power_supply_core.c"
edit(PSC, """EXPORT_SYMBOL_GPL(power_supply_get_property_from_supplier);
""", """EXPORT_SYMBOL_GPL(power_supply_get_property_from_supplier);

struct psy_for_each_supplicant_data {
	struct power_supply *psy;
	int (*fn)(struct power_supply *psy, void *data);
	void *data;
};

static int __power_supply_supplicant_cb(struct power_supply *epsy, void *_data)
{
	struct psy_for_each_supplicant_data *data = _data;

	if (!__power_supply_is_supplied_by(data->psy, epsy))
		return 0;

	return data->fn(epsy, data->data);
}

/**
 * power_supply_for_each_supplicant() - Iterate over the supplies @psy supplies
 * @psy: The supplier, e.g. a charger
 * @data: Passed to @fn
 * @fn: Called for each power supply that @psy supplies, as listed in its
 *	supplied_to or the supply's supplied_from; a non-zero return value
 *	stops the iteration
 *
 * This lets a charger find the battery it charges, for example to read its
 * temperature.
 *
 * Return: 0, or the non-zero value @fn returned.
 */
int power_supply_for_each_supplicant(struct power_supply *psy, void *data,
				     int (*fn)(struct power_supply *psy, void *data))
{
	struct psy_for_each_supplicant_data cb_data = {
		.psy = psy,
		.fn = fn,
		.data = data,
	};

	return power_supply_for_each_psy(&cb_data, __power_supply_supplicant_cb);
}
EXPORT_SYMBOL_GPL(power_supply_for_each_supplicant);
""")
edit("include/linux/power_supply.h", """int power_supply_get_property_from_supplier(struct power_supply *psy,
					    enum power_supply_property psp,
					    union power_supply_propval *val);
""", """int power_supply_get_property_from_supplier(struct power_supply *psy,
					    enum power_supply_property psp,
					    union power_supply_propval *val);
int power_supply_for_each_supplicant(struct power_supply *psy, void *data,
				     int (*fn)(struct power_supply *psy, void *data));
""")
commit("power: supply: core: Add power_supply_for_each_supplicant()",
       "A charger may need properties of the battery it charges, such as its\n"
       "temperature when the charger has no thermistor input of its own. The\n"
       "core knows which supplies a power supply supplies, whether they are\n"
       "linked through supplied_to or supplied_from (power-supplies in the\n"
       "device tree), but drivers can only walk all power supplies and compare\n"
       "the names in supplied_from themselves.\n\n"
       "Add an iterator over the power supplies that a power supply supplies.\n"
       "The caller picks the one it needs, e.g. the battery among the supplies\n"
       "of a charger that also feeds a secondary charger.")

shutil.copy(F + "mt6375-charger.c", "drivers/power/supply/")
edit("drivers/power/supply/Kconfig", "config CHARGER_QCOM_SMBB\n", """config CHARGER_MT6375
	tristate "MediaTek MT6375 charger"
	depends on MFD_MT6370
	select LINEAR_RANGES
	help
	  Say Y here to enable the switching battery charger of the MediaTek
	  MT6375 sub-PMIC.

	  This driver can also be built as a module. If so, the module will be
	  called "mt6375-charger".

config CHARGER_QCOM_SMBB
""")
edit("drivers/power/supply/Makefile", "obj-$(CONFIG_CHARGER_MT6370)\t+= mt6370-charger.o\n",
     "obj-$(CONFIG_CHARGER_MT6370)\t+= mt6370-charger.o\nobj-$(CONFIG_CHARGER_MT6375)\t+= mt6375-charger.o\n")
commit("power: supply: Add MediaTek MT6375 charger",
       "Add a driver for the switching battery charger of the MediaTek MT6375.\n\n"
       "The charge current and voltage come from the monitored battery. The\n"
       "input current follows the supplying USB Type-C/PD power supply when\n"
       "it reports a current, and the BC1.2 port type otherwise; the input\n"
       "voltage regulation is kept 800 mV below the negotiated voltage.\n"
       "BC1.2 detection runs once for each attachment; D+/D- are released\n"
       "again unless the port is a dedicated charger.\n\n"
       "Userspace can restrict these limits further: the charge current and\n"
       "voltage within the battery's, the input current and voltage within the\n"
       "present source's; a new source sets the input limits again. The\n"
       "charger's health reports a VBUS over-voltage or an expired safety\n"
       "timer until the input power is good again.\n\n"
       "The charger's safety timer keeps running after the end of charge while\n"
       "the source stays attached (on the Daylight DC-1 it expired 10 hours\n"
       "after the attachment, with the battery full for more than 7 of them).\n"
       "When it expires after the end of charge, re-arm it, so that a later\n"
       "recharge is not blocked; a charge that did not finish in time stays\n"
       "stopped.")

shutil.copy(F + "mt6375-otg-regulator.c", "drivers/regulator/")
edit("drivers/regulator/Kconfig", "config REGULATOR_MT6380\n", """config REGULATOR_MT6375_OTG
	tristate "MediaTek MT6375 USB OTG boost regulator"
	depends on MFD_MT6370
	help
	  Say Y here to enable the regulator that supplies VBUS from the
	  MediaTek MT6375 charger's converter running as a boost (USB OTG).

	  This driver can also be built as a module. If so, the module will be
	  called "mt6375-otg-regulator".

config REGULATOR_MT6380
""")
edit("drivers/regulator/Makefile", "obj-$(CONFIG_REGULATOR_MT6370) += mt6370-regulator.o\n",
     "obj-$(CONFIG_REGULATOR_MT6370) += mt6370-regulator.o\nobj-$(CONFIG_REGULATOR_MT6375_OTG) += mt6375-otg-regulator.o\n")
commit("regulator: Add MediaTek MT6375 USB OTG boost regulator",
       "The MT6375 charger's converter can run as a boost to supply VBUS for\n"
       "USB OTG. Add a regulator driver for it. Switching between buck and\n"
       "boost changes four tuning fields, two of them only writable with the\n"
       "test-mode pass code set; the values are those of MediaTek's driver.\n\n"
       "The regulator is a cell of the MT6375 MFD without a compatible of its\n"
       "own; it finds its node, usb-otg-vbus-regulator, by name, as the\n"
       "MT6370's regulators do. It is not part of the charger device: the\n"
       "Type-C port controller's connector takes its VBUS supply from it, and\n"
       "the charger takes its input limits from the port controller's power\n"
       "supply, so inside the charger the two would wait for each other.")

edit("drivers/usb/typec/tcpm/tcpci.c", """	tcpci->alert_mask = reg;

	return 0;
}
""", """	tcpci->alert_mask = reg;

	/*
	 * Only the alerts handled here may drive the alert line: the reset
	 * value of the mask lets every alert assert it, including those that
	 * tcpci_irq() can't clear, such as a fault.
	 */
	return tcpci_write16(tcpci, TCPC_ALERT_MASK, reg);
}
""")
commit("usb: typec: tcpci: Program the alert mask in tcpci_init()",
       "tcpci_init() computes the alerts that tcpci_irq() handles, but only\n"
       "keeps them in tcpci->alert_mask. The TCPC's ALERT_MASK register keeps\n"
       "its reset value, which unmasks every alert, unless the glue driver\n"
       "writes it: the generic tcpci driver does so at probe and resume,\n"
       "rt1711h at probe with its own mask, the other glue drivers not at all.\n\n"
       "An alert that tcpci_irq() doesn't handle then asserts the alert line\n"
       "and keeps it asserted. A fault, for example, is only cleared through\n"
       "FAULT_STATUS, which tcpci_irq() doesn't touch. On a level-triggered\n"
       "interrupt, tcpci_irq() then returns IRQ_NONE over and over; the\n"
       "MediaTek MT6375, which forwards only rising edges of the alert line to\n"
       "its interrupt controller, sees no further alert at all and the port\n"
       "stalls. A TCPC that has reset itself (tcpm_tcpc_reset()) also comes\n"
       "back with the reset value, under the generic driver as well.\n\n"
       "Write the mask at the end of tcpci_init(), after the vendor init, so\n"
       "that it holds after every initialisation. tcpci_init() runs from\n"
       "tcpm_register_port(), before the glue drivers request their interrupt;\n"
       "an alert raised in between keeps the line asserted until the handler\n"
       "is installed. Drivers that write their own mask after registering the\n"
       "port (tcpci, rt1711h) end up as before, except after a TCPC reset;\n"
       "tcpci_maxim's vendor init fails on purpose to keep the core out of its\n"
       "registers and is not affected; mt6360, which clears the mask in its\n"
       "vendor init, now runs with the alerts tcpci_irq() handles unmasked.\n"
       "Tested on the MT6375 only.")

shutil.copy(F + "tcpci_mt6375.c", "drivers/usb/typec/tcpm/")
edit("drivers/usb/typec/tcpm/Kconfig", "config TYPEC_TCPCI_MAXIM\n", """config TYPEC_TCPCI_MT6375
	tristate "MediaTek MT6375 Type-C driver"
	depends on MFD_MT6370
	help
	  Say Y here to enable the USB Type-C/PD port controller of the
	  MediaTek MT6375 sub-PMIC. It works with the Type-C Port Controller
	  Manager.

	  This driver can also be built as a module. The module will be
	  called "tcpci_mt6375".

config TYPEC_TCPCI_MAXIM
""")
edit("drivers/usb/typec/tcpm/Makefile", "obj-$(CONFIG_TYPEC_TCPCI_MT6370)\t+= tcpci_mt6370.o\n",
     "obj-$(CONFIG_TYPEC_TCPCI_MT6370)\t+= tcpci_mt6370.o\nobj-$(CONFIG_TYPEC_TCPCI_MT6375)\t+= tcpci_mt6375.o\n")
commit("usb: typec: tcpm: Add MediaTek MT6375 TCPC driver",
       "The MT6375 sub-PMIC has a TCPCI-compliant USB Type-C/PD port\n"
       "controller. Its registers are a bank of the sub-PMIC's regmap and its\n"
       "alert is one of the sub-PMIC's interrupts. Add the glue driver with\n"
       "the chip's PHY and CC filter settings; as a power source it switches\n"
       "the connector's VBUS supply.\n\n"
       "The sub-PMIC forwards only rising edges of the alert line, so the line\n"
       "must be idle again after every interrupt. The TCPCI core masks the\n"
       "alerts it doesn't handle and tcpci_irq() only returns once none of the\n"
       "others is pending; the glue clears the fault that the reset in its\n"
       "init sequence raises.\n\n"
       "The MT6370's glue driver is not extended instead: the two share only\n"
       "the probe code that every TCPCI glue driver has. The vendor registers\n"
       "have moved (software reset, auto-idle), the init sequences differ, the\n"
       "MT6375 has a product ID to check, and its VBUS supply is the\n"
       "connector's.")

B = "drivers/power/supply/bq27xxx_battery.c"
edit(B, """	if (val_status) {
		if (bq27xxx_battery_is_full(di, flags))
			val_status->intval = POWER_SUPPLY_STATUS_FULL;
		else if (curr > 0)""", """	if (val_status) {
		bool full = bq27xxx_battery_is_full(di, flags);

		/*
		 * The gauge keeps reporting a full charge until the charge has
		 * dropped below a threshold. Without a supply, the battery is
		 * discharging all the same.
		 */
		if (full && di->bat && power_supply_am_i_supplied(di->bat) == 0)
			full = false;

		if (full)
			val_status->intval = POWER_SUPPLY_STATUS_FULL;
		else if (curr > 0)""")
commit("power: supply: bq27xxx: Don't report full while unsupplied",
       "The gauges keep their full-charge flag set until the charge has\n"
       "dropped below a clear threshold, which depends on the gauge and its\n"
       "configuration (an FC clear percentage or voltage in data flash, for\n"
       "example). Until then the battery is reported as full even when nothing\n"
       "supplies the system and the battery is discharging, so userspace\n"
       "believes it is on external power.\n\n"
       "When the battery has suppliers and none of them is online, ignore the\n"
       "flag and report the status from the current. Batteries without\n"
       "described suppliers are not affected.")

edit("drivers/i2c/busses/i2c-mt65xx.c", """	i2c->adap.bus_regulator = devm_regulator_get_optional(&pdev->dev, "vbus");
	if (IS_ERR(i2c->adap.bus_regulator)) {
		if (PTR_ERR(i2c->adap.bus_regulator) == -ENODEV)
			i2c->adap.bus_regulator = NULL;
		else
			return PTR_ERR(i2c->adap.bus_regulator);
	}""", """	/*
	 * Without a supply property of its own, the regulator core would take
	 * the first "vbus-supply" of any device on the bus, such as a USB-C
	 * connector's.
	 */
	if (of_property_present(pdev->dev.of_node, "vbus-supply")) {
		i2c->adap.bus_regulator = devm_regulator_get(&pdev->dev, "vbus");
		if (IS_ERR(i2c->adap.bus_regulator))
			return PTR_ERR(i2c->adap.bus_regulator);
	}""")
commit("i2c: mt65xx: Only take the bus supply from the controller's node",
       "The optional bus supply is looked up as \"vbus\". When the controller's\n"
       "node has no vbus-supply, the regulator core searches its child nodes\n"
       "and returns the first vbus-supply it finds, for example that of a USB-C\n"
       "connector of a port controller on the bus. When that supply is provided\n"
       "by a device on the same bus, the controller waits for it forever.\n\n"
       "Only get the bus supply when the controller's own node describes one.")

# ------------------------------------------------------------ 12-13: RT9471 as a secondary charger
RB = "Documentation/devicetree/bindings/power/supply/richtek,rt9471.yaml"
RD = "drivers/power/supply/rt9471.c"
edit(RB, """  charge-enable-gpios:
    description: GPIO used to turn on and off charging.
    maxItems: 1
""", """  charge-enable-gpios:
    description: GPIO used to turn on and off charging.
    maxItems: 1

  richtek,secondary-charger:
    type: boolean
    description:
      The charger is wired in parallel with a primary charger, which enables
      it when needed and does the USB port detection (BC1.2). Charging must
      then be held off by the charge enable pin, as the chip enables its
      input again when VBUS appears.
""")
edit(RB, """additionalProperties: false
""", """dependencies:
  richtek,secondary-charger: [ charge-enable-gpios ]

additionalProperties: false
""")
commit("dt-bindings: power: supply: richtek,rt9471: Add secondary-charger mode",
       "The RT9471 can charge in parallel with a primary charger, which decides\n"
       "when the second one helps. Add a property for that wiring. Such a\n"
       "charger has to be held off by its charge enable pin, as the chip\n"
       "enables its input again when VBUS appears, so the property needs\n"
       "charge-enable-gpios.")
edit(RD, """	enum power_supply_usb_type psy_usb_type;
	int psy_usb_curr;
};
""", """	enum power_supply_usb_type psy_usb_type;
	int psy_usb_curr;
	struct gpio_desc *ce_gpio;
	bool secondary;
};
""")
edit(RD, """	/* Default pull charge enable gpio to make 'CHG_EN' by SW control only */
	ce_gpio = devm_gpiod_get_optional(dev, "charge-enable", GPIOD_OUT_HIGH);
	if (IS_ERR(ce_gpio))
		return dev_err_probe(dev, PTR_ERR(ce_gpio),
				     "Failed to config charge enable gpio\\n");
""", """	chip->secondary = device_property_read_bool(dev, "richtek,secondary-charger");

	/*
	 * Default pull charge enable gpio to make 'CHG_EN' by SW control only.
	 * A secondary charger keeps it off until the primary enables charging.
	 */
	ce_gpio = devm_gpiod_get_optional(dev, "charge-enable",
					  chip->secondary ? GPIOD_OUT_LOW :
							    GPIOD_OUT_HIGH);
	if (IS_ERR(ce_gpio))
		return dev_err_probe(dev, PTR_ERR(ce_gpio),
				     "Failed to config charge enable gpio\\n");
	chip->ce_gpio = ce_gpio;

	if (chip->secondary) {
		/* Not charging on its own once nothing controls it any more */
		ret = devm_add_action_or_reset(dev, rt9471_charge_pin_off, chip);
		if (ret)
			return ret;
	}
""")
edit(RD, """	ret = regmap_register_patch(regmap, rt9471_init_regs,
				    ARRAY_SIZE(rt9471_init_regs));
	if (ret)
		return dev_err_probe(dev, ret, "Failed to init registers\\n");
""", """	ret = regmap_register_patch(regmap, rt9471_init_regs,
				    ARRAY_SIZE(rt9471_init_regs));
	if (ret)
		return dev_err_probe(dev, ret, "Failed to init registers\\n");

	if (chip->secondary) {
		/* Input and charging stay off until the primary enables them */
		ret = regmap_field_write(chip->rm_fields[F_CHG_EN], 0);
		if (!ret)
			ret = regmap_field_write(chip->rm_fields[F_HZ], 1);
		if (ret)
			return dev_err_probe(dev, ret, "Failed to disable charging\\n");
	}
""")
edit(RD, """	ret = rt9471_register_interrupts(chip);
	if (ret)
		return ret;

	/* After IRQs are all initialized, enable port detection by default */
	return regmap_field_write(chip->rm_fields[F_BC12_EN], 1);
}
""", """	ret = rt9471_register_interrupts(chip);
	if (ret)
		return ret;

	/* The primary charger of a secondary one does the port detection */
	if (chip->secondary)
		return 0;

	/* After IRQs are all initialized, enable port detection by default */
	return regmap_field_write(chip->rm_fields[F_BC12_EN], 1);
}
""")
edit(RD, """	struct rt9471_chip *chip = i2c_get_clientdata(i2c);

	/*
	 * There's no external reset pin. Do register reset to guarantee charger
	 * function is normal after shutdown
	 */
	regmap_field_write(chip->rm_fields[F_REG_RST], 1);
}
""", """	struct rt9471_chip *chip = i2c_get_clientdata(i2c);

	/* With its reset defaults, a secondary charger would charge on its own */
	if (chip->secondary)
		gpiod_set_value_cansleep(chip->ce_gpio, 0);

	/*
	 * There's no external reset pin. Do register reset to guarantee charger
	 * function is normal after shutdown
	 */
	regmap_field_write(chip->rm_fields[F_REG_RST], 1);
}
""")
edit(RD, """static int rt9471_charger_set_property(struct power_supply *psy,
""", """static void rt9471_charge_pin_off(void *data)
{
	struct rt9471_chip *chip = data;

	gpiod_set_value_cansleep(chip->ce_gpio, 0);
}

/*
 * A secondary charger's charge enable pin is on only while charging is
 * enabled, so that the charger cannot charge on its own whatever its
 * registers hold.
 */
static int rt9471_set_charge_enable(struct rt9471_chip *chip, bool en)
{
	int ret;

	if (chip->secondary && !en)
		gpiod_set_value_cansleep(chip->ce_gpio, 0);

	ret = regmap_field_write(chip->rm_fields[F_CHG_EN], en);
	if (ret)
		return ret;

	if (chip->secondary && en)
		gpiod_set_value_cansleep(chip->ce_gpio, 1);

	return 0;
}

static int rt9471_charger_set_property(struct power_supply *psy,
""")
edit(RD, """	case POWER_SUPPLY_PROP_STATUS:
		return regmap_field_write(chip->rm_fields[F_CHG_EN],
					  !!val->intval);
""", """	case POWER_SUPPLY_PROP_STATUS:
		return rt9471_set_charge_enable(chip, !!val->intval);
""")
commit("power: supply: rt9471: Support use as a secondary charger",
       "The RT9471 can charge in parallel with a primary charger, which then\n"
       "decides when the second one helps. On such a board, the RT9471 must not\n"
       "start charging on its own: after the register reset at probe, its input\n"
       "and charging are enabled with the reset defaults, and it starts USB port\n"
       "detection, which the primary charger does as well.\n\n"
       "Add a richtek,secondary-charger property. With it, turn input and\n"
       "charging off (the primary enables them through the ONLINE and STATUS\n"
       "properties), leave BC1.2 detection off, and keep the charge enable pin\n"
       "off until the primary enables charging: the pin then follows the charge\n"
       "enable bit, as the vendor firmware drives it. The register bits alone\n"
       "do not keep the charger off reliably: on the Daylight DC-1 the HZ bit\n"
       "was found cleared again after it had been set at probe. Turn the pin\n"
       "off at shutdown, before the register reset, and when the driver goes\n"
       "away.")

# ------------------------------------------------------------ 14: battery temperature
run("git", "apply", F + "mt6375-temp.patch")
commit("power: supply: mt6375: Stop charging outside the battery's temperature range",
       "On boards where the battery's thermistor is not wired to the MT6375's\n"
       "TS pin, the charger does not see the battery temperature; the fuel\n"
       "gauge does. When the monitored battery describes an operating\n"
       "temperature range, check the temperature of the battery this charger\n"
       "supplies (power_supply_for_each_supplicant()) when a source is attached\n"
       "and every 30 seconds while it stays attached. Outside the range, clear\n"
       "the charge enable bit and report the charger's health as cold or hot;\n"
       "enable charging again once the temperature is 3 degrees C inside the\n"
       "range.\n\n"
       "Without a temperature reading (e.g. a gauge that is not bound) the\n"
       "charger keeps its present state, so that a missing gauge cannot keep\n"
       "the battery from charging at all. The check does not run while the\n"
       "system sleeps. When the driver goes away, charging is enabled again\n"
       "(the MT6375 keeps the bit across a warm reboot) unless it was stopped\n"
       "for the temperature.")

# ------------------------------------------------------------ 15-16: parallel charging
CB = "Documentation/devicetree/bindings/power/supply/mediatek,mt6375-charger.yaml"
edit(CB, """  monitored-battery: true
""", """  monitored-battery: true

  mediatek,parallel-charger:
    $ref: /schemas/types.yaml#/definitions/phandle
    description:
      A secondary charger that charges the battery in parallel, fed from
      behind the MT6375's input current sense, so that the MT6375's input
      current limit covers both. The MT6375 enables it on a strong power
      source and gives it half of the battery's charge current.
""")
commit("dt-bindings: power: supply: mediatek,mt6375-charger: Add a parallel charger",
       "Boards may pair the MT6375 charger with a second charger that charges\n"
       "the battery in parallel on strong sources, to split the heat. Add a\n"
       "property to reference it.")

run("git", "apply", F + "mt6375-parallel.patch")
commit("power: supply: mt6375: Charge in parallel with a secondary charger",
       "With a secondary charger next to it, the MT6375 charges at half the\n"
       "battery's maximum current and enables the secondary for the other half\n"
       "while a USB PD source of at least 9 V and 18 W is attached, the battery\n"
       "charges at full current (fast charge) and its temperature is inside\n"
       "the battery's alert range (alert-celsius; 15 to 45 degrees C if it has\n"
       "none). Outside the alert range the battery should charge at a reduced\n"
       "current, which the secondary would double.\n\n"
       "The secondary is fed from behind the MT6375's input current sense\n"
       "(measured on the Daylight DC-1: with the MT6375's input limit at half of\n"
       "the source's, both chargers together stayed at that limit), so the\n"
       "MT6375 keeps the source's input limit, which covers both, and the\n"
       "secondary is limited to half of it. The secondary's input voltage\n"
       "regulation is 100 mV above the MT6375's, so it backs off first, and its\n"
       "charge voltage 50 mV below, leaving the constant-voltage phase and the\n"
       "end of the charge to the MT6375. Once the battery current tapers below\n"
       "900 mA, the secondary stays off until the source changes.\n\n"
       "Where the numbers come from: MediaTek's dual-charger settings for the\n"
       "DC-1 split the charge 2 A + 2 A under a 3.2 A input limit, as here, and\n"
       "give the 100 mV (slave_mivr_diff) and a taper of 450 mA\n"
       "(dual_polling_ieoc); the battery current compared here is that of both\n"
       "chargers, hence 900 mA. At 5 V, the 17 W that both chargers put into\n"
       "a 4.2 V battery would need more than the 3 A of a Type-C source, hence\n"
       "9 V; the DC-1 drew 19.9 W from the source at 4 A into the battery,\n"
       "hence 18 W. The 50 mV margin, the 3 minutes before the taper counts\n"
       "and the 15 to 45 degrees C fallback are this driver's choices.\n\n"
       "The battery's temperature and current come from the battery this\n"
       "charger supplies (power_supply_for_each_supplicant()). The secondary\n"
       "is driven through the properties its driver already offers: STATUS\n"
       "for its charge enable and ONLINE for its input (Hi-Z), as bq25890\n"
       "switches its secondary charger's input through ONLINE. CHARGE_BEHAVIOUR\n"
       "is not used: it is the user interface for inhibiting the charge from\n"
       "an attached source, rt9471 doesn't implement it, it would be a second\n"
       "control for the bit that STATUS switches, and it doesn't cover the\n"
       "input. The secondary is turned off through both; until both have\n"
       "worked it counts as on and is tried again. It is also turned off when\n"
       "the driver goes away.\n\n"
       "The secondary is looked up when it would be enabled, not at probe: until\n"
       "its driver is bound (or after it went away), the MT6375 charges alone at\n"
       "its half of the current, rather than not being bound at all.")

# ------------------------------------------------------------ MAINTAINERS
add_entry("MEDIATEK MT6375 SUB-PMIC DRIVERS", [
    "M:\tAlex Pawlowski <pawlowski.alx@gmail.com>",
    "L:\tlinux-mediatek@lists.infradead.org (moderated for non-subscribers)",
    "S:\tMaintained",
    "F:\tDocumentation/devicetree/bindings/mfd/mediatek,mt6375.yaml",
    "F:\tDocumentation/devicetree/bindings/power/supply/mediatek,mt6375-charger.yaml",
    "F:\tDocumentation/devicetree/bindings/usb/mediatek,mt6375-tcpc.yaml",
    "F:\tdrivers/iio/adc/mt6375-adc.c",
    "F:\tdrivers/power/supply/mt6375-charger.c",
    "F:\tdrivers/regulator/mt6375-otg-regulator.c",
    "F:\tdrivers/usb/typec/tcpm/tcpci_mt6375.c",
    "F:\tinclude/dt-bindings/iio/adc/mediatek,mt6375-adc.h",
])
commit("MAINTAINERS: Add an entry for the MediaTek MT6375 drivers",
       "Add myself as the maintainer of the MT6375 sub-PMIC drivers (ADC,\n"
       "charger, OTG regulator, TCPC) and their bindings. The MFD core is a\n"
       "variant in mt6370.c.")
