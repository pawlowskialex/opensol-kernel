#!/usr/bin/env python3
"""Front-light test UI (GTK 4): white and amber sliders plus RT4539 knobs.

Sliders run 0-4095 on a quadratic scale (fine steps at the low end); the
spin buttons take exact values. The knobs apply to both chips:
  dimming mode (0x00): Mixed-26k (chip default, what stock and the driver
    use), DC (analog current only), PWM-26k;
  PFM (0x09 bit 0): stock turns it on, the driver leaves it off;
  transition (0x06): chip default 0xA8 (medium filter, 512 ms slope),
    stock 0x5F (light filter, 128 ms), none 0x00.
Register writes go through `sudo -n fl-reg.py` (the chip loses them when a
light goes to 0, so they are written again after every change). Quitting
restores the levels found at start; the registers return to the driver's
values at the next 0 -> on (or reboot).
"""
import os
import subprocess

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = [ "sudo", "-n", "python3", "-I", os.path.join(HERE, "fl-reg.py")]
MODES = [("Mixed-26k (default)", 0x6B), ("DC (analog)", 0x6C), ("PWM-26k", 0x69)]
SLOPES = [("chip default 0xA8 (512 ms)", 0xA8), ("stock 0x5F (128 ms)", 0x5F), ("none 0x00", 0x00)]
LIGHTS = ("white", "amber")


def helper(*args):
    r = subprocess.run(HELPER + [str(a) for a in args], capture_output=True, text=True)
    if r.returncode:
        print("fl-reg.py", *args, "failed:", r.stderr.strip())
    return r.stdout.strip()


def level(light):
    with open("/sys/class/backlight/frontlight-%s/brightness" % light) as f:
        return int(f.read())


def powered(light):  # blanked (bl_power 4) or 0: chip off, no I2C answer
    with open("/sys/class/backlight/frontlight-%s/bl_power" % light) as f:
        return level(light) > 0 and int(f.read()) == 0


class Win(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Front lights")
        self.set_default_size(700, -1)
        self.start = {l: level(l) for l in LIGHTS}
        self.spins = {}
        self.busy = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + m)(24)
        for light in LIGHTS:
            box.append(self.light_row(light))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        self.mode = self.dropdown([m[0] for m in MODES])
        self.slope = self.dropdown([s[0] for s in SLOPES])
        self.pfm = Gtk.Switch(halign=Gtk.Align.START)
        self.pfm.connect("notify::active", lambda *a: self.apply_regs())
        for i, (label, w) in enumerate((("Dimming mode", self.mode), ("Transition", self.slope),
                                        ("PFM (stock: on)", self.pfm))):
            grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            grid.attach(w, 1, i, 1, 1)
        box.append(grid)
        self.status = Gtk.Label(xalign=0, selectable=True)
        box.append(self.status)
        self.set_child(box)
        self.connect("close-request", self.on_close)
        self.apply_regs()

    def dropdown(self, items):
        d = Gtk.DropDown.new_from_strings(items)
        d.connect("notify::selected", lambda *a: self.apply_regs())
        return d

    def light_row(self, light):
        row = Gtk.Box(spacing=12)
        row.append(Gtk.Label(label=light.capitalize(), width_chars=6, xalign=0))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.0005)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        spin = Gtk.SpinButton.new_with_range(0, 4095, 1)
        v = self.start[light]
        spin.set_value(v)
        scale.set_value((v / 4095) ** 0.5)
        scale.connect("value-changed", self.on_scale, light, spin)
        spin.connect("value-changed", self.on_spin, light, scale)
        self.spins[light] = spin
        row.append(scale)
        row.append(spin)
        return row

    def on_scale(self, scale, light, spin):
        if self.busy:
            return
        self.busy = True
        spin.set_value(round(scale.get_value() ** 2 * 4095))
        self.busy = False
        self.set_light(light, int(spin.get_value()))

    def on_spin(self, spin, light, scale):
        if self.busy:
            return
        self.busy = True
        scale.set_value((spin.get_value() / 4095) ** 0.5)
        self.busy = False
        self.set_light(light, int(spin.get_value()))

    def set_light(self, light, v):
        was_off = level(light) == 0
        helper("set", light, v)
        if was_off and v:
            GLib.timeout_add(60, self.apply_regs)  # the chip reset its registers

    def apply_regs(self):
        mode = MODES[self.mode.get_selected()][1]
        slope = SLOPES[self.slope.get_selected()][1]
        pfm = 0x79 if self.pfm.get_active() else 0x78
        out = []
        for light in LIGHTS:
            if not powered(light):
                out.append("%s off" % light)
                continue
            helper("reg", light, "0x00", hex(mode))
            helper("reg", light, "0x06", hex(slope))
            helper("reg", light, "0x09", hex(pfm))
            out.append("%s: 00=%s 06=%s 09=%s" % (light, helper("get", light, "0x00"),
                                                   helper("get", light, "0x06"),
                                                   helper("get", light, "0x09")))
        self.status.set_text("   ".join(out))
        return False

    def on_close(self, *a):
        for light in LIGHTS:
            helper("set", light, self.start[light])
        return False


app = Gtk.Application(application_id="org.opensol.FrontlightTest")
app.connect("activate", lambda a: Win(a).present())
app.run()
