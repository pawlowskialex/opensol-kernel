#!/usr/bin/env python3
"""Build series 14 (MediaTek MT6789 USB) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: usb: mediatek,musb: Add MT6789 and a graph port
  2. dt-bindings: phy: mediatek,tphy: Add MT6789 and forced VBUS-valid
  3. phy: mediatek: tphy: Optionally force the VBUS session signals
  4. usb: musb: mediatek: Set the PHY mode before starting a session
  5. usb: musb: mediatek: Start the controller for the host role
  6. usb: musb: gadget: Leave a host session alone on gadget (un)binding
  7. usb: musb: mediatek: Balance runtime PM and clocks on removal
  8. usb: musb: mediatek: Gate the clocks while the controller is suspended

The MT6789 has a MUSB dual-role controller with a T-PHY v2 USB2 port,
supported by the in-tree drivers. On the DC-1, VBUS is handled by the
MT6375 Type-C port controller and doesn't reach the PHY's session inputs,
so the PHY must report a valid session itself; the role comes from TCPM
through the controller's USB role switch, linked by a graph port.
See docs/usb.md.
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


B = "Documentation/devicetree/bindings/usb/mediatek,musb.yaml"
edit(B, """          - mediatek,mt8516-musb
          - mediatek,mt2701-musb
          - mediatek,mt7623-musb""", """          - mediatek,mt2701-musb
          - mediatek,mt6789-musb
          - mediatek,mt7623-musb
          - mediatek,mt8516-musb""")
edit(B, """  connector:
    $ref: /schemas/connector/usb-connector.yaml#
    description: Connector for dual role switch
    type: object

dependencies:
  usb-role-switch: [ connector ]
  connector: [ usb-role-switch ]
""", """  connector:
    $ref: /schemas/connector/usb-connector.yaml#
    description: Connector for dual role switch
    type: object

  port:
    $ref: /schemas/graph.yaml#/properties/port
    description:
      Link to the USB connector whose port controller switches the role,
      such as a USB Type-C connector.

dependencies:
  connector: [ usb-role-switch ]
  port: [ usb-role-switch ]
""")
commit("dt-bindings: usb: mediatek,musb: Add MT6789 and a graph port",
       "Add the MT6789, whose MUSB controller is compatible with the generic\n"
       "MediaTek one.\n\n"
       "The role switch could only be described together with a connector\n"
       "node of the controller. Allow a graph port as well, so that the\n"
       "controller can be the role switch of a USB Type-C connector described\n"
       "elsewhere, as with the other MediaTek USB controllers.")

T = "Documentation/devicetree/bindings/phy/mediatek,tphy.yaml"
edit(T, """              - mediatek,mt6893-tphy
""", """              - mediatek,mt6789-tphy
              - mediatek,mt6893-tphy
""")
edit(T, """      mediatek,bc12:
        description:
          Specify the flag to enable BC1.2 if support it
        type: boolean
""", """      mediatek,bc12:
        description:
          Specify the flag to enable BC1.2 if support it
        type: boolean

      mediatek,force-vbus-valid:
        description:
          VBUS is not connected to the port's session detection, e.g. because
          a USB Type-C port controller handles it. Report a valid VBUS
          session while the port is in device or host mode (U2 phy).
        type: boolean
""")
commit("dt-bindings: phy: mediatek,tphy: Add MT6789 and forced VBUS-valid",
       "Add the MT6789, a T-PHY v2.\n\n"
       "On some boards VBUS doesn't reach the U2 port's session detection;\n"
       "a USB Type-C port controller monitors it instead. The controller then\n"
       "never sees a valid session. Add a flag for the PHY to report one in\n"
       "device and host mode.")

P = "drivers/phy/mediatek/phy-mtk-tphy.c"
edit(P, """#define P2C_FORCE_IDDIG		BIT(9)
#define P2C_RG_VBUSVALID		BIT(5)
#define P2C_RG_SESSEND			BIT(4)
#define P2C_RG_AVALID			BIT(2)
#define P2C_RG_IDDIG			BIT(1)
""", """#define P2C_FORCE_VBUSVALID		BIT(13)
#define P2C_FORCE_SESSEND		BIT(12)
#define P2C_FORCE_BVALID		BIT(11)
#define P2C_FORCE_AVALID		BIT(10)
#define P2C_FORCE_IDDIG		BIT(9)
#define P2C_RG_VBUSVALID		BIT(5)
#define P2C_RG_SESSEND			BIT(4)
#define P2C_RG_BVALID			BIT(3)
#define P2C_RG_AVALID			BIT(2)
#define P2C_RG_IDDIG			BIT(1)
#define P2C_FORCE_SESSION	(P2C_FORCE_VBUSVALID | P2C_FORCE_SESSEND | \\
				 P2C_FORCE_BVALID | P2C_FORCE_AVALID)
