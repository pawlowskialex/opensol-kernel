// SPDX-License-Identifier: GPL-2.0-only
/*
 * MediaTek MT6375 USB Type-C/PD port controller
 *
 * A TCPCI-compliant port controller behind the MT6375 sub-PMIC. Its alert is
 * one of the sub-PMIC's interrupts; its registers are bank 0 of the parent's
 * regmap.
 */

#include <linux/bits.h>
#include <linux/interrupt.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeirq.h>
#include <linux/regmap.h>
#include <linux/regulator/consumer.h>
#include <linux/usb/tcpci.h>
#include <linux/usb/tcpm.h>

#define MT6375_REG_PHYCTRL1	0x80
#define MT6375_REG_PHYCTRL2	0x81
#define MT6375_REG_PHYCTRL3	0x82
#define MT6375_REG_PHYCTRL7	0x86
#define MT6375_REG_VCONCTRL3	0x8c
#define MT6375_REG_SYSCTRL1	0x8f
#define MT6375_REG_PHYCTRL9	0xac
#define MT6375_REG_SYSCTRL3	0xb0
#define MT6375_REG_TCPCCTRL1	0xb1
#define MT6375_REG_HILOCTRL9	0xc8
#define MT6375_REG_SHIELDCTRL1	0xca

#define MT6375_SWRESET		BIT(0)
#define MT6375_OPEN40MS_EN	BIT(4)
#define MT6375_BLEED_DISC_EN	BIT(3)

#define MT6375_VENDOR_ID	0x29cf
#define MT6375_PRODUCT_ID	0x6375

struct mt6375_tcpc {
	struct device *dev;
	struct regulator *vbus;
	struct tcpci *tcpci;
	struct tcpci_data tcpci_data;
};

static const struct reg_sequence mt6375_tcpc_init_seq[] = {
	REG_SEQ(MT6375_REG_SYSCTRL3, MT6375_SWRESET, 1000),
	/* tTCPCFilter: 250 us */
	REG_SEQ0(MT6375_REG_TCPCCTRL1, 0x0a),
	/* BMC PHY: transition count, CDR threshold, windows, idle, retry */
	REG_SEQ0(MT6375_REG_PHYCTRL1, 0x74),
	REG_SEQ0(MT6375_REG_PHYCTRL2, 0x3a),
	REG_SEQ0(MT6375_REG_PHYCTRL3, 0x82),
	REG_SEQ0(MT6375_REG_PHYCTRL7, 0x36),
	REG_SEQ0(MT6375_REG_PHYCTRL9, 0x3c),
	/* VCONN current limit mode */
	REG_SEQ0(MT6375_REG_VCONCTRL3, 0x41),
	/* CC high/low filter: 250 us */
	REG_SEQ0(MT6375_REG_HILOCTRL9, 0x0a),
};

static int mt6375_tcpc_init(struct tcpci *tcpci, struct tcpci_data *data)
{
	struct regmap *regmap = data->regmap;
	int ret;

	ret = regmap_multi_reg_write(regmap, mt6375_tcpc_init_seq,
				     ARRAY_SIZE(mt6375_tcpc_init_seq));
	if (ret)
		return ret;

	/*
	 * The sub-PMIC only forwards rising edges of the alert line, so no
	 * alert may stay pending: clear the fault the reset reports. The
	 * TCPCI core masks the alerts it doesn't handle.
	 */
	ret = regmap_write(regmap, TCPC_FAULT_STATUS,
			   TCPC_FAULT_STATUS_ALL_REG_RST_TO_DEFAULT);
	if (ret)
		return ret;

	/* Open CC for 40 ms when the system under-voltage protection trips */
	ret = regmap_set_bits(regmap, MT6375_REG_SHIELDCTRL1, MT6375_OPEN40MS_EN);
	if (ret)
		return ret;

	ret = regmap_set_bits(regmap, TCPC_TCPC_CTRL, TCPC_TCPC_CTRL_EN_LK4CONN_ALRT);
	if (ret)
		return ret;

	/* The bleed discharge costs about 2 mA */
	ret = regmap_clear_bits(regmap, TCPC_POWER_CTRL, MT6375_BLEED_DISC_EN);
	if (ret)
		return ret;

	/* Shipping mode off, auto-idle on, 6.4 ms idle timeout */
	ret = regmap_write(regmap, MT6375_REG_SYSCTRL1, 0x38);
	if (ret)
		return ret;

	fsleep(1000);
	return 0;
}

