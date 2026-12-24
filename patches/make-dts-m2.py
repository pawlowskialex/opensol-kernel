#!/usr/bin/env python3
"""Add the M2 DT changes on top of series 05 (cwd: kernel worktree at 05).

Produces three commits:

  1. arm64: dts: mediatek: mt6789: Add power domains            (goes with 04)
  2. arm64: dts: mediatek: mt6789: Add GPU                      (goes with 13)
  3. arm64: dts: mediatek: mt8781-daylight-dc1: Enable the GPU  (goes with 13)

Scope of the SCPSYS node: MD, CONN, MFG0-3 and AUDIO. DISP and the multimedia
domains nested under it (IPE, ISP, VDEC, VENC, CAM*) reference mmsys clocks,
which come with the display series; listing a domain whose clock provider is
missing makes the whole power controller defer.

The MFG layout follows mainline MT8188: MFG1 holds the GPU PLL mux plus its
bypass parent ("alt", kept running so the mux notifier can park the GPU on it
while MFGPLL relocks); MFG2/MFG3 are the two shader-core domains. The GPU OPP
table is the community port's (in daily use on DC-1 units, this one
included).
"""
import re
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
DT = "arch/arm64/boot/dts/mediatek/"
SOC = DT + "mt6789.dtsi"
DC1 = DT + "mt8781-daylight-dc1.dts"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def sort_refs(path):
    """Keep the top-level &label { ... }; overrides after the root node in
    alphabetical order (Documentation/devicetree/bindings/dts-coding-style.rst),
    whichever anchor an edit used. Text before the first override is kept."""
    s = open(path).read()
    m = re.search(r"^&", s, re.M)
    if not m:
        return
    head, rest = s[:m.start()], s[m.start():]
    blocks = re.findall(r"^&[^\n]*\{\n(?:.*\n)*?^\};\n", rest, re.M)
    if re.sub(r"\n+", "\n", "".join(blocks)) != re.sub(r"\n+", "\n", rest):
        raise SystemExit(f"{path}: unexpected text between overrides")
    blocks.sort(key=lambda b: re.match(r"&([\w-]+)", b).group(1))
    open(path, "w").write(head + "\n".join(blocks))


def commit(subject, body):
    sort_refs(DC1)
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# ------------------------------------------------------------ 1: SCPSYS
edit(SOC, "#include <dt-bindings/interrupt-controller/irq.h>\n",
     "#include <dt-bindings/interrupt-controller/irq.h>\n"
     "#include <dt-bindings/power/mediatek,mt6789-power.h>\n")
edit(SOC, "\t\twatchdog: watchdog@10007000 {\n", """\t\tscpsys: syscon@10006000 {
			compatible = "mediatek,mt6789-scpsys", "syscon", "simple-mfd";
			reg = <0 0x10006000 0 0x1000>;

			spm: power-controller {
				compatible = "mediatek,mt6789-power-controller";
				#address-cells = <1>;
				#size-cells = <0>;
				#power-domain-cells = <1>;
				access-controllers = <&infracfg_ao>;

				power-domain@MT6789_POWER_DOMAIN_MD {
					reg = <MT6789_POWER_DOMAIN_MD>;
					#power-domain-cells = <0>;
				};

				power-domain@MT6789_POWER_DOMAIN_CONN {
					reg = <MT6789_POWER_DOMAIN_CONN>;
					#power-domain-cells = <0>;
				};

				mfg0: power-domain@MT6789_POWER_DOMAIN_MFG0 {
					reg = <MT6789_POWER_DOMAIN_MFG0>;
					#address-cells = <1>;
					#size-cells = <0>;
					#power-domain-cells = <1>;

					mfg1: power-domain@MT6789_POWER_DOMAIN_MFG1 {
						reg = <MT6789_POWER_DOMAIN_MFG1>;
						clocks = <&topckgen CLK_TOP_MFG_PLL_SEL>,
							 <&topckgen CLK_TOP_MFG_REF_SEL>;
						clock-names = "mfg", "alt";
						#address-cells = <1>;
						#size-cells = <0>;
						#power-domain-cells = <1>;

						power-domain@MT6789_POWER_DOMAIN_MFG2 {
							reg = <MT6789_POWER_DOMAIN_MFG2>;
							#power-domain-cells = <0>;
						};

						power-domain@MT6789_POWER_DOMAIN_MFG3 {
							reg = <MT6789_POWER_DOMAIN_MFG3>;
							#power-domain-cells = <0>;
						};
					};
				};

				power-domain@MT6789_POWER_DOMAIN_AUDIO {
					reg = <MT6789_POWER_DOMAIN_AUDIO>;
					clocks = <&topckgen CLK_TOP_AUD_INTBUS_SEL>,
						 <&infracfg_ao CLK_IFRAO_AUDIO_26M_BCLK>,
						 <&infracfg_ao CLK_IFRAO_AUDIO>;
					clock-names = "audio", "audio1", "audio2";
					#power-domain-cells = <0>;
				};
			};
		};

		watchdog: watchdog@10007000 {
""")
commit("arm64: dts: mediatek: mt6789: Add power domains",
       "Add the SCPSYS power controller with the modem, connectivity, GPU and\n"
       "audio power domains.\n\n"
       "The display domain and the multimedia domains nested under it need the\n"
       "mmsys clocks and are left for the display support.")

# The MFG domains need their supplies: without domain-supply the SCPSYS
# driver fails its whole probe (MTK_SCPD_DOMAIN_SUPPLY), so the board's go
# with the domains, not with the GPU (review 2026-11-22, blocker 6).
edit(DC1, "&mmc0 {\n", """&mfg0 {
	domain-supply = <&mt6366_vsram_gpu_reg>;
};

&mfg1 {
	domain-supply = <&mt6366_vgpu_reg>;
};

&mmc0 {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Supply the GPU power domains",
       "The GPU power domains switch the MT6366 VSRAM_GPU and VGPU rails.\n"
       "Hand them to the domains; the SCPSYS driver doesn't probe without them.")

# ------------------------------------------------------------ 2: GPU
OPPS = [(390, 675000), (467, 681250), (545, 687500), (622, 693750), (700, 700000),
        (711, 706250), (722, 712500), (733, 718750), (745, 725000), (756, 731250),
        (767, 737500), (778, 743750), (790, 750000), (812, 756250), (823, 762500),
        (835, 768750), (846, 775000), (857, 781250), (868, 787500), (880, 793750),
        (893, 800000), (907, 806250), (921, 812500), (935, 818750), (948, 825000),
        (962, 831250), (976, 843750), (990, 850000), (1003, 856250), (1017, 862500),
        (1031, 868750), (1045, 875000), (1058, 881250), (1072, 887500),
        (1086, 893750), (1100, 900000)]
opp = "\tgpu_opp_table: opp-table-gpu {\n\t\tcompatible = \"operating-points-v2\";\n\t\topp-shared;\n"
for mhz, uv in OPPS:
    opp += (f"\n\t\topp-{mhz}000000 {{\n\t\t\topp-hz = /bits/ 64 <{mhz}000000>;\n"
            f"\t\t\topp-microvolt = <{uv}>;\n\t\t}};\n")
opp += "\t};\n\n"
edit(SOC, "\tclk26m: oscillator-26m {\n", opp + "\tclk26m: oscillator-26m {\n")
edit(SOC, """			#phy-cells = <0>;
			status = "disabled";
		};
	};
};
""", """			#phy-cells = <0>;
			status = "disabled";
		};

		gpu: gpu@13000000 {
			compatible = "mediatek,mt6789-mali", "mediatek,mt8370-mali",
				     "arm,mali-valhall-jm";
			reg = <0 0x13000000 0 0x4000>;
			interrupts = <GIC_SPI 398 IRQ_TYPE_LEVEL_HIGH 0>,
				     <GIC_SPI 397 IRQ_TYPE_LEVEL_HIGH 0>,
				     <GIC_SPI 396 IRQ_TYPE_LEVEL_HIGH 0>;
			interrupt-names = "job", "mmu", "gpu";
			clocks = <&mfgcfg CLK_MFGCFG_BG3D>;
			operating-points-v2 = <&gpu_opp_table>;
			power-domains = <&spm MT6789_POWER_DOMAIN_MFG2>,
					<&spm MT6789_POWER_DOMAIN_MFG3>;
			power-domain-names = "core0", "core1";
			#cooling-cells = <2>;
			status = "disabled";
		};

		mfgcfg: clock-controller@13fbf000 {
			compatible = "mediatek,mt6789-mfgcfg", "syscon";
			reg = <0 0x13fbf000 0 0x1000>;
			#clock-cells = <1>;
		};
	};
};
""")
commit("arm64: dts: mediatek: mt6789: Add GPU",
       "Add the Mali-G57 MC2 GPU, its clock controller and its operating points.\n"
       "The GPU is disabled by default: boards have to provide its supply.")

# ------------------------------------------------------------ 3: DC-1
VGPU_END = """				regulator-allowed-modes = <MT6397_BUCK_MODE_AUTO
							   MT6397_BUCK_MODE_FORCE_PWM>;

			};
"""
s = open(DC1).read()
i = s.index("mt6366_vgpu_reg: vgpu {")
j = s.index(VGPU_END, i)
s = s[:j] + """				regulator-allowed-modes = <MT6397_BUCK_MODE_AUTO
							   MT6397_BUCK_MODE_FORCE_PWM>;
				regulator-coupled-with = <&mt6366_vsram_gpu_reg>;
				regulator-coupled-max-spread = <100000>;
			};
""" + s[j + len(VGPU_END):]
open(DC1, "w").write(s)
edit(DC1, """				regulator-enable-ramp-delay = <240>;

			};
""", """				regulator-enable-ramp-delay = <240>;
				regulator-coupled-with = <&mt6366_vgpu_reg>;
				regulator-coupled-max-spread = <100000>;
			};