#define P2C_RG_SESSION		(P2C_RG_VBUSVALID | P2C_RG_SESSEND | \\
				 P2C_RG_BVALID | P2C_RG_AVALID)
""")
edit(P, """	bool bc12_en;
	bool type_force_mode;
};""", """	bool bc12_en;
	bool force_vbus_valid;
	bool type_force_mode;
};""")
edit(P, """	tmp = readl(u2_banks->com + U3P_U2PHYDTM1);
	switch (mode) {
	case PHY_MODE_USB_DEVICE:
		tmp |= P2C_FORCE_IDDIG | P2C_RG_IDDIG;
		break;
	case PHY_MODE_USB_HOST:
		tmp |= P2C_FORCE_IDDIG;
		tmp &= ~P2C_RG_IDDIG;
		break;
	case PHY_MODE_USB_OTG:
		tmp &= ~(P2C_FORCE_IDDIG | P2C_RG_IDDIG);
		break;
	default:
		return;
	}
	writel(tmp, u2_banks->com + U3P_U2PHYDTM1);""", """	tmp = readl(u2_banks->com + U3P_U2PHYDTM1);
	switch (mode) {
	case PHY_MODE_USB_DEVICE:
		tmp |= P2C_FORCE_IDDIG | P2C_RG_IDDIG;
		break;
	case PHY_MODE_USB_HOST:
		tmp |= P2C_FORCE_IDDIG;
		tmp &= ~P2C_RG_IDDIG;
		break;
	case PHY_MODE_USB_OTG:
		tmp &= ~(P2C_FORCE_IDDIG | P2C_RG_IDDIG);
		break;
	default:
		return;
	}

	/*
	 * Without VBUS at the session detection, report a valid session: as
	 * a B-device with VBUS from the host, as an A-device with VBUS from
	 * the board.
	 */
	if (instance->force_vbus_valid) {
		tmp &= ~(P2C_FORCE_SESSION | P2C_RG_SESSION);
		if (mode == PHY_MODE_USB_DEVICE)
			tmp |= P2C_FORCE_SESSION | P2C_RG_VBUSVALID |
			       P2C_RG_BVALID | P2C_RG_AVALID;
		else if (mode == PHY_MODE_USB_HOST)
			tmp |= P2C_FORCE_SESSION | P2C_RG_VBUSVALID |
			       P2C_RG_AVALID;
	}

	writel(tmp, u2_banks->com + U3P_U2PHYDTM1);""")
edit(P, """	instance->bc12_en = device_property_read_bool(dev, "mediatek,bc12");
""", """	instance->bc12_en = device_property_read_bool(dev, "mediatek,bc12");
	instance->force_vbus_valid =
		device_property_read_bool(dev, "mediatek,force-vbus-valid");
