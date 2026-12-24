#!/usr/bin/env python3
"""DC-1 boot image (Android v4 + dtbswap payload) inspector and kernel swapper.

Layout (as established by dc-1-pmos, boot/README.md):
  page 0         v4 header (1584 bytes); kernel_size @8, ramdisk_size @12
  kernel pages   gzip( dtbswap stub | dtb | Image ); stub payload table @0x40
  ramdisk pages  legacy-frame LZ4 cpio
  1 page         AVB0 boot_signature (vendor blob, copied verbatim)
  zero padding   up to the 64 MiB partition size
  last 64 bytes  AVBf footer pointing at the signature page

Everything LK is sensitive to is reused VERBATIM from a proven image; only the
gzip'd kernel payload (and the two size/offset fields that depend on it) are
regenerated. `roundtrip` proves the regeneration is exact.

  bootimg.py info IMG
  bootimg.py extract IMG OUTDIR                  stub.bin dtb.dtb Image ramdisk.lz4 sig.bin
  bootimg.py swap IMG OUT --kernel Image [--dtb padded.dtb] [--stub dtbswap.bin]
  bootimg.py roundtrip IMG                       repack with own parts; must be identical
  bootimg.py uboot IMG OUT --uboot u-boot.bin [--fit payload.itb] [--blob-out F]
                                                 kernel slot = gzip( U-Boot | pad | FIT )

U-Boot images (uboot/README.md): U-Boot takes the stub's place and the FIT
(kernel + dtb) sits at a fixed offset behind it (MT6789_LK_PAYLOAD_OFFSET).

Run inside the opensol container (GNU gzip) so roundtrip can be byte-exact.
"""
import argparse
import gzip
import hashlib
import os
import struct
import subprocess
import sys

PAGE = 4096
HDR_SIZE = 1584
PART_SIZE = 0x4000000
TABLE_OFF = 0x40


def pad(b):
    r = len(b) % PAGE
    return b + b"\0" * (PAGE - r if r else 0)


def sha(b):
    return hashlib.sha256(b).hexdigest()[:16]


class BootImage:
    def __init__(self, data):
        if data[:8] != b"ANDROID!":
            sys.exit("not an Android boot image")
        self.raw = data
        self.header = data[:HDR_SIZE]
        ksize, rsize, osver, hsize = struct.unpack_from("<IIII", data, 8)
        hver = struct.unpack_from("<I", data, 40)[0]
        sigsize = struct.unpack_from("<I", data, 1580)[0]
        if (hver, hsize, sigsize) != (4, HDR_SIZE, PAGE):
            sys.exit(f"unexpected header: version={hver} size={hsize} sig={sigsize}")
        off = PAGE
        self.kernel_gz = data[off:off + ksize]
        off += len(pad(self.kernel_gz))
        self.ramdisk = data[off:off + rsize]
        off += len(pad(self.ramdisk))
        self.sig = data[off:off + PAGE]
        self.sig_off = off
        self.body_len = off + PAGE
        self.footer = data[-64:]
        if self.kernel_gz[:2] != b"\x1f\x8b":
            sys.exit("kernel is not gzip")
        if self.ramdisk[:4] != bytes.fromhex("02214c18"):
            sys.exit("ramdisk is not legacy-frame LZ4")
        if self.sig[:4] != b"AVB0":
            sys.exit("signature page is not AVB0")
        if any(data[self.body_len:-64]):
            sys.exit("non-zero bytes between signature page and footer")
        self.blob = gzip.decompress(self.kernel_gz)
        if self.blob[56:60] != b"ARM\x64":
            sys.exit("payload is not an arm64 Image")
        self.doff, self.dlen, self.koff, self.klen = struct.unpack_from("<4I", self.blob, TABLE_OFF)
        self.uboot = self.blob.find(b"U-Boot 20") >= 0 and self.blob[0x48:0x50] != bytes(8)
        if not self.dlen or self.koff + self.klen != len(self.blob):
            if self.uboot:
                self.kind = "uboot"
                return
            sys.exit("payload table does not describe a dtbswap blob (plain kernel?)")
        self.kind = "dtbswap"
        self.stub = self.blob[:self.doff]
        self.dtb = self.blob[self.doff:self.doff + self.dlen]
        self.kernel = self.blob[self.koff:self.koff + self.klen]
        if self.dtb[:4] != bytes.fromhex("d00dfeed"):
            sys.exit("payload dtb has bad magic")
        if self.kernel[56:60] != b"ARM\x64":
            sys.exit("payload kernel is not an arm64 Image")

    def describe(self):
        f = struct.unpack(">4sIIQQQ", self.footer[:36])
        if self.kind == "uboot":
            i = self.blob.find(b"U-Boot 20")
            ver = self.blob[i:self.blob.find(bytes(1), i)].decode(errors="replace")
            fit = self.blob.find(bytes.fromhex("d00dfeed"), UBOOT_PAYLOAD_OFF)
            return "\n".join([
                f"kernel.gz  {len(self.kernel_gz):>10} sha {sha(self.kernel_gz)}",
                f"  U-Boot   {ver}",
                f"  FIT      @0x{fit:x}" if fit == UBOOT_PAYLOAD_OFF else "  FIT      none at the payload offset",
                f"ramdisk    {len(self.ramdisk):>10} sha {sha(self.ramdisk)}",
                f"signature  @0x{self.sig_off:x} sha {sha(self.sig)}",
                f"footer     {f[0].decode()} v{f[1]}.{f[2]} orig=0x{f[3]:x} vbmeta@0x{f[4]:x}+{f[5]}",
                f"cmdline    {self.header[44:44 + 1536].split(bytes(1))[0].decode(errors='replace')!r}",
            ])
        return "\n".join([
            f"kernel.gz  {len(self.kernel_gz):>10} sha {sha(self.kernel_gz)}",
            f"  stub     {len(self.stub):>10} (dtb @{self.doff}, kernel @{self.koff})",
            f"  dtb      {self.dlen:>10} sha {sha(self.dtb)}",
            f"  Image    {self.klen:>10} sha {sha(self.kernel)}  {kernel_banner(self.kernel)}",
            f"ramdisk    {len(self.ramdisk):>10} sha {sha(self.ramdisk)}",
            f"signature  @0x{self.sig_off:x} sha {sha(self.sig)}",
            f"footer     {f[0].decode()} v{f[1]}.{f[2]} orig=0x{f[3]:x} vbmeta@0x{f[4]:x}+{f[5]}",
            f"cmdline    {self.header[44:44 + 1536].split(bytes(1))[0].decode(errors='replace')!r}",
        ])