""")
edit(DC1, "&keypad {\n", """&gpu {
	mali-supply = <&mt6366_vgpu_reg>;
	status = "okay";
};

&keypad {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Enable the GPU",
       "The GPU runs from the MT6366 VGPU buck, and its SRAM from VSRAM_GPU,\n"
       "which must track it within 100 mV. Couple the two rails and enable\n"
       "the GPU.")

# ------------------------------------------------------------ 4: I2C controllers
def i2c(n, addr, dma, irq, wrap, clk):
    return f"""		i2c{n}: i2c@{addr:x} {{
			compatible = "mediatek,mt6789-i2c", "mediatek,mt8188-i2c";
			reg = <0 0x{addr:x} 0 0x1000>,
			      <0 0x{dma:x} 0 0x80>;
			interrupts = <GIC_SPI {irq} IRQ_TYPE_LEVEL_HIGH 0>;
			clock-div = <1>;
			clocks = <&imp_iic_wrap_{wrap} {clk}>,
				 <&infracfg_ao CLK_IFRAO_AP_DMA>;
			clock-names = "main", "dma";
			#address-cells = <1>;
			#size-cells = <0>;
			status = "disabled";
		}};

"""


def wrap(name, addr):
    return f"""		imp_iic_wrap_{name}: clock-controller@{addr:x} {{
			compatible = "mediatek,mt6789-imp-iic-wrap-{name}", "syscon";
			reg = <0 0x{addr:x} 0 0x1000>;
			#clock-cells = <1>;
		}};

"""


edit(SOC, "\t\tmmc0: mmc@11230000 {\n",
     i2c(3, 0x11015000, 0x10217280, 147, "c", "CLK_IMP_IIC_WRAP_C_I2C3")
     + i2c(5, 0x11017000, 0x10217400, 149, "c", "CLK_IMP_IIC_WRAP_C_I2C5")
     + i2c(6, 0x1101a000, 0x10217480, 150, "c", "CLK_IMP_IIC_WRAP_C_I2C6")
     + wrap("c", 0x1101b000)
     + "\t\tmmc0: mmc@11230000 {\n")
edit(SOC, "\t\tufsphy: ufs-phy@11fa0000 {\n",
     i2c(0, 0x11e00000, 0x10217080, 144, "w", "CLK_IMP_IIC_WRAP_W_I2C0")
     + i2c(1, 0x11e01000, 0x10217100, 145, "w", "CLK_IMP_IIC_WRAP_W_I2C1")
     + wrap("w", 0x11e02000)
     + i2c(2, 0x11eb0000, 0x10217180, 146, "en", "CLK_IMP_IIC_WRAP_EN_I2C2")
     + i2c(4, 0x11eb1000, 0x10217300, 148, "en", "CLK_IMP_IIC_WRAP_EN_I2C4")
     + i2c(8, 0x11eb2000, 0x10217600, 152, "en", "CLK_IMP_IIC_WRAP_EN_I2C8")
     + i2c(9, 0x11eb3000, 0x10217700, 153, "en", "CLK_IMP_IIC_WRAP_EN_I2C9")
     + wrap("en", 0x11eb4000)
     + i2c(7, 0x11f00000, 0x10217500, 151, "n", "CLK_IMP_IIC_WRAP_N_I2C7")
     + wrap("n", 0x11f01000)
     + "\t\tufsphy: ufs-phy@11fa0000 {\n")
commit("arm64: dts: mediatek: mt6789: Add I2C controllers",
       "Add the ten I2C controllers and the four I2C wrapper clock controllers\n"
       "that gate them. Each controller has its own AP DMA channel.")

# ------------------------------------------------------------ 5: DC-1 touch + accelerometer
edit(DC1, """		vin-supply = <&mt6366_vsim2_reg>;
	};
};
""", """		vin-supply = <&mt6366_vsim2_reg>;
	};

	/* Touch controller supply; the controller binding has no supply */
	reg_vctp_3v3: regulator-vctp-3v3 {
		compatible = "regulator-fixed";
		regulator-name = "vctp-3v3";
		regulator-min-microvolt = <3300000>;
		regulator-max-microvolt = <3300000>;
		gpio = <&pio 154 GPIO_ACTIVE_HIGH>;
		enable-active-high;
		regulator-always-on;
		regulator-boot-on;
	};

	reg_wacom_1v8: regulator-wacom-1v8 {
		compatible = "regulator-fixed";
		regulator-name = "wacom-1v8";
		regulator-min-microvolt = <1800000>;
		regulator-max-microvolt = <1800000>;
		gpio = <&pio 150 GPIO_ACTIVE_HIGH>;
		enable-active-high;
	};

	reg_wacom_3v3: regulator-wacom-3v3 {
		compatible = "regulator-fixed";
		regulator-name = "wacom-3v3";
		regulator-min-microvolt = <3300000>;
		regulator-max-microvolt = <3300000>;
		gpio = <&pio 41 GPIO_ACTIVE_HIGH>;
		enable-active-high;
		startup-delay-us = <3000>;
	};
};

&i2c0 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c0_pins>;
	clock-frequency = <400000>;
	status = "okay";

	touchscreen@41 {
		compatible = "ilitek,ili2910";
		reg = <0x41>;
		interrupts-extended = <&pio 12 IRQ_TYPE_EDGE_FALLING>;
		reset-gpios = <&pio 40 GPIO_ACTIVE_LOW>;
		touchscreen-inverted-x;
		touchscreen-inverted-y;
	};
};

&i2c6 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c6_pins>;
	clock-frequency = <400000>;
	status = "okay";

	accelerometer@4c {
		compatible = "mcube,mc3416";
		reg = <0x4c>;
		mount-matrix = "0", "-1", "0",
			       "-1", "0", "0",
			       "0", "0", "-1";
	};
};

&i2c9 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c9_pins>;
	clock-frequency = <400000>;
	status = "okay";

	digitizer@9 {
		compatible = "hid-over-i2c";
		reg = <0x09>;
		hid-descr-addr = <0x0001>;
		interrupts-extended = <&pio 9 IRQ_TYPE_LEVEL_LOW>;
		pinctrl-names = "default";
		pinctrl-0 = <&pen_irq_pins>;
		reset-gpios = <&pio 88 GPIO_ACTIVE_LOW>;
		post-reset-deassert-delay-ms = <100>;
		vdd-supply = <&reg_wacom_3v3>;
		vddl-supply = <&reg_wacom_1v8>;
		touchscreen-inverted-x;
		touchscreen-inverted-y;
	};
};
""")
edit(DC1, "\tkeypad_pins: keypad-pins {\n", """	i2c0_pins: i2c0-pins {
		pins-bus {
			pinmux = <PINMUX_GPIO130__FUNC_SCL0>,
				 <PINMUX_GPIO131__FUNC_SDA0>;
			bias-pull-up;
			input-enable;
		};
	};

	i2c6_pins: i2c6-pins {
		pins-bus {
			pinmux = <PINMUX_GPIO142__FUNC_SCL6>,
				 <PINMUX_GPIO143__FUNC_SDA6>;
			bias-pull-up;
			input-enable;
		};
	};

	i2c9_pins: i2c9-pins {
		pins-bus {
			pinmux = <PINMUX_GPIO148__FUNC_SCL9>,
				 <PINMUX_GPIO149__FUNC_SDA9>;
			bias-pull-up;
			input-enable;
		};
	};

	keypad_pins: keypad-pins {
""")
edit(DC1, "\twlan_rst_pins: wlan-rst-pins {\n", """	pen_irq_pins: pen-irq-pins {
		pins-irq {
			pinmux = <PINMUX_GPIO9__FUNC_GPIO9>;
			input-enable;
			bias-disable;
		};
	};

	wlan_rst_pins: wlan-rst-pins {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add touchscreen, pen and accelerometer",
       "Add the Ilitek ILI2910 touch controller on I2C0 with its always-on\n"
       "3.3 V supply, the Wacom EMR pen digitizer on I2C9 (HID over I2C, with\n"
       "its own 1.8 V and 3.3 V switches and a reset line), and the mCube\n"
       "MC3416 accelerometer on I2C6.\n\n"
       "The panel is mounted upside down, and both digitizers report with\n"
       "their origin at the opposite corner from the panel's first pixel.\n"
       "Invert both axes so that touch and pen coordinates follow the panel's\n"
       "scanout, as the panel rotation property expects.")

# ------------------------------------------------------------ 7: DC-1 frontlights
def frontlight(bus, gpio, colour, scl, sda):
    return f"""&i2c{bus} {{
	pinctrl-names = "default";
	pinctrl-0 = <&i2c{bus}_pins>;
	clock-frequency = <100000>;
	status = "okay";

	frontlight_{colour}: backlight@3c {{
		compatible = "richtek,rt4539";
		reg = <0x3c>;
		enable-gpios = <&pio {gpio} GPIO_ACTIVE_HIGH>;
		label = "frontlight-{colour}";
		led-sources = <0 1 3>;
		led-max-microamp = <16160>;
	}};
}};

"""


def i2c_pins(bus, scl, sda):
    return f"""	i2c{bus}_pins: i2c{bus}-pins {{
		pins-bus {{
			pinmux = <PINMUX_GPIO{scl}__FUNC_SCL{bus}>,
				 <PINMUX_GPIO{sda}__FUNC_SDA{bus}>;
			bias-pull-up;
			input-enable;
		}};
	}};

"""


edit(DC1, """	compatible = "daylight,dc-1", "mediatek,mt8781", "mediatek,mt6789";
""", """	compatible = "daylight,dc-1", "mediatek,mt8781", "mediatek,mt6789";

	aliases {
		i2c0 = &i2c0;
		i2c2 = &i2c2;
		i2c5 = &i2c5;
		i2c6 = &i2c6;
		i2c9 = &i2c9;
	};
""")
edit(DC1, "&i2c6 {\n", frontlight(2, 99, "amber", 134, 135) + frontlight(5, 98, "white", 140, 141) + "&i2c6 {\n")
edit(DC1, "\ti2c6_pins: i2c6-pins {\n", i2c_pins(2, 134, 135) + i2c_pins(5, 140, 141) + "\ti2c6_pins: i2c6-pins {\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add front lights",
       "The reflective panel is lit by two RT4539 LED drivers: white LEDs on\n"
       "I2C5 and amber LEDs on I2C2, each driving three strings at 16.16 mA\n"
       "full scale, the values the stock firmware programs.\n\n"
       "Add aliases for the I2C buses in use so that their numbers match the\n"
       "controllers.")

# ------------------------------------------------------------ 8: display nodes (12)
edit(SOC, """				power-domain@MT6789_POWER_DOMAIN_AUDIO {
""", """				power-domain@MT6789_POWER_DOMAIN_DISP {
					reg = <MT6789_POWER_DOMAIN_DISP>;
					clocks = <&topckgen CLK_TOP_DISP_SEL>,
						 <&topckgen CLK_TOP_MDP_SEL>,
						 <&mmsys CLK_MM_SMI_INFRA>,
						 <&mmsys CLK_MM_SMI_COMMON>,
						 <&mmsys CLK_MM_SMI_GALS>,
						 <&mmsys CLK_MM_SMI_IOMMU>,
						 <&mdpsys CLK_MDP_SMI0>;
					clock-names = "disp", "mdp",
						      "subsys-smi-infra",
						      "subsys-smi-common",
						      "subsys-smi-gals",
						      "subsys-smi-iommu",
						      "subsys-mdp-smi";
					#power-domain-cells = <0>;
				};

				power-domain@MT6789_POWER_DOMAIN_AUDIO {
""")
edit(SOC, "\t\tufsphy: ufs-phy@11fa0000 {\n", """		mipi_tx0: dsi-phy@11f60000 {
			compatible = "mediatek,mt6789-mipi-tx", "mediatek,mt8183-mipi-tx";
			reg = <0 0x11f60000 0 0x1000>;
			clocks = <&clk26m>;
			clock-output-names = "mipi_tx0_pll";
			#clock-cells = <0>;
			#phy-cells = <0>;
			status = "disabled";
		};

		ufsphy: ufs-phy@11fa0000 {
""")
s = open(SOC).read()
tail = "\t};\n};\n"
assert s.endswith(tail)
s = s[:-len(tail)] + """
		mmsys: syscon@14000000 {
			compatible = "mediatek,mt6789-mmsys", "syscon";
			reg = <0 0x14000000 0 0x1000>;
			#clock-cells = <1>;
		};

		dsi0: dsi@14013000 {
			compatible = "mediatek,mt6789-dsi";
			reg = <0 0x14013000 0 0x1000>;
			interrupts = <GIC_SPI 301 IRQ_TYPE_LEVEL_HIGH 0>;
			clocks = <&mmsys CLK_MM_DSI0>,
				 <&mmsys CLK_MM_DSI0_DSI_CK_DOMAIN>,
				 <&mipi_tx0>;
			clock-names = "engine", "digital", "hs";
			phys = <&mipi_tx0>;
			phy-names = "dphy";
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
			#address-cells = <1>;
			#size-cells = <0>;
			status = "disabled";

			ports {
				#address-cells = <1>;
				#size-cells = <0>;

				port@0 {
					reg = <0>;
				};

				port@1 {
					reg = <1>;

					dsi0_out: endpoint { };
				};
			};
		};

		mdpsys: clock-controller@1f000000 {
			compatible = "mediatek,mt6789-mdpsys", "syscon";
			reg = <0 0x1f000000 0 0x1000>;
			#clock-cells = <1>;
		};
""" + tail
open(SOC, "w").write(s)
commit("arm64: dts: mediatek: mt6789: Add display power domain, mmsys and DSI",
       "Add the multimedia clock controllers (mmsys, mdpsys), the display power\n"
       "domain that depends on them, and the DSI host with its MIPI D-PHY.")

# ------------------------------------------------------------ 9: DC-1 panel (12)
edit(DC1, """			format = "a8r8g8b8";
		};
""", """			format = "a8r8g8b8";
			panel = <&panel>;
		};
""")
edit(DC1, """		label = "frontlight-amber";
		led-sources = <0 1 3>;
		led-max-microamp = <16160>;
	};
};
""", """		label = "frontlight-amber";
		led-sources = <0 1 3>;
		led-max-microamp = <16160>;
	};

	regulator@3e {
		compatible = "ti,tps65132";
		reg = <0x3e>;

		reg_panel_avdd: outp {
			regulator-name = "panel_avdd";
			regulator-min-microvolt = <5400000>;
			regulator-max-microvolt = <5400000>;
			regulator-boot-on;
			enable-gpios = <&pio 39 GPIO_ACTIVE_HIGH>;
		};

		reg_panel_avee: outn {
			regulator-name = "panel_avee";
			regulator-min-microvolt = <5400000>;
			regulator-max-microvolt = <5400000>;
			regulator-boot-on;
			enable-gpios = <&pio 38 GPIO_ACTIVE_HIGH>;
		};
	};
};
""")
edit(DC1, "&i2c5 {\n", """&dsi0 {
	panel: panel@0 {
		compatible = "daylight,dc-1-sharp-nt36523n", "novatek,nt36523n";
		reg = <0>;
		reset-gpios = <&pio 85 GPIO_ACTIVE_LOW>;
		vddio-supply = <&mt6366_vrf18_reg>;
		avdd-supply = <&reg_panel_avdd>;
		avee-supply = <&reg_panel_avee>;
		backlight = <&frontlight_white>;
		rotation = <180>;
		width-mm = <160>;
		height-mm = <213>;

		port {
			panel_in: endpoint {
				remote-endpoint = <&dsi0_out>;
			};
		};
	};
};