static int mt6375_tcpc_set_vbus(struct tcpci *tcpci, struct tcpci_data *data,
				bool source, bool sink)
{
	struct mt6375_tcpc *priv = container_of(data, struct mt6375_tcpc,
						tcpci_data);
	int ret;

	ret = regulator_is_enabled(priv->vbus);
	if (ret < 0)
		return ret;

	if (ret && !source)
		return regulator_disable(priv->vbus);

	if (!ret && source)
		return regulator_enable(priv->vbus);

	return 0;
}

/*
 * tcpci_irq() only returns once no unmasked alert is pending, so the alert
 * line is idle again and the next alert makes the edge the sub-PMIC needs.
 */
static irqreturn_t mt6375_tcpc_irq(int irq, void *data)
{
	struct mt6375_tcpc *priv = data;

	return tcpci_irq(priv->tcpci);
}

static int mt6375_tcpc_check_ids(struct mt6375_tcpc *priv)
{
	struct regmap *regmap = priv->tcpci_data.regmap;
	__le16 vid, pid;
	int ret;

	ret = regmap_raw_read(regmap, TCPC_VENDOR_ID, &vid, sizeof(vid));
	if (ret)
		return ret;

	ret = regmap_raw_read(regmap, TCPC_PRODUCT_ID, &pid, sizeof(pid));
	if (ret)
		return ret;

	if (le16_to_cpu(vid) != MT6375_VENDOR_ID ||
	    le16_to_cpu(pid) != MT6375_PRODUCT_ID)
		return dev_err_probe(priv->dev, -ENODEV,
				     "Unknown vendor/product ID %04x:%04x\n",
				     le16_to_cpu(vid), le16_to_cpu(pid));

	return 0;
}

static void mt6375_tcpc_unregister_port(void *tcpci)
{
	tcpci_unregister_port(tcpci);
}

static int mt6375_tcpc_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct mt6375_tcpc *priv;
	int irq, ret;

	priv = devm_kzalloc_obj(dev, *priv);
	if (!priv)
		return -ENOMEM;

	priv->dev = dev;

	priv->tcpci_data.regmap = dev_get_regmap(dev->parent, NULL);
	if (!priv->tcpci_data.regmap)
		return dev_err_probe(dev, -ENODEV, "Failed to get regmap\n");

	ret = mt6375_tcpc_check_ids(priv);
	if (ret)
		return ret;

	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;

	priv->tcpci_data.auto_discharge_disconnect = 1;
	priv->tcpci_data.init = mt6375_tcpc_init;

	/* The connector's VBUS supply, needed to act as a power source */
	struct device_node *connector __free(device_node) =
		of_get_child_by_name(dev->of_node, "connector");

	priv->vbus = devm_of_regulator_get_optional(dev, connector, "vbus");
	if (!IS_ERR(priv->vbus))
		priv->tcpci_data.set_vbus = mt6375_tcpc_set_vbus;
	else if (PTR_ERR(priv->vbus) != -ENODEV)
		return dev_err_probe(dev, PTR_ERR(priv->vbus),
				     "Failed to get VBUS supply\n");

	priv->tcpci = tcpci_register_port(dev, &priv->tcpci_data);
	if (IS_ERR(priv->tcpci))
		return dev_err_probe(dev, PTR_ERR(priv->tcpci),
				     "Failed to register TCPCI port\n");

	ret = devm_add_action_or_reset(dev, mt6375_tcpc_unregister_port,
				       priv->tcpci);
	if (ret)
		return ret;

	ret = devm_request_threaded_irq(dev, irq, NULL, mt6375_tcpc_irq,
					IRQF_ONESHOT, dev_name(dev), priv);
	if (ret)
		return dev_err_probe(dev, ret, "Failed to request IRQ\n");

	device_init_wakeup(dev, true);
	return dev_pm_set_wake_irq(dev, irq);
}

static void mt6375_tcpc_remove(struct platform_device *pdev)
{
	dev_pm_clear_wake_irq(&pdev->dev);
	device_init_wakeup(&pdev->dev, false);
}

static const struct of_device_id mt6375_tcpc_of_match[] = {
	{ .compatible = "mediatek,mt6375-tcpc" },
	{ }
};
MODULE_DEVICE_TABLE(of, mt6375_tcpc_of_match);

static struct platform_driver mt6375_tcpc_driver = {
	.driver = {
		.name = "mt6375-tcpc",
		.of_match_table = mt6375_tcpc_of_match,
	},
	.probe = mt6375_tcpc_probe,
	.remove = mt6375_tcpc_remove,
};
module_platform_driver(mt6375_tcpc_driver);

MODULE_DESCRIPTION("MediaTek MT6375 USB Type-C port controller driver");
MODULE_LICENSE("GPL");