""")
commit("phy: mediatek: tphy: Optionally force the VBUS session signals",
       "On some boards VBUS doesn't reach the U2 port's session detection,\n"
       "because a USB Type-C port controller monitors it. The USB controller\n"
       "then never sees a valid session and doesn't connect as a device, or\n"
       "reports a VBUS error as a host.\n\n"
       "With \"mediatek,force-vbus-valid\", force the session signals when the\n"
       "role is set: VBUS valid, B-session and A-session valid in device mode,\n"
       "VBUS valid and A-session valid in host mode, and back to the detected\n"
       "signals in OTG mode, i.e. when no role is set.\n\n"
       "The forced session bits were found by the dc-1-pmos community port.",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/commit/a1a5a465fb610583c9e688a24740155263d30391\n")

G = "drivers/usb/musb/mediatek.c"
edit(G, """		if (glue->role == USB_ROLE_NONE)
			phy_power_on(glue->phy);

		devctl |= MUSB_DEVCTL_SESSION;""", """		if (glue->role == USB_ROLE_NONE)
			phy_power_on(glue->phy);

		/* The PHY must report an A-device before the session starts */
		phy_set_mode(glue->phy, glue->phy_mode);
		devctl |= MUSB_DEVCTL_SESSION;""")
edit(G, """		if (glue->role == USB_ROLE_NONE)
			phy_power_on(glue->phy);

		MUSB_DEV_MODE(musb);""", """		if (glue->role == USB_ROLE_NONE)
			phy_power_on(glue->phy);

		phy_set_mode(glue->phy, glue->phy_mode);
		MUSB_DEV_MODE(musb);""")
edit(G, """		if (glue->role != USB_ROLE_NONE)
			phy_power_off(glue->phy);

		break;""", """		phy_set_mode(glue->phy, glue->phy_mode);
		if (glue->role != USB_ROLE_NONE)
			phy_power_off(glue->phy);

		break;""")
edit(G, """	glue->role = new_role;
	phy_set_mode(glue->phy, glue->phy_mode);

	return 0;""", """	glue->role = new_role;

	return 0;""")
commit("usb: musb: mediatek: Set the PHY mode before starting a session",
       "When switching to the host role, the session was started before the\n"
       "PHY was put into host mode, i.e. while the PHY still reported a\n"
       "B-device. MUSB then starts a B-device session; with the PHY switched\n"
       "afterwards, a device that connects is seen but doesn't answer, and\n"
       "enumeration times out.\n\n"
       "Set the PHY mode first in every role, then start or stop the session.",
       trailers='Fixes: 0990366bab3c ("usb: musb: Add support for MediaTek musb controller")\n')

C = "drivers/usb/musb/musb_core.c"
edit(C, """	musb_platform_enable(musb);
	musb_writeb(regs, MUSB_DEVCTL, devctl);
}
""", """	musb_platform_enable(musb);
	musb_writeb(regs, MUSB_DEVCTL, devctl);
}
EXPORT_SYMBOL_GPL(musb_start);
""")
edit(G, """		/* The PHY must report an A-device before the session starts */
		phy_set_mode(glue->phy, glue->phy_mode);
		devctl |= MUSB_DEVCTL_SESSION;""", """		/* The PHY must report an A-device before the session starts */
		phy_set_mode(glue->phy, glue->phy_mode);

		/*
		 * In OTG mode, only the gadget driver starts the controller
		 * (see musb_has_gadget()); without one, start it here.
		 */
		if (!musb->gadget_driver) {
			pm_runtime_get_sync(musb->controller);
			musb_start(musb);
			pm_runtime_put_autosuspend(musb->controller);
		}
		devctl |= MUSB_DEVCTL_SESSION;""")
edit(G, """#include <linux/platform_device.h>
""", """#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
""")
commit("usb: musb: mediatek: Start the controller for the host role",
       "In OTG mode, MUSB is started (interrupts enabled, high speed allowed)\n"
       "by the gadget driver: the root hub's port power only starts it when\n"
       "the controller has no gadget side, see musb_has_gadget(). With a USB\n"
       "role switch, the host role can be set while no gadget driver is bound,\n"
       "e.g. at boot before userspace binds one, or after it was unbound,\n"
       "which also stops the controller. The session then starts with the\n"
       "interrupts masked, and connected devices are never seen.\n\n"
       "Start the controller when switching to the host role without a gadget\n"
       "driver, and export musb_start() for that.",
       trailers='Fixes: 0990366bab3c ("usb: musb: Add support for MediaTek musb controller")\n')

U = "drivers/usb/musb/musb_gadget.c"
edit(U, """static int musb_gadget_start(struct usb_gadget *g,
		struct usb_gadget_driver *driver);
static int musb_gadget_stop(struct usb_gadget *g);
""", """static int musb_gadget_start(struct usb_gadget *g,
		struct usb_gadget_driver *driver);
static int musb_gadget_stop(struct usb_gadget *g);

/*
 * A dual-role controller running a host session must not be stopped or
 * restarted as a peripheral when a gadget driver binds or unbinds; the
 * role switch starts the peripheral side when it is needed.
 */
static bool musb_in_host_session(struct musb *musb)
{
	return is_host_active(musb) &&
	       (musb_readb(musb->mregs, MUSB_DEVCTL) & MUSB_DEVCTL_SESSION);
}
""")
edit(U, """	musb->softconnect = 0;
	musb->gadget_driver = driver;

	spin_lock_irqsave(&musb->lock, flags);
	musb->is_active = 1;
""", """	musb->softconnect = 0;
	musb->gadget_driver = driver;

	spin_lock_irqsave(&musb->lock, flags);
	if (musb_in_host_session(musb)) {
		/* The transceiver may reset the OTG state; keep the host's */
		enum usb_otg_state state = musb_get_state(musb);

		if (musb->xceiv)
			otg_set_peripheral(musb->xceiv->otg, &musb->g);
		musb_set_state(musb, state);
		spin_unlock_irqrestore(&musb->lock, flags);
		goto out;
	}

	musb->is_active = 1;