&dsi0_out {
	remote-endpoint = <&panel_in>;
};

&i2c5 {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Describe the display panel",
       "The panel is a 10.5-inch 1200x1600 Sharp panel with an NT36523N\n"
       "controller on DSI0. A TPS65132 on I2C2 supplies its analog rails\n"
       "(+/-5.4 V, as the boot loader leaves them).\n\n"
       "The panel is mounted upside down: its first scanned-out line is at the\n"
       "bottom of the glass. Describe that, and point the boot framebuffer at\n"
       "the panel so that the console and desktop learn the rotation and the\n"
       "physical size before the DSI driver takes over.\n\n"
       "The white front light is the panel's backlight; the amber one only\n"
       "tints it and is left to userspace.")

# ------------------------------------------------------------ 10: SMI + IOMMU (11)
edit(SOC, "#include <dt-bindings/interrupt-controller/irq.h>\n",
     "#include <dt-bindings/interrupt-controller/irq.h>\n"
     "#include <dt-bindings/memory/mediatek,mt6789-memory-port.h>\n")
edit(SOC, "\t\tdsi0: dsi@14013000 {\n", """		smi_common: smi@14002000 {
			compatible = "mediatek,mt6789-smi-common";
			reg = <0 0x14002000 0 0x1000>;
			clocks = <&mmsys CLK_MM_SMI_COMMON>, <&mmsys CLK_MM_SMI_COMMON>,
				 <&mmsys CLK_MM_SMI_GALS>, <&mmsys CLK_MM_SMI_GALS>;
			clock-names = "apb", "smi", "gals0", "gals1";
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
		};

		larb0: smi@14003000 {
			compatible = "mediatek,mt6789-smi-larb";
			reg = <0 0x14003000 0 0x1000>;
			clocks = <&mmsys CLK_MM_SMI_COMMON>, <&mmsys CLK_MM_SMI_COMMON>;
			clock-names = "apb", "smi";
			mediatek,larb-id = <0>;
			mediatek,smi = <&smi_common>;
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
		};

		larb1: smi@14004000 {
			compatible = "mediatek,mt6789-smi-larb";
			reg = <0 0x14004000 0 0x1000>;
			clocks = <&mmsys CLK_MM_SMI_COMMON>, <&mmsys CLK_MM_SMI_COMMON>;
			clock-names = "apb", "smi";
			mediatek,larb-id = <1>;
			mediatek,smi = <&smi_common>;
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
		};

		dsi0: dsi@14013000 {
""")
edit(SOC, "\t\tmdpsys: clock-controller@1f000000 {\n", """		iommu_mm: iommu@14016000 {
			compatible = "mediatek,mt6789-iommu-mm";
			reg = <0 0x14016000 0 0x1000>;
			interrupts = <GIC_SPI 303 IRQ_TYPE_LEVEL_HIGH 0>;
			clocks = <&mmsys CLK_MM_SMI_IOMMU>;
			clock-names = "bclk";
			mediatek,larbs = <&larb0>, <&larb1>;
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
			#iommu-cells = <1>;
		};

		mdpsys: clock-controller@1f000000 {
""")
commit("arm64: dts: mediatek: mt6789: Add the display SMI and IOMMU",
       "Add the SMI common, the two display local arbiters and the multimedia\n"
       "IOMMU in front of them.")