def kernel_banner(image):
    i = image.find(b"Linux version ")
    return image[i:image.find(b"\n", i)].decode(errors="replace")[:110] if i >= 0 else "(no banner)"


def build_blob(stub, dtb, kernel):
    # The stub hands the kernel a pointer to the dtb in place, and arm64
    # requires the FDT on an 8-byte boundary (Documentation/arch/arm64/
    # booting.rst). dc-1-pmos' pack.sh only aligns to 4; its stub happens to
    # be a multiple of 16 bytes, so this only bites once the stub changes size.
    a8 = lambda n: (n + 7) & ~7
    doff = a8(len(stub))
    koff = a8(doff + len(dtb))
    blob = bytearray(stub + b"\0" * (doff - len(stub)) + dtb
                     + b"\0" * (koff - doff - len(dtb)) + kernel)
    struct.pack_into("<4I", blob, TABLE_OFF, doff, len(dtb), koff, len(kernel))
    struct.pack_into("<Q", blob, 0x10, len(blob))  # arm64 image_size
    return bytes(blob)


def gzip9n(data):
    return subprocess.run(["gzip", "-9", "-n", "-c"], input=data,
                          capture_output=True, check=True).stdout


UBOOT_PAYLOAD_OFF = 0x400000  # CONFIG_MT6789_LK_PAYLOAD_OFFSET


def build_uboot_blob(uboot, fit, off=UBOOT_PAYLOAD_OFF):
    """U-Boot, then the FIT at `off`. Before relocation U-Boot uses its image,
    .bss and early stack; the header's image_size covers all three."""
    if uboot[56:60] != b"ARM\x64":
        sys.exit("--uboot must be u-boot.bin with the Linux image header")
    used = max(len(uboot), struct.unpack_from("<Q", uboot, 0x10)[0])
    if used > off:
        sys.exit(f"U-Boot uses 0x{used:x} bytes before relocation, past the payload at 0x{off:x}")
    blob = bytearray(uboot)
    if fit:
        if fit[:4] != bytes.fromhex("d00dfeed"):
            sys.exit("--fit is not a FIT image")
        blob += bytes(off - len(blob)) + fit
    # Like the stub: the image header describes the whole blob.
    struct.pack_into("<Q", blob, 0x10, max(used, len(blob)))
    return bytes(blob)


CMDLINE_OFF, CMDLINE_LEN = 44, 1536  # v3/v4 header: cmdline[1536] after header_version