""")
edit(U, """	if (musb->xceiv && musb->xceiv->last_event == USB_EVENT_ID)
		musb_platform_set_vbus(musb, 1);

	pm_runtime_put_autosuspend(musb->controller);
""", """	if (musb->xceiv && musb->xceiv->last_event == USB_EVENT_ID)
		musb_platform_set_vbus(musb, 1);

out:
	pm_runtime_put_autosuspend(musb->controller);
""")
edit(U, """	spin_lock_irqsave(&musb->lock, flags);

	musb_hnp_stop(musb);

	(void) musb_gadget_vbus_draw(&musb->g, 0);

	musb_set_state(musb, OTG_STATE_UNDEFINED);
	musb_stop(musb);

	if (musb->xceiv)
		otg_set_peripheral(musb->xceiv->otg, NULL);
	else
		phy_set_mode(musb->phy, PHY_MODE_INVALID);

	musb->is_active = 0;
	musb->gadget_driver = NULL;
""", """	spin_lock_irqsave(&musb->lock, flags);

	if (musb_in_host_session(musb)) {
		if (musb->xceiv)
			otg_set_peripheral(musb->xceiv->otg, NULL);
		musb->gadget_driver = NULL;
		spin_unlock_irqrestore(&musb->lock, flags);
		goto out;
	}

	musb_hnp_stop(musb);

	(void) musb_gadget_vbus_draw(&musb->g, 0);

	musb_set_state(musb, OTG_STATE_UNDEFINED);
	musb_stop(musb);

	if (musb->xceiv)
		otg_set_peripheral(musb->xceiv->otg, NULL);
	else
		phy_set_mode(musb->phy, PHY_MODE_INVALID);

	musb->is_active = 0;
	musb->gadget_driver = NULL;
""")
edit(U, """	 * that currently misbehaves.
	 */
	usb_gadget_set_state(g, USB_STATE_NOTATTACHED);

	/* Force check of devctl register for PM runtime */
	pm_runtime_put_autosuspend(musb->controller);
""", """	 * that currently misbehaves.
	 */
	usb_gadget_set_state(g, USB_STATE_NOTATTACHED);

out:
	/* Force check of devctl register for PM runtime */
	pm_runtime_put_autosuspend(musb->controller);
""")
commit("usb: musb: gadget: Leave a host session alone on gadget (un)binding",
       "Binding or unbinding a gadget driver while a dual-role controller is\n"
       "the host restarts it as a peripheral: musb_gadget_stop() calls\n"
       "musb_stop(), which masks the interrupts and clears DEVCTL, and\n"
       "musb_gadget_start() then sets the OTG state to B_IDLE and starts a\n"
       "B-device session. The hub driver only powers the root port once, so\n"
       "nothing starts the host again, and the devices on the bus are lost.\n\n"
       "This happens with a USB role switch, where the role is set by the\n"
       "Type-C port controller independently of the gadget driver: a device\n"
       "attached at boot is lost when userspace (re)binds its configfs gadget.\n\n"
       "While the controller is the host with a session running, only record\n"
       "the gadget driver and leave the controller and its OTG state alone\n"
       "(the generic transceiver's set_peripheral() resets the state to\n"
       "B_IDLE, after which a host disconnect is ignored). The controller\n"
       "stays started, so a later switch to the peripheral role finds it as\n"
       "it would if the gadget driver had been bound before the host session.")

# ------------------------------------------------------------ 7: exit/remove balance
edit(G, """	mtk_otg_switch_exit(glue);
	phy_power_off(glue->phy);
	phy_exit(glue->phy);
	clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);

	pm_runtime_put_sync(dev);
	pm_runtime_disable(dev);
	return 0;
}
""", """	mtk_otg_switch_exit(glue);
	phy_power_off(glue->phy);
	phy_exit(glue->phy);
	return 0;
}
""")
edit(G, """	platform_device_unregister(glue->musb_pdev);
	usb_phy_generic_unregister(usb_phy);
}
""", """	platform_device_unregister(glue->musb_pdev);
	usb_phy_generic_unregister(usb_phy);
	clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);
	pm_runtime_put_sync(&pdev->dev);
	pm_runtime_disable(&pdev->dev);
}
""")
commit("usb: musb: mediatek: Balance runtime PM and clocks on removal",
       "mtk_musb_exit() runs from musb_remove(), which drops its own runtime PM\n"
       "reference on the controller and disables runtime PM afterwards. The\n"
       "extra pm_runtime_put_sync() underflows the usage count (\"Runtime PM\n"
       "usage count underflow!\" on every unbind), and the clocks it disables\n"
       "were enabled by the glue's probe.\n\n"
       "Leave the controller's runtime PM to the MUSB core, and disable the\n"
       "clocks and the glue's runtime PM in the glue's remove(), balancing its\n"
       "probe().",
       trailers='Fixes: 0990366bab3c ("usb: musb: Add support for MediaTek musb controller")\n')

# ------------------------------------------------------------ 8: glue runtime PM
edit(G, """static int musb_usb_role_sx_set(struct usb_role_switch *sw, enum usb_role role)
{
	return mtk_otg_switch_set(usb_role_switch_get_drvdata(sw), role);
}
""", """static int musb_usb_role_sx_set(struct usb_role_switch *sw, enum usb_role role)
{
	struct mtk_glue *glue = usb_role_switch_get_drvdata(sw);
	struct device *dev = glue->musb->controller;
	int ret;

	/* The switch accesses the controller, which may be suspended */
	ret = pm_runtime_resume_and_get(dev);
	if (ret)
		return ret;

	ret = mtk_otg_switch_set(glue, role);
	pm_runtime_put_autosuspend(dev);

	return ret;
}
""")
edit(G, """	platform_set_drvdata(pdev, glue);
	pm_runtime_enable(dev);
	pm_runtime_get_sync(dev);

	ret = clk_bulk_prepare_enable(MTK_MUSB_CLKS_NUM, glue->clks);
	if (ret)
		goto err_enable_clk;
