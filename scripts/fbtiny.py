#!/usr/bin/env python3
"""Minimal fastboot client over libusb, for hosts where stock fastboot fails.

Why: on macOS, AOSP fastboot's IOKit backend clears endpoint stalls (sends
CLEAR_FEATURE(ENDPOINT_HALT)) when it opens the device. The DC-1's MediaTek
LK times out on that and resets. This client never clears halts: it claims
the fastboot interface and talks the plain text protocol over bulk endpoints.

Usage:
  fbtiny.py getvar <name>
  fbtiny.py oem-unlock-flow       # 'flashing unlock' (asks on-device; WIPES DATA)
  fbtiny.py flash <partition> <image>
  fbtiny.py set_active <a|b>
  fbtiny.py reboot [bootloader]
  fbtiny.py raw <command>         # send any command string, print replies

Refuses to write partitions outside an explicit allowlist.
"""
import os
import sys
import time

import usb.core
import usb.util
import usb.backend.libusb1

FLASH_ALLOW = {"boot_a", "boot_b"}  # never preloader/lk/dtbo/vendor_boot/...
MAX_DOWNLOAD_CHUNK = 1 << 20

backend = usb.backend.libusb1.get_backend(
    find_library=lambda _: next(
        (p for p in ("/opt/homebrew/lib/libusb-1.0.dylib",
                     "/usr/local/lib/libusb-1.0.dylib") if os.path.exists(p)),
        None))


def open_fastboot():
    """Find a device exposing the fastboot interface (class ff/42/03)."""
    for dev in usb.core.find(find_all=True, backend=backend):
        for cfg in dev:
            for intf in cfg:
                if (intf.bInterfaceClass, intf.bInterfaceSubClass,
                        intf.bInterfaceProtocol) != (0xFF, 0x42, 0x03):
                    continue
                try:
                    if dev.is_kernel_driver_active(intf.bInterfaceNumber):
                        dev.detach_kernel_driver(intf.bInterfaceNumber)
                except (NotImplementedError, usb.core.USBError):
                    pass
                usb.util.claim_interface(dev, intf.bInterfaceNumber)
                ep_out = usb.util.find_descriptor(intf, custom_match=lambda e:
                    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
                ep_in = usb.util.find_descriptor(intf, custom_match=lambda e:
                    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
                return dev, ep_out, ep_in
    sys.exit("no fastboot interface found (is the device in fastboot mode?)")


class Fastboot:
    def __init__(self):
        self.dev, self.out, self.inp = open_fastboot()

    def _read(self, timeout_ms):
        data = bytes(self.inp.read(256, timeout=timeout_ms))
        return data[:4].decode(), data[4:].decode(errors="replace")

    def command(self, cmd, timeout_ms=10000, wait_forever=False):
        """Send a command; print INFO lines; return (status, payload)."""
        self.out.write(cmd.encode(), timeout=timeout_ms)
        while True:
            try:
                status, payload = self._read(0 if wait_forever else timeout_ms)
            except usb.core.USBTimeoutError:
                raise SystemExit(f"timeout waiting for reply to {cmd!r}")
            if status == "INFO":
                print(f"(bootloader) {payload}")
                continue
            if status == "TEXT":
                print(payload, end="")
                continue
            return status, payload

    def download(self, data):
        status, payload = self.command(f"download:{len(data):08x}")
        if status != "DATA":
            raise SystemExit(f"download refused: {status} {payload}")
        sent, t0 = 0, time.time()
        while sent < len(data):
            chunk = data[sent:sent + MAX_DOWNLOAD_CHUNK]
            self.out.write(chunk, timeout=30000)
            sent += len(chunk)
            print(f"\r  sent {sent >> 20}/{len(data) >> 20} MiB", end="", flush=True)
        print(f"  ({len(data) / (time.time() - t0) / 1e6:.1f} MB/s)")
        status, payload = self._read(30000)
        if status != "OKAY":
            raise SystemExit(f"download failed: {status} {payload}")


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    fb = Fastboot()
    op = argv[1]
    if op == "getvar":
        print(fb.command(f"getvar:{argv[2]}"))
    elif op == "raw":
        print(fb.command(argv[2], wait_forever=True))
    elif op == "oem-unlock-flow":
        print("Confirm on the tablet: Volume Up = unlock (ERASES ALL DATA), Volume Down = cancel")
        print(fb.command("flashing unlock", wait_forever=True))
    elif op == "flash":
        part, path = argv[2], argv[3]
        if part not in FLASH_ALLOW:
            sys.exit(f"refusing to flash {part!r}; allowed: {sorted(FLASH_ALLOW)}")
        data = open(path, "rb").read()
        fb.download(data)
        print(fb.command(f"flash:{part}", timeout_ms=120000))
    elif op == "set_active":
        if argv[2] not in ("a", "b"):
            sys.exit("slot must be a or b")
        print(fb.command(f"set_active:{argv[2]}"))
    elif op == "reboot":
        cmd = "reboot-bootloader" if argv[2:] == ["bootloader"] else "reboot"
        print(fb.command(cmd))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