def assemble(old, kernel_gz, cmdline=None):
    hdr = bytearray(old.header)
    struct.pack_into("<I", hdr, 8, len(kernel_gz))
    if cmdline is not None:
        c = cmdline.encode()
        if len(c) >= CMDLINE_LEN:
            sys.exit("cmdline too long")
        hdr[CMDLINE_OFF:CMDLINE_OFF + CMDLINE_LEN] = c + b"\0" * (CMDLINE_LEN - len(c))
    body = pad(bytes(hdr)) + pad(kernel_gz) + pad(old.ramdisk) + old.sig
    if len(body) > PART_SIZE - 64:
        sys.exit(f"image too large: {len(body)} bytes")
    vb_off = len(body) - PAGE
    auth, aux = struct.unpack(">QQ", old.sig[12:28])
    footer = b"AVBf" + struct.pack(">IIQQQ", 1, 0, vb_off, vb_off, 256 + auth + aux)
    footer += b"\0" * (64 - len(footer))
    return body + b"\0" * (PART_SIZE - len(body) - 64) + footer


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info").add_argument("img")
    e = sub.add_parser("extract"); e.add_argument("img"); e.add_argument("outdir")
    s = sub.add_parser("swap"); s.add_argument("img"); s.add_argument("out")
    s.add_argument("--kernel", required=True); s.add_argument("--dtb"); s.add_argument("--stub")
    s.add_argument("--cmdline", help="boot.img header cmdline (LK appends it)")
    sub.add_parser("roundtrip").add_argument("img")
    u = sub.add_parser("uboot"); u.add_argument("img"); u.add_argument("out")
    u.add_argument("--uboot", required=True); u.add_argument("--fit")
    u.add_argument("--cmdline", help="boot.img header cmdline (LK appends it)")
    u.add_argument("--blob-out", help="also write the uncompressed kernel-slot blob (for QEMU)")
    a = ap.parse_args()

    old = BootImage(open(a.img, "rb").read())
    if a.cmd in ("extract", "roundtrip", "swap", "uboot") and old.kind != "dtbswap":
        sys.exit(f"{a.img}: needs a dtbswap image as the template, this is {old.kind}")
    if a.cmd == "info":
        print(old.describe())
    elif a.cmd == "extract":
        os.makedirs(a.outdir, exist_ok=True)
        for name, data in [("stub.bin", old.stub), ("dtb.dtb", old.dtb), ("Image", old.kernel),
                           ("ramdisk.lz4", old.ramdisk), ("sig.bin", old.sig)]:
            open(os.path.join(a.outdir, name), "wb").write(data)
        print(f"extracted to {a.outdir}")
    elif a.cmd == "roundtrip":
        new = assemble(old, gzip9n(build_blob(old.stub, old.dtb, old.kernel)))
        same = new == old.raw
        print(f"roundtrip: {'IDENTICAL' if same else 'DIFFERS'} ({sha(new)} vs {sha(old.raw)})")
        sys.exit(0 if same else 1)
    elif a.cmd == "swap":
        kernel = open(a.kernel, "rb").read()
        if kernel[56:60] != b"ARM\x64":
            sys.exit("--kernel must be a raw arm64 Image (not Image.gz)")
        dtb = open(a.dtb, "rb").read() if a.dtb else old.dtb
        stub = open(a.stub, "rb").read() if a.stub else old.stub
        if stub[56:60] != b"ARM\x64":
            sys.exit("--stub must be an arm64 Image-headed dtbswap stub")
        new = assemble(old, gzip9n(build_blob(stub, dtb, kernel)), a.cmdline)
        check = BootImage(new)  # re-parse what we built
        assert check.kernel == kernel and check.dtb == dtb and check.ramdisk == old.ramdisk
        mask = lambda b: b[:0x10] + b[0x18:TABLE_OFF] + b[TABLE_OFF + 16:]  # size + table differ by design
        assert check.sig == old.sig
        assert mask(check.stub[:len(stub)]) == mask(stub) and not any(check.stub[len(stub):])
        assert check.doff % 8 == 0 and check.koff % 8 == 0, "dtb/kernel must be 8-byte aligned"
        open(a.out, "wb").write(new)
        print(check.describe())
        print(f"wrote {a.out} ({len(new)} bytes, sha {sha(new)})")
    elif a.cmd == "uboot":
        blob = build_uboot_blob(open(a.uboot, "rb").read(),
                                open(a.fit, "rb").read() if a.fit else None)
        new = assemble(old, gzip9n(blob), a.cmdline)
        check = BootImage(new)
        assert check.kind == "uboot" and check.blob == blob
        assert check.ramdisk == old.ramdisk and check.sig == old.sig
        if a.blob_out:
            open(a.blob_out, "wb").write(blob)
        open(a.out, "wb").write(new)
        print(check.describe())
        print(f"wrote {a.out} ({len(new)} bytes, sha {sha(new)}; blob {len(blob)} bytes)")


if __name__ == "__main__":
    main()