""", """	platform_set_drvdata(pdev, glue);
	pm_runtime_enable(dev);
	ret = pm_runtime_resume_and_get(dev);
	if (ret)
		goto err_enable_clk;
""")
edit(G, """		goto err_device_register;
	}

	return 0;

err_device_register:
	clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);
err_enable_clk:
	pm_runtime_put_sync(dev);
	pm_runtime_disable(dev);
""", """		goto err_device_register;
	}

	/* The controller keeps the glue resumed while it is active */
	pm_runtime_put(dev);

	return 0;

err_device_register:
	pm_runtime_put_sync(dev);
err_enable_clk:
	pm_runtime_disable(dev);
""")
edit(G, """	platform_device_unregister(glue->musb_pdev);
	usb_phy_generic_unregister(usb_phy);
	clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);
	pm_runtime_put_sync(&pdev->dev);
	pm_runtime_disable(&pdev->dev);
}
""", """	platform_device_unregister(glue->musb_pdev);
	usb_phy_generic_unregister(usb_phy);
	pm_runtime_disable(&pdev->dev);
	if (!pm_runtime_status_suspended(&pdev->dev))
		clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);
	pm_runtime_set_suspended(&pdev->dev);
}

static int mtk_musb_runtime_suspend(struct device *dev)
{
	struct mtk_glue *glue = dev_get_drvdata(dev);

	clk_bulk_disable_unprepare(MTK_MUSB_CLKS_NUM, glue->clks);

	return 0;
}

static int mtk_musb_runtime_resume(struct device *dev)
{
	struct mtk_glue *glue = dev_get_drvdata(dev);

	return clk_bulk_prepare_enable(MTK_MUSB_CLKS_NUM, glue->clks);
}

static DEFINE_RUNTIME_DEV_PM_OPS(mtk_musb_pm_ops, mtk_musb_runtime_suspend,
				 mtk_musb_runtime_resume, NULL);
""")
edit(G, """		   .name = "musb-mtk",
		   .of_match_table = of_match_ptr(mtk_musb_match),
""", """		   .name = "musb-mtk",
		   .of_match_table = of_match_ptr(mtk_musb_match),
		   .pm = pm_ptr(&mtk_musb_pm_ops),
""")
commit("usb: musb: mediatek: Gate the clocks while the controller is suspended",
       "The glue enables the controller's clocks at probe and keeps them on,\n"
       "although the MUSB core runtime-suspends the controller whenever no\n"
       "session is active. With the USB PLL and the controller's bus clock\n"
       "running, the SoC can't reach its deeper idle states.\n\n"
       "Gate the clocks in the glue's runtime PM callbacks. The controller is\n"
       "the glue's child, so the glue suspends once the controller has (its\n"
       "context saved) and resumes before it. The USB role switch is the one\n"
       "path that accesses the controller from outside the MUSB core: resume\n"
       "the controller around it.\n\n"
       "For system sleep, the MUSB core resumes the controller to save its\n"
       "context and holds it resumed until system resume; force the glue into\n"
       "runtime suspend after that, so the clocks are off while the system\n"
       "sleeps.")