# ------------------------------------------------------------ 11: DC-1 boot framebuffer resources (12)
edit(DC1, """			format = "a8r8g8b8";
			panel = <&panel>;
""", """			format = "a8r8g8b8";
			panel = <&panel>;
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
			clocks = <&topckgen CLK_TOP_DISP_SEL>,
				 <&mmsys CLK_MM_DISP_MUTEX0>,
				 <&mmsys CLK_MM_APB_BUS>,
				 <&mmsys CLK_MM_DISP_OVL0>,
				 <&mmsys CLK_MM_DISP_OVL0_2L>,
				 <&mmsys CLK_MM_DISP_RDMA0>,
				 <&mmsys CLK_MM_DISP_COLOR0>,
				 <&mmsys CLK_MM_DISP_CCORR0>,
				 <&mmsys CLK_MM_DISP_AAL0>,
				 <&mmsys CLK_MM_DISP_GAMMA0>,
				 <&mmsys CLK_MM_DISP_POSTMASK0>,
				 <&mmsys CLK_MM_DISP_DITHER0>,
				 <&mmsys CLK_MM_DISP_DSC_WRAP0>,
				 <&mmsys CLK_MM_DSI0>,
				 <&mmsys CLK_MM_DSI0_DSI_CK_DOMAIN>,
				 <&mmsys CLK_MM_SMI_INFRA>,
				 <&mmsys CLK_MM_SMI_COMMON>,
				 <&mmsys CLK_MM_SMI_GALS>,
				 <&mmsys CLK_MM_DISP_26M>;
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot display powered",
       "The boot loader leaves the display pipeline scanning out the boot\n"
       "framebuffer. List the power domain and clocks that pipeline runs on, so\n"
       "that they stay on until the display driver takes over.")

# ------------------------------------------------------------ 12: display pipeline (12)
def comp(label, name, addr, compat, irq, clk, extra=""):
    # keep lines within 100 columns: wrap a long compatible list after the
    # first string, aligned under it (tabs count 8)
    if 3 * 8 + len(f"compatible = {compat};") > 100:
        first, rest = compat.split(", ", 1)
        compat = f"{first},\n\t\t\t\t     {rest}"
    return f"""		{label}: {name}@{addr:x} {{
			compatible = {compat};
			reg = <0 {addr:#x} 0 0x1000>;
			interrupts = <GIC_SPI {irq} IRQ_TYPE_LEVEL_HIGH 0>;
			clocks = <&mmsys {clk}>;
			power-domains = <&spm MT6789_POWER_DOMAIN_DISP>;
{extra}		}};

"""


PIPE_A = (
    comp("mutex", "mutex", 0x14001000, '"mediatek,mt6789-disp-mutex"', 285, "CLK_MM_DISP_MUTEX0")
)
PIPE_B = (
    comp("ovl0", "ovl", 0x14005000,
         '"mediatek,mt6789-disp-ovl", "mediatek,mt8192-disp-ovl"', 287, "CLK_MM_DISP_OVL0",
         "\t\t\tiommus = <&iommu_mm M4U_PORT_L0_OVL_RDMA0>;\n")
    + comp("ovl_2l0", "ovl", 0x14006000,
           '"mediatek,mt6789-disp-ovl-2l", "mediatek,mt8192-disp-ovl-2l"', 288,
           "CLK_MM_DISP_OVL0_2L",
           "\t\t\tiommus = <&iommu_mm M4U_PORT_L1_OVL_2L_RDMA0>;\n")
    + comp("rdma0", "rdma", 0x14007000,
           '"mediatek,mt6789-disp-rdma", "mediatek,mt8183-disp-rdma"', 289, "CLK_MM_DISP_RDMA0",
           "\t\t\tiommus = <&iommu_mm M4U_PORT_L1_DISP_RDMA0>;\n")
    + comp("color0", "color", 0x14009000,
           '"mediatek,mt6789-disp-color", "mediatek,mt8173-disp-color"', 291, "CLK_MM_DISP_COLOR0")
    + comp("ccorr0", "ccorr", 0x1400b000,
           '"mediatek,mt6789-disp-ccorr", "mediatek,mt8192-disp-ccorr"', 292, "CLK_MM_DISP_CCORR0")
    + comp("aal0", "aal", 0x1400c000,
           '"mediatek,mt6789-disp-aal", "mediatek,mt8183-disp-aal"', 294, "CLK_MM_DISP_AAL0")
    + comp("gamma0", "gamma", 0x1400d000,
           '"mediatek,mt6789-disp-gamma", "mediatek,mt8195-disp-gamma"', 295, "CLK_MM_DISP_GAMMA0")
    + comp("postmask0", "postmask", 0x1400e000,
           '"mediatek,mt6789-disp-postmask", "mediatek,mt8192-disp-postmask"', 296,
           "CLK_MM_DISP_POSTMASK0")
    + comp("dither0", "dither", 0x1400f000,
           '"mediatek,mt6789-disp-dither", "mediatek,mt8183-disp-dither"', 297,
           "CLK_MM_DISP_DITHER0")
    + comp("dsc0", "dsc", 0x14012000, '"mediatek,mt6789-disp-dsc"', 300, "CLK_MM_DISP_DSC_WRAP0",
           """
			ports {
				#address-cells = <1>;
				#size-cells = <0>;

				port@0 {
					reg = <0>;
				};

				port@1 {
					reg = <1>;

					dsc0_out: endpoint {
						remote-endpoint = <&dsi0_in>;
					};
				};
			};
""")
)
edit(SOC, "\t\tsmi_common: smi@14002000 {\n", PIPE_A + "\t\tsmi_common: smi@14002000 {\n")
edit(SOC, "\t\tdsi0: dsi@14013000 {\n", PIPE_B + "\t\tdsi0: dsi@14013000 {\n")
edit(SOC, """				port@0 {
					reg = <0>;
				};

				port@1 {
					reg = <1>;

					dsi0_out: endpoint { };""", """				port@0 {
					reg = <0>;

					dsi0_in: endpoint {
						remote-endpoint = <&dsc0_out>;
					};
				};

				port@1 {
					reg = <1>;

					dsi0_out: endpoint { };""")
commit("arm64: dts: mediatek: mt6789: Add the display pipeline",
       "Add the display mutex and the DDP components of the main display path:\n"
       "OVL0 (and OVL0_2L), RDMA0, COLOR0, CCORR0, AAL0, GAMMA0, POSTMASK0,\n"
       "DITHER0 and the DSC encoder, which feed DSI0. The DMA engines go\n"
       "through the multimedia IOMMU.")

# ------------------------------------------------------------ 14: keep the splash mapped (11/12)
edit(DC1, """		fb_mem: framebuffer@fe8c1000 {
			reg = <0x0 0xfe8c1000 0x0 0x173e000>;
			no-map;
		};""", """		/*
		 * LK's two scanout buffers, identity-mapped for the overlay
		 * engines; they stay inside the 0-0xff7fffff display IOVA window.
		 */
		fb_mem: framebuffer@fe8c1000 {
			reg = <0x0 0xfe8c1000 0x0 0xed8000>;
			iommu-addresses = <&ovl0 0x0 0xfe8c1000 0x0 0xed8000>,
					  <&ovl_2l0 0x0 0xfe8c1000 0x0 0xed8000>;
			no-map;
		};

		/* The rest of LK's framebuffer area */
		framebuffer@ff799000 {
			reg = <0x0 0xff799000 0x0 0x866000>;
			no-map;
		};""")
edit(DC1, "&pio {\n", """&ovl0 {
	memory-region = <&fb_mem>;
};

&ovl_2l0 {
	memory-region = <&fb_mem>;
};

&pio {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot splash mapped",
       "The boot loader leaves OVL0 or OVL0_2L scanning out its splash buffer by\n"
       "physical address. Identity-map that buffer for both engines, so that\n"
       "switching their ports to IOMMU translation does not make them fault\n"
       "before the display driver reprograms them.")

# ------------------------------------------------------------ 13: DC-1 display on (12), after the splash buffer is mapped
edit(DC1, "&dsi0 {\n\tpanel: panel@0 {\n", "&dsi0 {\n\tstatus = \"okay\";\n\n\tpanel: panel@0 {\n")
edit(DC1, "&dsi0_out {\n\tremote-endpoint = <&panel_in>;\n};\n",
     "&dsi0_out {\n\tremote-endpoint = <&panel_in>;\n};\n\n&mipi_tx0 {\n\tstatus = \"okay\";\n};\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Enable the display",
       "Enable the DSI host and its D-PHY.")



# ------------------------------------------------------------ CPU DVFS (goes with 10)
# The MCUPM owns the CPU rails; Linux only selects performance states.

soc = open(SOC).read()
for n in range(8):
    dom = 0 if n < 6 else 1
    soc, k = re.subn(rf"(\t\tcpu{n}: cpu@[0-9a-f]+ \{{\n(?:\t\t\t.*\n)*?\t\t\tcapacity-dmips-mhz = <\d+>;\n)",
                     rf"\1\t\t\tperformance-domains = <&performance {dom}>;\n", soc)
    assert k == 1, n
    soc, k = re.subn(rf"(\t\tcpu{n}: cpu@[0-9a-f]+ \{{\n(?:\t\t\t.*\n)*?\t\t\tnext-level-cache = <&l2_\d>;\n)",
                     r"\1\t\t\t#cooling-cells = <2>;\n", soc)
    assert k == 1, n
open(SOC, "w").write(soc)
edit(SOC, "\t\tgic: interrupt-controller@c000000 {\n", """\t\tperformance: performance-controller@11bc10 {
			compatible = "mediatek,mt6789-cpufreq-hw";
			reg = <0 0x0011bc10 0 0x120>, <0 0x0011bd30 0 0x120>;
			#performance-domain-cells = <1>;
		};

		gic: interrupt-controller@c000000 {
""")
commit("arm64: dts: mediatek: mt6789: Add CPU frequency scaling",
       "Add the CPUFREQ HW engine with its two performance domains (CPU0-5 and\n"
       "CPU6-7) and make the CPUs cooling devices.")

# ------------------------------------------------------------ LVTS (goes with 10)
edit(SOC, "#include <dt-bindings/reset/mediatek,mt6789-resets.h>\n",
     "#include <dt-bindings/reset/mediatek,mt6789-resets.h>\n"
     "#include <dt-bindings/thermal/mediatek,lvts-thermal.h>\n"
     "#include <dt-bindings/thermal/thermal.h>\n")
edit(SOC, "\t\ti2c3: i2c@11015000 {\n", """\t\tlvts: thermal-sensor@1100b000 {
			compatible = "mediatek,mt6789-lvts";
			reg = <0 0x1100b000 0 0x1000>;
			interrupts = <GIC_SPI 201 IRQ_TYPE_LEVEL_HIGH 0>;
			clocks = <&infracfg_ao CLK_IFRAO_THERM>;
			resets = <&infracfg_ao MT6789_INFRA_RST0_LVTS_AP_SWRST>;
			nvmem-cells = <&lvts_efuse_data>;
			nvmem-cell-names = "lvts-calib-data-1";
			#thermal-sensor-cells = <1>;
		};

		i2c3: i2c@11015000 {
""")
edit(SOC, """			reg = <0 0x11c10000 0 0x1000>;
			#address-cells = <1>;
			#size-cells = <1>;
		};
""", """			reg = <0 0x11c10000 0 0x1000>;
			#address-cells = <1>;
			#size-cells = <1>;

			lvts_efuse_data: lvts-calib@1a4 {
				reg = <0x1a4 0x30>;
			};
		};
""")

CPUS0 = [f"&cpu{i}" for i in range(6)]
CPUS1 = ["&cpu6", "&cpu7"]


def zone(name, sensor, cooling=None):
    label = name.replace("-", "_")
    out = f"""
		{name}-thermal {{
			polling-delay = <1000>;
			polling-delay-passive = <100>;
			thermal-sensors = <&lvts {sensor}>;

			trips {{
"""
    if cooling:
        out += f"""				{label}_alert: trip-alert {{
					temperature = <85000>;
					hysteresis = <2000>;
					type = "passive";
				}};

"""
    out += f"""				{label}_crit: trip-crit {{
					temperature = <113500>;
					hysteresis = <0>;
					type = "critical";
				}};
			}};
"""
    if cooling:
        devs = (",\n" + "\t" * 7 + " ").join(f"<{d} THERMAL_NO_LIMIT THERMAL_NO_LIMIT>" for d in cooling)
        out += f"""
			cooling-maps {{
				map0 {{
					trip = <&{label}_alert>;
					cooling-device = {devs};
				}};
			}};
"""
    return out + "\t\t};\n"


zones = "".join(
    [zone(f"cpu-little{i}", f"MT6789_LITTLE_CPU{i}", CPUS0) for i in range(4)] +
    [zone(f"cpu-big{i}", f"MT6789_BIG_CPU{i}", CPUS1) for i in range(4)] +
    [zone("gpu", "MT6789_GPU", ["&gpu"])] +
    [zone(f"soc{i}", f"MT6789_SOC{i}") for i in range(1, 5)])
s = open(SOC).read()
assert s.endswith("\t};\n};\n")
s = s[:-len("};\n")] + "\n\tthermal-zones {" + zones.rstrip("\n").replace("\n\t\t", "\n\t\t", 1) + "\n\t};\n};\n"
s = s.replace("\tthermal-zones {\n\n\t\t", "\tthermal-zones {\n\t\t")
open(SOC, "w").write(s)
commit("arm64: dts: mediatek: mt6789: Add LVTS thermal sensors and zones",
       "Add the LVTS controller with its efuse calibration cell and a thermal\n"
       "zone per sensor. The CPU and GPU zones throttle their unit from\n"
       "85 degrees C; every zone shuts the system down at 113.5 degrees C.")

# ------------------------------------------------------------ CPU supplies (series 10)
# mediatek-cpufreq-hw waits for every CPU's supply before probing, so that the
# rails the firmware scales are registered first. As on stock (cpufreq-hybrid:
# proc1/proc3 = VPROC11, proc2 = VPROC12), and measured on the DC-1: loading
# the big cores raises VPROC12 594 -> 750 mV, the little cores VPROC11
# 700 -> 794 mV (2026-11-18).
edit(DC1, "&dsi0 {\n", "".join(f"""&cpu{n} {{
	cpu-supply = <&mt6366_vproc1{1 if n < 6 else 2}_reg>;
}};

""" for n in range(8)) + "&dsi0 {\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Describe the CPU supplies",
       "The little cores and the CPU interconnect run from the MT6366 VPROC11\n"
       "buck, the big cores from VPROC12; the firmware's DVFS scales both.\n"
       "Describe them, so that mediatek-cpufreq-hw finds the supplies it waits\n"
       "for instead of falling back to dummy regulators.")


# ------------------------------------------------------------ lid switch + board RTC (series 07)
edit(DC1, "\tmemory@40000000 {\n", """\tgpio-keys {
		compatible = "gpio-keys";

		switch-lid {
			label = "Lid";
			gpios = <&pio 1 GPIO_ACTIVE_LOW>;
			linux,input-type = <EV_SW>;
			linux,code = <SW_LID>;
			wakeup-source;
		};
	};

	memory@40000000 {
""")
edit(DC1, "\t\ti2c6 = &i2c6;\n\t\ti2c9 = &i2c9;\n", "\t\ti2c6 = &i2c6;\n\t\ti2c8 = &i2c8;\n\t\ti2c9 = &i2c9;\n\t\trtc0 = &mt6358_rtc;\n\t\trtc1 = &board_rtc;\n")
edit(DC1, "&i2c9 {\n", """&i2c8 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c8_pins>;
	clock-frequency = <100000>;
	status = "okay";

	/*
	 * The alarm output (GPIO14) is not described: on this board it stays
	 * asserted with no alarm pending.
	 */
	board_rtc: rtc@30 {
		compatible = "sii,s35390a";
		reg = <0x30>;
	};
};

&i2c9 {
""")
edit(DC1, "\ti2c9_pins: i2c9-pins {\n", """\ti2c8_pins: i2c8-pins {
		pins-bus {
			pinmux = <PINMUX_GPIO146__FUNC_SCL8>,
				 <PINMUX_GPIO147__FUNC_SDA8>;
			bias-pull-up;
			input-enable;
		};
	};

	i2c9_pins: i2c9-pins {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the lid switch and board RTC",
       "The stock device tree has the cover's hall sensor on GPIO1. Describe\n"
       "it as a lid switch that can wake the system, active low: the line\n"
       "idles high with the cover open. A closed cover could not be tested\n"
       "without the DC-1's own cover (a plain magnet does not trigger it).\n\n"
       "Also add the Seiko S-35390A real-time clock on I2C8, without its alarm\n"
       "interrupt, which stays asserted on this board. Keep the PMIC RTC as\n"
       "rtc0, as before, whichever probes first.")


# ------------------------------------------------------------ audio (series 17)
edit(SOC, "\t\tmmc0: mmc@11230000 {\n", """\t\tafe: audio-controller@11210000 {
			compatible = "mediatek,mt6789-sound";
			reg = <0 0x11210000 0 0x2000>;
			interrupts = <GIC_SPI 234 IRQ_TYPE_LEVEL_HIGH 0>;
			mediatek,apmixedsys = <&apmixedsys>;
			mediatek,infracfg = <&infracfg_ao>;
			mediatek,topckgen = <&topckgen>;
			power-domains = <&spm MT6789_POWER_DOMAIN_AUDIO>;
			clocks = <&infracfg_ao CLK_IFRAO_AUDIO>,
				 <&infracfg_ao CLK_IFRAO_AUDIO_26M_BCLK>,
				 <&topckgen CLK_TOP_AUDIO_SEL>,
				 <&topckgen CLK_TOP_AUD_INTBUS_SEL>,
				 <&topckgen CLK_TOP_MAINPLL_D4_D4>,
				 <&topckgen CLK_TOP_AUD_1_SEL>,
				 <&apmixedsys CLK_APMIXED_APLL1>,
				 <&topckgen CLK_TOP_AUD_2_SEL>,
				 <&apmixedsys CLK_APMIXED_APLL2>,
				 <&topckgen CLK_TOP_AUD_ENGEN1_SEL>,
				 <&topckgen CLK_TOP_APLL1_D8>,
				 <&topckgen CLK_TOP_AUD_ENGEN2_SEL>,
				 <&topckgen CLK_TOP_APLL2_D8>,
				 <&topckgen CLK_TOP_APLL_I2S0_MCK_SEL>,
				 <&topckgen CLK_TOP_APLL_I2S1_MCK_SEL>,
				 <&topckgen CLK_TOP_APLL_I2S2_MCK_SEL>,
				 <&topckgen CLK_TOP_APLL_I2S4_MCK_SEL>,
				 <&topckgen CLK_TOP_APLL12_CK_DIV0>,
				 <&topckgen CLK_TOP_APLL12_CK_DIV1>,
				 <&topckgen CLK_TOP_APLL12_CK_DIV2>,
				 <&topckgen CLK_TOP_APLL12_CK_DIV4>,
				 <&topckgen CLK_TOP_AUDIO_H_SEL>,
				 <&clk26m>;
			clock-names = "aud_infra_clk",
				      "mtkaif_26m_clk",
				      "top_mux_audio",
				      "top_mux_audio_int",
				      "top_mainpll_d2_d4",
				      "top_mux_aud_1",
				      "top_apll1_ck",
				      "top_mux_aud_2",
				      "top_apll2_ck",
				      "top_mux_aud_eng1",
				      "top_apll1_d8",
				      "top_mux_aud_eng2",
				      "top_apll2_d8",
				      "top_i2s0_m_sel",
				      "top_i2s1_m_sel",
				      "top_i2s2_m_sel",
				      "top_i2s4_m_sel",
				      "top_apll12_div0",
				      "top_apll12_div1",
				      "top_apll12_div2",
				      "top_apll12_div4",
				      "top_mux_audio_h",
				      "top_clk26m_clk";
			status = "disabled";
		};

		mmc0: mmc@11230000 {
""")
commit("arm64: dts: mediatek: mt6789: Add the audio front end",
       "Add the audio front end (AFE), in the AUDIO power domain. It is the\n"
       "MT8186 AFE without the TDM interface.")

# DC-1: codec in the MT6366, two RT9101 speaker amplifiers behind the codec's
# headphone buffers (enables GPIO158/159, supply VIBR at 2.8 V), the two
# microphones on the codec's DMIC inputs.
edit(DC1, "\tgpio-keys {\n", """\tspeaker_amp_a: audio-amplifier-0 {
		compatible = "simple-audio-amplifier";
		enable-gpios = <&pio 158 GPIO_ACTIVE_HIGH>;
		VCC-supply = <&mt6366_vibr_reg>;
		sound-name-prefix = "Speaker Amp A";
	};

	speaker_amp_b: audio-amplifier-1 {
		compatible = "simple-audio-amplifier";
		enable-gpios = <&pio 159 GPIO_ACTIVE_HIGH>;
		VCC-supply = <&mt6366_vibr_reg>;
		sound-name-prefix = "Speaker Amp B";
	};

	gpio-keys {
""")
s = open(DC1).read()
# the end of the root node ("/ {" ... "};"), followed by the first override
root_end = s.index("\n};\n", s.index("\n/ {\n")) + 1
assert s[root_end - 4:root_end + 5] == "\t};\n};\n\n&", repr(s[root_end - 8:root_end + 8])
s = s[:root_end - 4] + """\t};

	sound {
		compatible = "mediatek,mt6789-mt6366-sound";
		model = "mt6789-dc1";
		mediatek,platform = <&afe>;
		aux-devs = <&speaker_amp_a>, <&speaker_amp_b>;
		audio-routing = "Speakers", "Speaker Amp A OUTL",
				"Speakers", "Speaker Amp B OUTR",
				"Speaker Amp A INL", "Headphone L Ext Spk Amp",
				"Speaker Amp B INR", "Headphone R Ext Spk Amp",
				"AIN0", "Internal Mic",
				"AIN2", "Internal Mic";
		pinctrl-names = "aud_clk_mosi_off", "aud_clk_mosi_on",
				"aud_clk_miso_off", "aud_clk_miso_on",
				"aud_dat_mosi_off", "aud_dat_mosi_on",
				"aud_dat_miso_off", "aud_dat_miso_on";
		pinctrl-0 = <&aud_clk_mosi_off>;
		pinctrl-1 = <&aud_clk_mosi_on>;
		pinctrl-2 = <&aud_clk_miso_off>;
		pinctrl-3 = <&aud_clk_miso_on>;
		pinctrl-4 = <&aud_dat_mosi_off>;
		pinctrl-5 = <&aud_dat_mosi_on>;
		pinctrl-6 = <&aud_dat_miso_off>;
		pinctrl-7 = <&aud_dat_miso_on>;
	};
};

&afe {
	status = "okay";
};

&""" + s[root_end + 5:]
open(DC1, "w").write(s)


def aud_pins(label, pins_on, pins_off):
    def node(name, pins, on):
        mux = (",\n\t\t\t\t ").join(f"<PINMUX_GPIO{p}__FUNC_{f if on else 'GPIO' + str(p)}>" for p, f in pins)
        cfg = "\t\t\tinput-schmitt-enable;\n\t\t\tbias-disable;\n" if on else \
              "\t\t\tinput-enable;\n\t\t\tbias-pull-down;\n"
        return f"""\t{name}: {name.replace('_', '-')}-pins {{
		pins-mtkaif {{
			pinmux = {mux};
{cfg}\t\t}};
	}};

"""
    return node(label + "_off", pins_off, False) + node(label + "_on", pins_on, True)


pins = (aud_pins("aud_clk_miso", [(173, "AUD_CLK_MISO"), (174, "AUD_SYNC_MISO")], [(173, ""), (174, "")]) +
        aud_pins("aud_clk_mosi", [(169, "AUD_CLK_MOSI"), (170, "AUD_SYNC_MOSI")], [(169, ""), (170, "")]) +
        aud_pins("aud_dat_miso", [(175, "AUD_DAT_MISO0"), (176, "AUD_DAT_MISO1")], [(175, ""), (176, "")]) +
        aud_pins("aud_dat_mosi", [(171, "AUD_DAT_MOSI0"), (172, "AUD_DAT_MOSI1")], [(171, ""), (172, "")]))
edit(DC1, "&pio {\n", """&pio {
	/* Keep the speaker amplifiers off until their driver takes over */
	pinctrl-names = "default";
	pinctrl-0 = <&speaker_amp_pins>;

""" + pins + """	speaker_amp_pins: speaker-amp-pins {
		pins-en {
			pinmux = <PINMUX_GPIO158__FUNC_GPIO158>,
				 <PINMUX_GPIO159__FUNC_GPIO159>;
			output-low;
			bias-pull-down;
		};
	};

""")
edit(DC1, """			mt6366_vibr_reg: vibr {
				regulator-name = "vibr";
				regulator-min-microvolt = <1200000>;
				regulator-max-microvolt = <3300000>;""", """			/* Speaker amplifier supply on this board */
			mt6366_vibr_reg: vibr {
				regulator-name = "vibr";
				regulator-min-microvolt = <2800000>;
				regulator-max-microvolt = <2800000>;""")
edit(DC1, "\t\tmt6358_keys: keys {\n", """\t\taudio-codec {
			compatible = "mediatek,mt6358-sound";
			Avdd-supply = <&mt6366_vaud28_reg>;
			/* two-wire DMICs on AIN0/AIN2 */
			mediatek,dmic-mode = <0>;
		};

		mt6358_keys: keys {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Enable audio",
       "The DC-1 uses the codec of its MT6366 PMIC, connected to the AFE over\n"
       "MTKAIF. Two amplifiers behind the codec's headphone outputs drive the\n"
       "speakers; they are enabled by GPIO158 and GPIO159 and supplied by VIBR,\n"
       "which is fixed at 2.8 V on this board. The two microphones are digital\n"
       "microphones on the codec's inputs.")

# ------------------------------------------------------------ battery (series 16)
# (the PMIC AUXADC is enabled in the board DT of series 05 since 2026-11-24)

edit(DC1, "\t\ti2c6 = &i2c6;\n\t\ti2c8 = &i2c8;\n", "\t\ti2c6 = &i2c6;\n\t\ti2c7 = &i2c7;\n\t\ti2c8 = &i2c8;\n")
edit(DC1, """			mt6366_vcn33_reg: vcn33 {
				regulator-name = "vcn33";
				regulator-min-microvolt = <3300000>;
				regulator-max-microvolt = <3500000>;
				regulator-enable-ramp-delay = <270>;
			};
""", """			/*
			 * The battery fuel gauge on I2C7 does not respond unless
			 * VCN33 is on; the stock firmware keeps it on at 3.3 V.
			 */
			mt6366_vcn33_reg: vcn33 {
				regulator-name = "vcn33";
				regulator-min-microvolt = <3300000>;
				regulator-max-microvolt = <3300000>;
				regulator-enable-ramp-delay = <270>;
				regulator-always-on;
			};
""")
edit(DC1, "&i2c8 {\n", """&i2c7 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c7_pins>;
	clock-frequency = <50000>;
	status = "okay";

	fuel-gauge@55 {
		compatible = "ti,bq78z100";
		reg = <0x55>;
	};
};

&i2c8 {
""")
edit(DC1, "\ti2c8_pins: i2c8-pins {\n", """\ti2c7_pins: i2c7-pins {
		pins-bus {
			pinmux = <PINMUX_GPIO144__FUNC_SCL7>,
				 <PINMUX_GPIO145__FUNC_SDA7>;
			bias-pull-up;
			input-enable;
		};
	};

	i2c8_pins: i2c8-pins {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the battery fuel gauge",
       "The battery pack has a TI BQ78Z100 gauge, reached over I2C7 at 50 kHz,\n"
       "the bus speed the stock firmware uses.\n\n"
       "The gauge only responds while the PMIC's VCN33 regulator is on, which\n"
       "the bootloader leaves off and the stock firmware keeps on at 3.3 V.\n"
       "What the rail supplies on the board is not known, so keep it on\n"
       "rather than tie it to the gauge node.")

# ------------------------------------------------------------ MT6375 charger (series 15)
edit(DC1, "#include <dt-bindings/regulator/mediatek,mt6397-regulator.h>\n",
     "#include <dt-bindings/regulator/mediatek,mt6397-regulator.h>\n#include <dt-bindings/usb/pd.h>\n")
edit(DC1, "\tchosen {\n", """\tbattery: battery {
		compatible = "simple-battery";
		charge-full-design-microamp-hours = <8000000>;
		energy-full-design-microwatt-hours = <30800000>;
		voltage-min-design-microvolt = <3400000>;
		constant-charge-voltage-max-microvolt = <4350000>;
		constant-charge-current-max-microamp = <2000000>;
		operating-range-celsius = <0 50>;
	};

	chosen {
""")
edit(DC1, "\tfrontlight_white: backlight@3c {\n", """\tpmic@34 {
		compatible = "mediatek,mt6375";
		reg = <0x34>;
		interrupts-extended = <&pio 4 IRQ_TYPE_LEVEL_LOW>;
		interrupt-controller;
		#interrupt-cells = <1>;
		pinctrl-names = "default";
		pinctrl-0 = <&mt6375_pins>;
		wakeup-source;

		mt6375_adc: adc {
			compatible = "mediatek,mt6375-adc";
			#io-channel-cells = <1>;
		};

		mt6375_charger: charger {
			compatible = "mediatek,mt6375-charger";
			interrupts = <0>, <1>, <8>, <11>, <31>;
			interrupt-names = "pwr_rdy", "detach", "vbus_ov", "chg_tout",
					  "bc12_dn";
			monitored-battery = <&battery>;
			power-supplies = <&mt6375_tcpc>;
		};

		mt6375_otg_vbus: usb-otg-vbus-regulator {
			regulator-name = "usb-otg-vbus";
			regulator-min-microvolt = <5000000>;
			regulator-max-microvolt = <5000000>;
			regulator-min-microamp = <500000>;
			regulator-max-microamp = <500000>;
		};

		mt6375_tcpc: tcpc {
			compatible = "mediatek,mt6375-tcpc";
			interrupts = <120>;

			connector {
				compatible = "usb-c-connector";
				label = "USB-C";
				data-role = "device";
				power-role = "dual";
				try-power-role = "sink";
				self-powered;
				vbus-supply = <&mt6375_otg_vbus>;
				source-pdos = <PDO_FIXED(5000, 500, PDO_FIXED_DUAL_ROLE |
								    PDO_FIXED_USB_COMM)>;
				sink-pdos = <PDO_FIXED(5000, 3000, PDO_FIXED_DUAL_ROLE |
								   PDO_FIXED_USB_COMM)
					     PDO_FIXED(9000, 3000, 0)
					     PDO_FIXED(12000, 3000, 0)>;
				op-sink-microwatt = <10000000>;
			};
		};
	};

	frontlight_white: backlight@3c {
""")
edit(DC1, """		compatible = "ti,bq78z100";
		reg = <0x55>;
""", """		compatible = "ti,bq78z100";
		reg = <0x55>;
		power-supplies = <&mt6375_charger>;
""")
edit(DC1, "\tpen_irq_pins: pen-irq-pins {\n", """\tmt6375_pins: mt6375-pins {
		pins-irq {
			pinmux = <PINMUX_GPIO4__FUNC_GPIO4>;
			input-enable;
			bias-pull-up;
		};
	};

	pen_irq_pins: pen-irq-pins {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the MT6375 charger",
       "The battery is charged by the MT6375 sub-PMIC on I2C5, whose interrupt\n"
       "line is GPIO4. Describe it with its charger and the battery the charger\n"
       "works for: one 8000 mAh cell, charged to at most 4.35 V and 2 A, the\n"
       "values the stock firmware uses, and only between 0 and 50 degrees C,\n"
       "the window the stock charging software keeps.\n\n"
       "The USB-C port asks for 5, 9 or 12 V at up to 3 A like the stock\n"
       "firmware; 12 V stays well inside the charger's 14.5 V over-voltage\n"
       "threshold. It can also supply 5 V at 500 mA from the charger's boost\n"
       "converter, preferring to sink. It is self-powered, so the\n"
       "port reset at probe opens CC and a source that is already attached\n"
       "is detected again from scratch.\n\n"
       "The charger supplies the battery; say so on the fuel gauge, so that\n"
       "it is refreshed on plug events and knows when it is unsupplied.")

# ------------------------------------------------------------ secondary charger (series 15)
# RT9471 at 0x53 on I2C7 (next to the pack gauge), interrupt GPIO8, CEB GPIO151
# (active low), as in the stock overlay. As a secondary charger it binds with
# its input and charging off; the MT6375 link (mediatek,parallel-charger) and
# the battery's 4 A follow in the next commit.
edit(DC1, """	fuel-gauge@55 {
		compatible = "ti,bq78z100";
""", """	secondary_charger: charger@53 {
		compatible = "richtek,rt9471";
		reg = <0x53>;
		interrupts-extended = <&pio 8 IRQ_TYPE_EDGE_FALLING>;
		pinctrl-names = "default";
		pinctrl-0 = <&rt9471_pins>;
		charge-enable-gpios = <&pio 151 GPIO_ACTIVE_LOW>;
		richtek,secondary-charger;
		wakeup-source;
	};

	fuel-gauge@55 {
		compatible = "ti,bq78z100";
""")
edit(DC1, "\twlan_rst_pins: wlan-rst-pins {\n", """	rt9471_pins: rt9471-pins {
		pins-irq {
			pinmux = <PINMUX_GPIO8__FUNC_GPIO8>;
			bias-pull-up;
			input-enable;
		};

		pins-ceb {
			pinmux = <PINMUX_GPIO151__FUNC_GPIO151>;
			output-high;
		};
	};

	wlan_rst_pins: wlan-rst-pins {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the secondary charger",
       "The DC-1 has a Richtek RT9471 charger next to the MT6375, which can\n"
       "charge the battery in parallel. Describe it as a secondary charger, so\n"
       "it stays off until enabled.")

# Dual charging (docs/power.md "Dual charging step 2", 2026-11-23): the MT6375
# enables the RT9471 on a strong source; 2 A each, 4 A into the battery as
# stock. Measured: 3.97 A, pack 31.7 C maximum, charger die 53 C.
edit(DC1, """			monitored-battery = <&battery>;
			power-supplies = <&mt6375_tcpc>;
""", """			monitored-battery = <&battery>;
			power-supplies = <&mt6375_tcpc>;
			mediatek,parallel-charger = <&secondary_charger>;
""")
edit(DC1, "\t\tconstant-charge-current-max-microamp = <2000000>;\n",
     "\t\tconstant-charge-current-max-microamp = <4000000>;\n")
edit(DC1, "\t\toperating-range-celsius = <0 50>;\n",
     "\t\toperating-range-celsius = <0 50>;\n\t\talert-celsius = <15 45>;\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Charge with both chargers",
       "Link the RT9471 to the MT6375 as its parallel charger and raise the\n"
       "battery's charge current to 4 A, as the stock firmware charges it: the\n"
       "MT6375 enables the RT9471 on a strong USB PD source and each charges at\n"
       "2 A. The second charger helps only between 15 and 45 degrees C\n"
       "(alert-celsius). On a 12 V / 3 A source the battery charged at 3.97 A;\n"
       "its temperature stayed below 32 degrees C and the MT6375's below 54.")

# ------------------------------------------------------------ USB (series 14)
edit(SOC, "\t\tafe: audio-controller@11210000 {\n", """\t\tusb: usb@11200000 {
			compatible = "mediatek,mt6789-musb", "mediatek,mtk-musb";
			reg = <0 0x11200000 0 0x10000>;
			interrupts = <GIC_SPI 128 IRQ_TYPE_LEVEL_HIGH 0>;
			interrupt-names = "mc";
			clocks = <&infracfg_ao CLK_IFRAO_SSUSB>,
				 <&topckgen CLK_TOP_USB_TOP_SEL>,
				 <&apmixedsys CLK_APMIXED_USBPLL>;
			clock-names = "main", "mcu", "univpll";
			phys = <&u2port0 PHY_TYPE_USB2>;
			status = "disabled";
		};

		afe: audio-controller@11210000 {
""")
edit(SOC, "\t\tmipi_tx0: dsi-phy@11f60000 {\n", """\t\tu2phy: t-phy@11f40000 {
			compatible = "mediatek,mt6789-tphy", "mediatek,generic-tphy-v2";
			#address-cells = <1>;
			#size-cells = <1>;
			ranges = <0 0 0x11f40000 0x1000>;
			status = "disabled";

			u2port0: usb-phy@0 {
				reg = <0x0 0x700>;
				clocks = <&clk26m>;
				clock-names = "ref";
				#phy-cells = <1>;
			};
		};

		mipi_tx0: dsi-phy@11f60000 {
""")
if "dt-bindings/phy/phy.h" not in open(SOC).read():
    edit(SOC, "#include <dt-bindings/memory/mediatek,mt6789-memory-port.h>\n",
         "#include <dt-bindings/memory/mediatek,mt6789-memory-port.h>\n#include <dt-bindings/phy/phy.h>\n")
commit("arm64: dts: mediatek: mt6789: Add the USB controller",
       "Add the MUSB dual-role controller and its T-PHY USB2 port.")

edit(DC1, """				data-role = "device";""", """				data-role = "dual";""")
edit(DC1, """				op-sink-microwatt = <10000000>;
			};""", """				op-sink-microwatt = <10000000>;

				ports {
					#address-cells = <1>;
					#size-cells = <0>;

					port@0 {
						reg = <0>;

						usb_con_hs: endpoint {
							remote-endpoint = <&usb_role_sw>;
						};
					};
				};
			};""")
edit(DC1, "&i2c0 {\n", """&usb {
	dr_mode = "otg";
	usb-role-switch;
	status = "okay";

	port {
		usb_role_sw: endpoint {
			remote-endpoint = <&usb_con_hs>;
		};
	};
};

&u2phy {
	status = "okay";
};

&u2port0 {
	/* VBUS goes to the MT6375 port controller, not to this port */
	mediatek,force-vbus-valid;
	mediatek,eye-vrt = <7>;
};

&i2c0 {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Enable USB",
       "The USB-C port's data lines go to the MUSB controller, whose role is\n"
       "set by the MT6375 port controller; the port is now dual-role for\n"
       "data too. VBUS goes to the MT6375 only, so\n"
       "the PHY has to report a valid session itself. The eye diagram setting\n"
       "is the stock firmware's.")

# ------------------------------------------------------------ CPU idle (series 19)
# PSCI CPU_SUSPEND states from the stock DT (CPU off, cluster off); the deeper
# MCUSYS/system states need the vendor's SPM resource setup and stay out.
soc = open(SOC).read()
for n in range(8):
    states = "<&cpu_off_l &cluster_off_l>" if n < 6 else "<&cpu_off_b &cluster_off_b>"
    soc, k = re.subn(rf"(\t\tcpu{n}: cpu@[0-9a-f]+ \{{\n(?:\t\t\t.*\n)*?\t\t\tcapacity-dmips-mhz = <\d+>;\n)",
                     rf"\1\t\t\tcpu-idle-states = {states};\n", soc)
    assert k == 1, n
open(SOC, "w").write(soc)


def idle(label, name, param, entry, exit_, residency):
    return f"""			{label}: {name} {{
				compatible = "arm,idle-state";
				arm,psci-suspend-param = <{param}>;
				local-timer-stop;
				entry-latency-us = <{entry}>;
				exit-latency-us = <{exit_}>;
				min-residency-us = <{residency}>;
			}};
"""


edit(SOC, "\t\tl2_0: l2-cache0 {\n", "\t\tidle_states: idle-states {\n\t\t\tentry-method = \"psci\";\n\n"
     + idle("cpu_off_l", "cpu-off-l", "0x00010001", 50, 100, 1600) + "\n"
     + idle("cpu_off_b", "cpu-off-b", "0x00010002", 50, 100, 1400) + "\n"
     + idle("cluster_off_l", "cluster-off-l", "0x01010101", 100, 250, 2100) + "\n"
     + idle("cluster_off_b", "cluster-off-b", "0x01010102", 100, 250, 1900)
     + "\t\t};\n\n\t\tl2_0: l2-cache0 {\n")
commit("arm64: dts: mediatek: mt6789: Add CPU idle states",
       "Describe the PSCI CPU_SUSPEND states for powering down a CPU and the\n"
       "CPU cluster, with the parameters and latencies the firmware uses.\n"
       "The little and big cores use different state IDs.")

# ------------------------------------------------------------ suspend-to-idle state (series 19)
# The SPM system sleep for s2idle (stock param 0x1011f01). It needs the SPM
# firmware, which LK always loads on the DC-1, so it lives in the board DT
# (docs/power.md "Firmware rule"). The maximum residency keeps the cpuidle
# governors from choosing it at runtime; only s2idle enters it.
for n in range(8):
    c = "l" if n < 6 else "b"
    edit(DC1, f"&cpu{n} {{\n\tcpu-supply", f"&cpu{n} {{\n"
         f"\tcpu-idle-states = <&cpu_off_{c} &cluster_off_{c} &s2idle>;\n\tcpu-supply")
edit(DC1, "&afe {\n", """&idle_states {
	s2idle: cluster-s2idle {
		compatible = "arm,idle-state";
		arm,psci-suspend-param = <0x01011f01>;
		local-timer-stop;
		entry-latency-us = <10000>;
		exit-latency-us = <10000>;
		min-residency-us = <0xffffffff>;
	};
};

&afe {
""")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the suspend-to-idle state",
       "The boot chain of the DC-1 loads the SPM firmware, which can put the\n"
       "SoC into its system sleep state when all CPUs are idle. The firmware\n"
       "offers no PSCI SYSTEM_SUSPEND, so suspend-to-idle through this idle\n"
       "state is the only way to reach it. Add it for suspend-to-idle only:\n"
       "its maximum residency keeps the cpuidle governors from choosing it at\n"
       "runtime. Parameter and latencies are those of the stock device tree,\n"
       "which describes the state the same way.")

# ------------------------------------------------------------ ambient light sensor (series 18)
# I2C1 on GPIO132/133; on stock these pins are muxed to the SCP, which reads the sensor.
edit(DC1, "\t\ti2c0 = &i2c0;\n\t\ti2c2 = &i2c2;\n", "\t\ti2c0 = &i2c0;\n\t\ti2c1 = &i2c1;\n\t\ti2c2 = &i2c2;\n")
edit(DC1, "&i2c2 {\n", """&i2c1 {
	pinctrl-names = "default";
	pinctrl-0 = <&i2c1_pins>;
	clock-frequency = <400000>;
	status = "okay";

	light-sensor@49 {
		compatible = "elan,mn29005";
		reg = <0x49>;
	};
};

&i2c2 {
""")
edit(DC1, "\ti2c2_pins: i2c2-pins {\n", i2c_pins(1, 132, 133) + "\ti2c2_pins: i2c2-pins {\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Add the ambient light sensor",
       "Add the ELAN MN29005 ambient light sensor on I2C1.")

# ------------------------------------------------------------ Wi-Fi card off in suspend (series 22)
# The MT7902 never deep-sleeps (~27 mA in s2idle when powered, docs/power.md);
# series 22 re-probes it after the host cuts its power.
edit(DC1, "\tcap-sdio-irq;\n\tkeep-power-in-suspend;\n\tno-mmc;\n", "\tcap-sdio-irq;\n\tno-mmc;\n")
edit(DC1, "\tsd-uhs-sdr104;\n\twakeup-source;\n\tvmmc-supply = <&reg_wlan_3v3>;\n",
     "\tsd-uhs-sdr104;\n\tvmmc-supply = <&reg_wlan_3v3>;\n")
commit("arm64: dts: mediatek: mt8781-daylight-dc1: Power the Wi-Fi card off in suspend",
       "The MT7902 never enters its deep sleep: kept powered, it draws about\n"
       "27 mA in suspend-to-idle, nine tenths of the tablet's total. Let the\n"
       "host power it off in system suspend; the card is probed again on\n"
       "resume. This costs about three seconds of Wi-Fi reconnection time and\n"
       "wake-on-WLAN, which nothing on this tablet uses.")

# ------------------------------------------------------------ video decoder (series 23, WIP)
# VDEC sits under DISP, as on MT8186. Like the vendor DT and mainline
# MT8186/MT8192/MT8195/MT8188, the domain holds vdecsys' VDEC and larb gates as
# subsystem clocks: they must run through the bus-protection handshake, or
# the power-off times out once larb 4 has been used (-ETIMEDOUT, measured
# 2026-11-18 with the gates left to the larb). vdecsys therefore has no power
# domain of its own. The decoder is driven by series 23 (mtk-vcodec); its
# driver must be built (an unbound node with power-domains holds back the
# power controller's sync_state()).
edit(SOC, """						      "subsys-mdp-smi";
					#power-domain-cells = <0>;
				};
""", """						      "subsys-mdp-smi";
					#address-cells = <1>;
					#size-cells = <0>;
					#power-domain-cells = <1>;

					power-domain@MT6789_POWER_DOMAIN_VDEC {
						reg = <MT6789_POWER_DOMAIN_VDEC>;
						clocks = <&topckgen CLK_TOP_VDEC_SEL>,
							 <&vdecsys CLK_VDE2_VDEC_CKEN>,
							 <&vdecsys CLK_VDE2_LARB1_CKEN>;
						clock-names = "vdec", "vdec-0", "vdec-1";
						#power-domain-cells = <0>;
					};
				};
""")
edit(SOC, "\t\t\tmediatek,larbs = <&larb0>, <&larb1>;\n",
     "\t\t\tmediatek,larbs = <&larb0>, <&larb1>, <&larb4>;\n")
edit(SOC, "\t\tmdpsys: clock-controller@1f000000 {\n", """		vcodec_dec: video-codec@16025000 {
			compatible = "mediatek,mt6789-vcodec-dec";
			reg = <0 0x16025000 0 0x1000>,	/* MISC */
			      <0 0x16020000 0 0x800>,	/* VLD */
			      <0 0x16020800 0 0x800>,	/* VLD_TOP */
			      <0 0x16021000 0 0x1000>,	/* MC */
			      <0 0x16022000 0 0x1000>,	/* AVC_VLD */
			      <0 0x16023000 0 0x1000>,	/* AVC_MV */
			      <0 0x16024000 0 0x1000>,	/* PP */
			      <0 0x16027800 0 0x800>,	/* VP8_VLD */
			      <0 0x16026000 0 0x800>,	/* VP6_VLD */
			      <0 0x16026800 0 0x800>,	/* VLD2 */
			      <0 0x16028400 0 0x400>,	/* VP9_VLD */
			      <0 0x16028000 0 0x400>;	/* HEVC_VLD */
			reg-names = "misc", "ld", "top", "cm", "ad", "av", "pp",
				    "hwd", "hwq", "hwb", "hwg", "hevc";
			interrupts = <GIC_SPI 458 IRQ_TYPE_LEVEL_HIGH 0>;
			clocks = <&topckgen CLK_TOP_VDEC_SEL>,
				 <&vdecsys CLK_VDE2_VDEC_CKEN>,
				 <&vdecsys CLK_VDE2_VDEC_ACTIVE>,
				 <&vdecsys CLK_VDE2_VDEC_CKEN_ENG>;
			clock-names = "vdec-sel", "vdec", "vdec-active", "vdec-eng";
			iommus = <&iommu_mm M4U_PORT_L4_VDEC_MC_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_UFO_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_PP_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_PRED_RD_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_PRED_WR_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_PPWRAP_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_TILE_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_VLD_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_VLD2_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_AVC_MV_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_UFO_ENC_EXT>,
				 <&iommu_mm M4U_PORT_L4_VDEC_RG_CTRL_DMA_EXT>;
			mediatek,vdecsys = <&vdecsys>;
			power-domains = <&spm MT6789_POWER_DOMAIN_VDEC>;
		};

		larb4: smi@1602e000 {
			compatible = "mediatek,mt6789-smi-larb";
			reg = <0 0x1602e000 0 0x1000>;
			clocks = <&vdecsys CLK_VDE2_LARB1_CKEN>,
				 <&vdecsys CLK_VDE2_VDEC_CKEN>;
			clock-names = "apb", "smi";
			mediatek,larb-id = <4>;
			mediatek,smi = <&smi_common>;
			power-domains = <&spm MT6789_POWER_DOMAIN_VDEC>;
		};

		vdecsys: clock-controller@1602f000 {
			compatible = "mediatek,mt6789-vdecsys", "syscon";
			reg = <0 0x1602f000 0 0x1000>;
			#clock-cells = <1>;
		};

		mdpsys: clock-controller@1f000000 {
""")
commit("arm64: dts: mediatek: mt6789: Add the video decoder",
       "Add the VDEC power domain, the vdecsys clock controller, the decoder's\n"
       "local arbiter (larb 4) behind the multimedia IOMMU, and the decoder.\n\n"
       "The decoder's registers are given as the twelve named regions of the\n"
       "MediaTek decoder binding: misc, ld (VLD), top (VLD_TOP), cm (MC), ad\n"
       "(AVC_VLD), av (AVC_MV), pp, hwd (VP8 VLD), hwq (VP6 VLD), hwb (second\n"
       "bitstream reader), hwg (VP9 VLD) and hevc (HEVC VLD). The node is named\n"
       "after the first of them, misc.")
