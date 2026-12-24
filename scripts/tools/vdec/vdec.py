#!/usr/bin/env python3
"""MT6789 video decoder experiments. DEBUG ONLY; run as root on the DC-1 with
the debug module patches/debug/vdec-dbg loaded (docs/video.md).

  vdec.py probe                      power on, dump the register blocks, power off
  vdec.py h264 IN.h264 OUT.bin [N]   decode the first N (8) pictures of an Annex B
                                     stream (I and P, one slice per picture);
                                     OUT.bin = the raw frame buffers (Y then C,
                                     MM21, one after another) and OUT.bin.json =
                                     geometry, results, register trace

Register access goes through /dev/mem and is only done while the module
reports the decoder powered: a read of a powered-off block can hang the SoC.

Register knowledge: MediaTek's LDVT vdec driver (MT6795 "ROCKY" layout = MT6789)
plus the MT6789-specific constants of the stock libvcodecdrv_v3a.so; see
docs/video.md. Nothing here is copied code.
"""
import ctypes
import json
import mmap
import os
import sys
import time

MOD = os.environ.get("VDEC_DBG", "opensol_vdec_dbg")
DBG = f"/sys/kernel/debug/{MOD}"
BASE = 0x16000000
BLK = dict(top=0x0, vld=0x20000, vldtop=0x20800, mc=0x21000, avld=0x22000, mv=0x23000,
           pp=0x24000, misc=0x25000, hevc=0x28000, sys=0x2f000, ufo=0x2f800)
BUF_SHIFT = 28


class Vdec:
    def __init__(self):
        fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
        self.m = mmap.mmap(fd, 0x30000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=BASE)
        self.dev = os.open(f"/dev/{MOD}", os.O_RDWR)
        self.on = False
        self.trace = []

    # ---- power, buffers
    def power(self, on):
        with open(f"{DBG}/power", "w") as f:
            f.write("1" if on else "0")
        self.on = open(f"{DBG}/power").read().strip() == "1"
        assert self.on == on, "power state did not change"

    def bufs(self):
        out = []
        for line in open(f"{DBG}/alloc"):
            i, iova, size = line.split()
            out.append((int(i), int(iova, 16), int(size, 16)))
        return out

    def buf(self, idx, size):
        """Buffer number idx (allocated once per module load, reused after)."""
        have = self.bufs()
        while len(have) <= idx:
            with open(f"{DBG}/alloc", "w") as f:
                f.write(str(size))
            have = self.bufs()
        i, iova, bsize = have[idx]
        assert bsize >= size, f"buffer {idx} is {bsize:#x}, need {size:#x}: reload the module"
        mm = mmap.mmap(self.dev, bsize, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE,
                       offset=idx << BUF_SHIFT)
        return Buf(iova, bsize, mm)

    # ---- registers
    def _p(self, blk, off):
        assert self.on, "decoder not powered"
        return ctypes.c_uint32.from_buffer(self.m, BLK[blk] + off)

    def r(self, blk, off):
        return self._p(blk, off).value

    SKIP = {tuple(x.split(":")) for x in os.environ.get("VDEC_SKIP", "").split(",") if x}

    def w(self, blk, off, val, note=""):
        val &= 0xffffffff
        if (blk, hex(off)) in self.SKIP:
            self.trace.append((blk, off, val, "SKIPPED " + note))
            return
        self._p(blk, off).value = val
        self.trace.append((blk, off, val, note))

    def rmw(self, blk, off, clr, set_, note=""):
        self.w(blk, off, (self.r(blk, off) & ~clr) | set_, note)

    def poll(self, blk, off, mask, want, timeout=0.5):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            v = self.r(blk, off)
            if v & mask == want:
                return v
        raise TimeoutError(f"{blk}+{off:#x} = {v:#x}, want &{mask:#x} == {want:#x}")

    def irq(self):
        c, st = open(f"{DBG}/irq").read().split()
        return int(c), int(st, 16)

    def dump(self, blk, n=0x100):
        return {f"{off:#05x}": self.r(blk, off) for off in range(0, n, 4)}


class Buf:
    def __init__(self, iova, size, mm):
        self.iova, self.size, self.mm = iova, size, mm
        self.lo = iova & 0xffffffff        # the decoder takes the low 32 bits

    def fill(self, data, off=0):
        self.mm[off:off + len(data)] = data

    def clear(self, val=0):
        self.mm[:] = bytes([val]) * self.size


# ------------------------------------------------------------ H.264 software parsing
def nals(data):
    """(offset of the NAL header byte, NAL bytes) for an Annex B stream."""
    out, i, n = [], 0, len(data)
    starts = []
    while True:
        j = data.find(b"\x00\x00\x01", i)
        if j < 0:
            break
        starts.append(j + 3)
        i = j + 3
    for k, s in enumerate(starts):
        e = starts[k + 1] - 3 if k + 1 < len(starts) else n
        while e > s and data[e - 1] == 0:
            e -= 1
        out.append((s, data[s:e]))
    return out


def rbsp(nal):
    out, z = bytearray(), 0
    for b in nal:
        if z >= 2 and b == 3:
            z = 0
            continue
        out.append(b)
        z = z + 1 if b == 0 else 0
    return bytes(out)


class Bits:
    def __init__(self, data):
        self.d, self.p = data, 0

    def u(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.d[self.p >> 3] >> (7 - (self.p & 7))) & 1)
            self.p += 1
        return v

    def ue(self):
        z = 0
        while self.u(1) == 0:
            z += 1
        return (1 << z) - 1 + self.u(z)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)

    def more(self):
        last = len(self.d) * 8 - 1
        while last >= 0 and not (self.d[last >> 3] >> (7 - (last & 7))) & 1:
            last -= 1
        return self.p < last


def parse_sps(r):
    b, s = Bits(r), {}
    s["profile_idc"] = b.u(8); b.u(16)
    s["sps_id"] = b.ue()
    s["chroma_format_idc"], s["bit_depth_luma_minus8"], s["bit_depth_chroma_minus8"] = 1, 0, 0
    if s["profile_idc"] in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        s["chroma_format_idc"] = b.ue()
        if s["chroma_format_idc"] == 3:
            b.u(1)
        s["bit_depth_luma_minus8"] = b.ue(); s["bit_depth_chroma_minus8"] = b.ue()
        b.u(1)
        s["seq_scaling_matrix"] = b.u(1)
        if s["seq_scaling_matrix"]:      # skip the lists (7.3.2.1.1.1)
            for i in range(8 if s["chroma_format_idc"] != 3 else 12):
                if b.u(1):
                    last = nxt = 8
                    for _ in range(16 if i < 6 else 64):
                        if nxt:
                            nxt = (last + b.se() + 256) % 256
                        last = nxt or last
    s["log2_max_frame_num_minus4"] = b.ue()
    s["poc_type"] = b.ue()
    s["delta_pic_order_always_zero"] = 0
    if s["poc_type"] == 0:
        s["log2_max_poc_lsb_minus4"] = b.ue()
    elif s["poc_type"] == 1:
        s["delta_pic_order_always_zero"] = b.u(1)
        b.se(); b.se()
        for _ in range(b.ue()):
            b.se()
    s["num_ref_frames"] = b.ue()
    b.u(1)
    s["width_mbs_minus1"] = b.ue()
    s["height_map_units_minus1"] = b.ue()
    s["frame_mbs_only"] = b.u(1)
    s["mb_adaptive_ff"] = b.u(1) if not s["frame_mbs_only"] else 0
    s["direct_8x8_inference"] = b.u(1)
    s["crop"] = [b.ue() for _ in range(4)] if b.u(1) else [0, 0, 0, 0]   # left right top bottom
    return s


def parse_pps(r):
    b, p = Bits(r), {}
    p["pps_id"] = b.ue(); p["sps_id"] = b.ue()
    p["entropy"] = b.u(1); p["bottom_field_pic_order"] = b.u(1)
    if b.ue():
        raise NotImplementedError("slice groups")
    p["num_ref_idx_l0_minus1"] = b.ue(); p["num_ref_idx_l1_minus1"] = b.ue()
    p["weighted_pred"] = b.u(1); p["weighted_bipred_idc"] = b.u(2)
    p["pic_init_qp_minus26"] = b.se(); b.se()
    p["chroma_qp_index_offset"] = b.se()
    p["deblocking_filter_control_present"] = b.u(1)
    p["constrained_intra_pred"] = b.u(1)
    p["redundant_pic_cnt_present"] = b.u(1)
    p["transform_8x8_mode"], p["second_chroma_qp_index_offset"] = 0, p["chroma_qp_index_offset"]
    if b.more():
        p["transform_8x8_mode"] = b.u(1)
        if b.u(1):
            raise NotImplementedError("PPS scaling matrix")
        p["second_chroma_qp_index_offset"] = b.se()
    return p


def parse_pred_weight_table(src, sps, h, st):
    src.ue()
    if sps["chroma_format_idc"]:
        src.ue()
    for lst in range(2 if st == 1 else 1):
        for _ in range(h[f"num_ref_idx_l{lst}_minus1"] + 1):
            if src.u(1):
                src.se(); src.se()
            if sps["chroma_format_idc"] and src.u(1):
                for _ in range(4):
                    src.se()


def parse_slice_header(src, sps, pps, nal_type, nal_ref_idc, hook=None, wtable=None):
    """src: object with u(n), ue(), se() (software Bits or the hardware reader).
    hook(h) runs where LDVT programs the picture (reference lists, SPS/PPS/
    SHDR_1) and must consume ref_pic_list_modification(): the hardware parses
    it itself (AVC_VLD +0x22c); the software path parses it here."""
    h = {}
    h["first_mb"] = src.ue()
    h["slice_type"] = src.ue()
    st = h["slice_type"] % 5
    h["pps_id"] = src.ue()
    h["frame_num"] = src.u(sps["log2_max_frame_num_minus4"] + 4)
    h["field_pic"] = h["bottom_field"] = 0
    if not sps["frame_mbs_only"]:
        h["field_pic"] = src.u(1)
        if h["field_pic"]:
            h["bottom_field"] = src.u(1)
    if nal_type == 5:
        h["idr_pic_id"] = src.ue()
    h["poc_lsb"], h["delta_poc_bottom"] = 0, 0
    if sps["poc_type"] == 0:
        h["poc_lsb"] = src.u(sps["log2_max_poc_lsb_minus4"] + 4)
        if pps["bottom_field_pic_order"] and not h["field_pic"]:
            h["delta_poc_bottom"] = src.se()
    if sps["poc_type"] == 1 and not sps["delta_pic_order_always_zero"]:
        raise NotImplementedError("POC type 1")
    if pps["redundant_pic_cnt_present"]:
        src.ue()
    h["direct_spatial"] = src.u(1) if st == 1 else 0
    h["num_ref_idx_l0_minus1"] = pps["num_ref_idx_l0_minus1"]
    h["num_ref_idx_l1_minus1"] = pps["num_ref_idx_l1_minus1"] if st == 1 else 0
    if st in (0, 1, 3):
        if src.u(1):
            h["num_ref_idx_l0_minus1"] = src.ue()
            if st == 1:
                h["num_ref_idx_l1_minus1"] = src.ue()
    if hook:
        hook(h)
    else:
        for _ in range({0: 1, 3: 1, 1: 2}.get(st, 0)):
            if src.u(1):
                while src.ue() != 3:
                    src.ue()
    if (pps["weighted_pred"] and st in (0, 3)) or (pps["weighted_bipred_idc"] == 1 and st == 1):
        if wtable:
            wtable(h)     # the hardware parses pred_weight_table()
        else:
            parse_pred_weight_table(src, sps, h, st)
    if nal_ref_idc:
        if nal_type == 5:
            h["no_output_of_prior_pics"] = src.u(1)
            h["long_term_reference"] = src.u(1)
        elif src.u(1):
            h["mmco"] = []
            while True:
                op = src.ue()
                if op == 0:
                    break
                args = [src.ue() for _ in range({1: 1, 2: 1, 3: 2, 6: 1, 4: 1}.get(op, 0))]
                h["mmco"].append([op] + args)
    h["cabac_init_idc"] = src.ue() if pps["entropy"] and st in (0, 1, 3) else 0
    h["slice_qp_delta"] = src.se()
    h["disable_deblocking"], h["alpha_div2"], h["beta_div2"] = 0, 0, 0
    if pps["deblocking_filter_control_present"]:
        h["disable_deblocking"] = src.ue()
        if h["disable_deblocking"] != 1:
            h["alpha_div2"] = src.se(); h["beta_div2"] = src.se()
    return h


# ------------------------------------------------------------ hardware bit reader
class HwBits:
    """The AVC VLD barrel shifter: AVC_VLD +0 + 4n returns the 32-bit window
    and shifts it by n bits; +0x23c / +0x240 return the next ue(v) / se(v)."""

    def __init__(self, v):
        self.v = v

    def u(self, n):
        if n == 0:
            return 0
        val = self.v.r("avld", 0) >> (32 - n)
        self.v.r("avld", 4 * n)
        return val

    def ue(self):
        return self.v.r("avld", 0x23c)

    def se(self):
        x = self.v.r("avld", 0x240)
        return x - (1 << 32) if x & 0x80000000 else x


# ------------------------------------------------------------ decoder sequences
def reset_hw(v):
    """MT6789 H264_HAL_ResetHW (UFO off); LDVT vVDecAVCResetHW plus the
    SoC's power-down/DCM defaults."""
    v.w("sys", 0x0, 1, "vdec cken")
    v.w("misc", 0xf4, 0)
    if v.r("vld", 0xf4) & (1 << 15):
        v.poll("vld", 0xf4, 1, 1)
    v.w("vld", 0x108, 0x101, "VLD soft reset")
    v.w("misc", 0x84, 2, "SYS_CLK_SEL")
    v.rmw("misc", 0x0, ~0xff400000 & 0xffffffff, 0x801ff0, "PDN_CTRL")
    v.w("misc", 0xc8, 0xfff7)
    v.w("misc", 0xcc, 0x51e30182)
    v.w("misc", 0x178, 0xfffffe60)
    v.w("misc", 0x84, 2)
    v.w("vld", 0x108, 0, "VLD reset release")
    v.w("sys", 0x18, 1)
    v.w("misc", 0xec, 1)
    v.w("misc", 0x4, 0x10)


def init_barrel_shifter(v, fifo, size, rd, pred):
    """MT6789 InitH264BarrelShift + InitH264BarrelShifter (LDVT
    fgInitH264BarrelShift1 / fgH264VLDInitBarrelShifter). rd: 16-byte
    aligned read pointer (bus address)."""
    assert rd & 0xf == 0
    v.w("vld", 0xc0, 1 << 18, "RDY_SWITCH: ready to RISC")
    v.w("avld", 0x84, 0x6600e007, "AVLD_CTRL")
    v.rmw("vldtop", 0x54, 0, 1, "DEC_CYCLE_EN")
    v.w("mc", 0x24, 6, "MC_OPBUF")
    v.w("vld", 0xb4, fifo >> 6, "VSTART")
    v.w("vld", 0xb8, (fifo + size + 0x180) >> 6, "VEND")
    v.rmw("vld", 0xec, 0, 0x10000000)
    v.w("vldtop", 0x28, pred, "PRED_ADDR")
    v.w("avld", 0x28c, 1, "RESET_SUM on")
    v.w("avld", 0x28c, 0, "RESET_SUM off")
    if v.r("vld", 0xf4) & (1 << 15):
        v.poll("vld", 0xf4, 1, 1)
    v.rmw("vld", 0x110, 0, 1, "WPTR clear process")
    v.w("vld", 0xb0, rd, "RPTR")
    v.w("vld", 0xb0, rd, "RPTR")
    v.w("vld", 0x110, fifo + size, "WPTR")
    v.w("avld", 0x28c, 1, "RESET_SUM on")
    v.w("vld", 0x108, 0x100)
    v.w("vld", 0x108, 0)
    v.w("vld", 0xcc, 0, "BS_SPEEDUP")
    v.w("vld", 0x8c, 1 << 20, "INIFET")
    v.poll("vld", 0xe8, 1, 1)
    v.w("vld", 0x8c, 1 << 23, "INIBR")
    v.w("avld", 0x28c, 0, "RESET_SUM off")


class Pic:
    """A decoded picture in a DPB slot: frame buffer + MV buffer."""

    def __init__(self, slot, fb, mvb, cb=None, ysize=0):
        self.slot, self.fb, self.mvb, self.cb = slot, fb, mvb, cb
        self.c_lo = cb.lo if cb else fb.lo + ysize    # chroma: own buffer or after luma
        self.frame_num = self.poc = 0


def decode_slice(v, ctx, nal, cur, dpb, first, pic_data=None):
    """Program and run one slice. ctx: stream state (sps, pps, buffers,
    geometry); cur: the Pic to decode into; dpb: reference Pics (short-term,
    frames); first: the picture's first slice (POC, buffer setup, hardware
    reset, barrel shifter at pic_data = all the picture's slice NALs). Later
    slices continue in the same bitstream: the bit reader is scanned to the
    next start code, as LDVT does; a reset or re-init would restart the
    MC/PP at macroblock 0."""
    sps, pps = ctx["sps"], ctx["pps"]
    W, H, ysize = ctx["W"], ctx["H"], ctx["ysize"]
    bs, pred, vldw, ppw = ctx["bs"], ctx["pred"], ctx["vldw"], ctx["ppw"]
    nal_ref_idc, nal_type = (nal[0] >> 5) & 3, nal[0] & 0x1f
    swh = parse_slice_header(Bits(rbsp(nal[1:])), sps, pps, nal_type, nal_ref_idc)
    st = swh["slice_type"] % 5
    max_frame_num = 1 << (sps["log2_max_frame_num_minus4"] + 4)

    # POC (8.2.1), frames only
    if not first:
        top, bot = cur.tpoc, cur.bpoc
    elif sps["poc_type"] == 0:
        max_lsb = 1 << (sps["log2_max_poc_lsb_minus4"] + 4)
        if nal_type == 5:
            ctx["prev_msb"] = ctx["prev_lsb"] = 0
        lsb, pl, pm = swh["poc_lsb"], ctx["prev_lsb"], ctx["prev_msb"]
        msb = pm + max_lsb if lsb < pl and pl - lsb >= max_lsb // 2 else \
            pm - max_lsb if lsb > pl and lsb - pl > max_lsb // 2 else pm
        top = msb + lsb
        bot = top + swh["delta_poc_bottom"]
        if nal_ref_idc:
            ctx["prev_msb"], ctx["prev_lsb"] = msb, lsb
    elif sps["poc_type"] == 2:
        if nal_type == 5:
            off = 0
        elif ctx["prev_frame_num"] > swh["frame_num"]:
            off = ctx["prev_off"] + max_frame_num
        else:
            off = ctx["prev_off"]
        top = bot = 0 if nal_type == 5 else 2 * (off + swh["frame_num"]) - (0 if nal_ref_idc else 1)
        ctx["prev_off"], ctx["prev_frame_num"] = off, swh["frame_num"]
    else:
        raise NotImplementedError("POC type 1")
    if first:
        cur.frame_num, cur.tpoc, cur.bpoc, cur.poc = swh["frame_num"], top, bot, min(top, bot)

    # P list 0 (8.2.4.2.1): short-term frames by descending PicNum
    for r in dpb:
        r.pic_num = r.frame_num - max_frame_num if r.frame_num > swh["frame_num"] else r.frame_num
    l0 = sorted(dpb, key=lambda r: -r.pic_num) if st in (0, 3) else []
    b0 = b1 = []
    if st == 1:   # 8.2.4.2.3, short-term frames
        before = sorted([r for r in dpb if r.poc < min(top, bot)], key=lambda r: -r.poc)
        after = sorted([r for r in dpb if r.poc > min(top, bot)], key=lambda r: r.poc)
        b0, b1 = before + after, after + before
        if len(b1) > 1 and b1 == b0:
            b1 = [b1[1], b1[0]] + b1[2:]

    start = 0x40
    if first:
        bs.clear()
        bs.fill(pic_data or nal, start)
    if first:
        for b in (pred, vldw, ppw):
            b.clear()
        cur.fb.clear(0x5a)
        if cur.cb:
            cur.cb.clear(0x5a)
        cur.mvb.clear()

    hw = HwBits(v)
    mode = os.environ.get("VDEC_SLICE", "once")
    if not first and mode == "reset":
        # as the stock library's handleSLICENALU: full reset and bit reader
        # init for every slice NAL
        nxt = start + len(pic_data.split(nal)[0])
        reset_hw(v)
        v.w("misc", 0x160, 0x65ff10, "InitVDecHW")
        v.w("avld", 0x280, ~((1 << 14) | (1 << 21)) & 0xffffffff, "ERR_MASK")
        init_barrel_shifter(v, bs.lo, bs.size - 0x200, bs.lo + nxt, pred.lo)
    elif first:
        reset_hw(v)
        v.w("misc", 0x160, 0x65ff10, "InitVDecHW")
        v.w("avld", 0x280, ~((1 << 14) | (1 << 21)) & 0xffffffff, "ERR_MASK")
        init_barrel_shifter(v, bs.lo, bs.size - 0x200, bs.lo + start, pred.lo)
    elif mode == "reinit":
        # the bit reader reads 0 after a slice: point it at the next slice
        # (its NAL header, 16-byte aligned) without resetting the decoder
        nxt = start + len(pic_data.split(nal)[0])
        assert pic_data[nxt - start:nxt - start + len(nal)] == nal
        pad = (16 - nxt % 16) % 16
        if pad:   # move this NAL to an aligned offset (zero-filled gap)
            raise NotImplementedError("unaligned slice")
        srst = int(os.environ.get("VDEC_SLICE_SRST", "0x101"), 0)
        if srst:
            v.w("vld", 0x108, srst, "VLD soft reset (next slice)")
            v.w("vld", 0x108, 0)
        init_barrel_shifter(v, bs.lo, bs.size - 0x200, bs.lo + nxt, pred.lo)
    else:
        # LDVT u4VDEC_HAL_H264_GetStartCode, bitwise in case the slice data
        # ended unaligned; hand the bit reader back to the CPU first
        v.w("vld", 0xc0, 1 << 18, "RDY_SWITCH: ready to RISC")
        for n in range(1 << 16):
            if v.r("avld", 0) >> 8 == 1 and not v.r("avld", 0x84) >> 31:
                break
            v.r("avld", 4)
        else:
            raise RuntimeError("no start code after the slice")
        hw.u(24)
    hdr = hw.u(8)
    assert hdr == nal[0], f"NAL header via VLD {hdr:#x} != {nal[0]:#x}"

    def program(h):
        # vPrepareRefPiclist: P list, current POC
        for item in filter(None, os.environ.get("VDEC_MCX", "").split(",")):
            # experiment: "off=val" writes, "off:bits" sets bits (MC block)
            if ":" in item:
                o, bit = (int(x, 0) for x in item.split(":"))
                v.rmw("mc", o, 0, bit, "experiment")
            else:
                o, val = (int(x, 0) for x in item.split("="))
                v.w("mc", o, val, "experiment")
        v.w("mc", 0x564, 0, "P_LIST0_FLD")
        v.w("avld", 0x228, 1, "RESET_PIC_NUM")
        v.poll("avld", 0x228, 1, 0)
        v.w("avld", 0xa0, max_frame_num, "MAX_PIC_NUM")
        v.w("avld", 0xa4, h["frame_num"], "CUR_PIC_NUM")
        for i, r in enumerate(l0):
            v.w("mc", 0x3dc + 4 * i, r.fb.lo, f"P_LIST0[{i}] Y")
            v.w("mc", 0xb60 + 4 * i, r.c_lo, f"P_LIST0[{i}] C (MT6789)")
            v.w("avld", 0xa8 + 4 * i, r.pic_num & 0x7ffff, f"REORD_P0_RPL[{i}]")
            para = (1 << 21 if r.tpoc <= r.bpoc else 0)
            v.w("mv", 8 * i, para | (2 * r.slot) << 22, f"P_REF_PARA[{i}] top")
            v.w("mv", 8 * i + 4, para | (2 * r.slot + 1) << 22, f"P_REF_PARA[{i}] bottom")
        v.w("mc", 0x568, 0, "B_LIST0_FLD")
        v.w("mc", 0x56c, 0, "B_LIST1_FLD")
        for i, (r0, r1) in enumerate(zip(b0, b1)):
            for lst, r, y, c, rpl, para in ((0, r0, 0x45c, 0xbe0, 0x128, 0x80),
                                            (1, r1, 0x4dc, 0xc60, 0x1a8, 0x100)):
                v.w("mc", y + 4 * i, r.fb.lo, f"B_LIST{lst}[{i}] Y")
                v.w("mc", c + 4 * i, r.c_lo, f"B_LIST{lst}[{i}] C (MT6789)")
                v.w("avld", rpl + 4 * i, r.pic_num & 0x7ffff, f"REORD_B{lst}_RPL[{i}]")
                o = (1 << 21) if r.tpoc <= r.bpoc else 0
                v.w("mv", para + 8 * i, o | (2 * r.slot) << 22 | (r.tpoc & 0x3ffff), f"B{lst}_REF_PARA[{i}] top")
                v.w("mv", para + 8 * i + 4, o | (2 * r.slot + 1) << 22 | (r.bpoc & 0x3ffff),
                    f"B{lst}_REF_PARA[{i}] bottom")
            v.w("mv", 0x180 + 8 * i, r1.mvb.lo >> 4, f"B1_REF_ADDR[{i}] (co-located MVs)")
            v.w("mv", 0x180 + 8 * i + 4, (r1.mvb.lo >> 4) + 4)
        v.w("mv", 0x204, top & 0x3ffff, "CURR_TFLD_POC")
        v.w("mv", 0x208, bot & 0x3ffff, "CURR_BFLD_POC")
        v.w("mv", 0x200, min(top, bot) & 0x3ffff, "CURR_POC")
        # SPS / PPS / SHDR_1
        spsr = (sps["chroma_format_idc"] & 3) | (sps["log2_max_frame_num_minus4"] & 0xf) << 2 \
            | (sps["poc_type"] & 3) << 6 | (sps.get("log2_max_poc_lsb_minus4", 0) & 0xf) << 8 \
            | sps["delta_pic_order_always_zero"] << 12 | (sps["num_ref_frames"] & 0x1f) << 13 \
            | sps["frame_mbs_only"] << 18 | sps["mb_adaptive_ff"] << 19 \
            | sps["direct_8x8_inference"] << 20 | 1 << 21
        v.w("avld", 0x88, spsr, "SPS")
        v.w("vldtop", 0x68, sps["height_map_units_minus1"] << 16 | sps["width_mbs_minus1"], "PIC_MB_SIZE_M1")
        ppsr = pps["entropy"] | pps["bottom_field_pic_order"] << 1 | pps["weighted_pred"] << 2 \
            | (pps["weighted_bipred_idc"] & 3) << 3 | (pps["pic_init_qp_minus26"] & 0x3f) << 5 \
            | (pps["chroma_qp_index_offset"] & 0x1f) << 11 \
            | pps["deblocking_filter_control_present"] << 16 | pps["constrained_intra_pred"] << 17 \
            | pps["transform_8x8_mode"] << 18 | (pps["second_chroma_qp_index_offset"] & 0x1f) << 19
        v.w("avld", 0x90, ppsr, "PPS_1")
        v.w("avld", 0x94, pps["num_ref_idx_l0_minus1"] | pps["num_ref_idx_l1_minus1"] << 5, "PPS_2")
        sh = (h["first_mb"] & 0x1fff) | (h["slice_type"] & 0xf) << 13 | h["field_pic"] << 17 \
            | h["bottom_field"] << 18 | h["direct_spatial"] << 19 \
            | (h["num_ref_idx_l0_minus1"] & 0x1f) << 20 | (h["num_ref_idx_l1_minus1"] & 0x1f) << 25
        v.rmw("avld", 0x8c, 0x1ffff, sh & 0x1fff, "PIC_SIZE: first MB")
        v.rmw("avld", 0x98, 0xffffe000, sh & 0xffffe000, "SHDR_1")
        if h["slice_type"] % 5 in (0, 1, 3):
            v.w("avld", 0x22c, 1, "RPL_REORD: hardware parses the list modification")
            v.poll("avld", 0x22c, 0xffffffff, 1)

    def wtable(h):
        v.rmw("misc", 0xf0, 0, 1, "PredWeightTable")
        v.w("avld", 0x230, 1, "WEIGHT_PRED_TBL: hardware parses pred_weight_table")
        v.poll("avld", 0x230, 0xffffffff, 1)

    hwh = parse_slice_header(hw, sps, pps, nal_type, nal_ref_idc, hook=program, wtable=wtable)
    assert hwh == swh, f"hardware {hwh} != software {swh}"

    # SetRegBeforeTrigDecode (LDVT) / H264_HAL_DecStart (MT6789)
    mbs = (W // 16) * (H // 16)
    fb, mvb = cur.fb, cur.mvb
    swap = int(os.environ.get("VDEC_SWAP", "0"), 0)
    v.w("mc", 0x90, swap, "ADDRSWAP")
    v.w("vldtop", 0x58, 0xffffffff, "BUSY_THRESHOLD")
    v.w("mc", 0x208, W, "UMV_PIC_WIDTH")
    v.w("mc", 0x20c, H, "UMV_PIC_HEIGHT")
    v.w("misc", 0x4, 0x10)
    v.w("vldtop", 0x70, W | H << 16, "PIC_PIX_SIZE")
    v.w("avld", 0x280, 0x7fffbcb7, "ERR_MASK (MT6789)")
    v.w("avld", 0x26c, 0x7fffbcb7)
    v.w("mc", 0x220, 1, "PP_ENABLE")
    v.w("mc", 0x224, fb.lo >> 9, "PP_Y_ADDR")
    v.w("mc", 0x228, cur.c_lo >> 8, "PP_C_ADDR")
    v.w("mc", 0x250, 1, "PP_WB_BY_POST")
    v.w("mc", 0x238, 3, "PP_DBLK_MODE Y|C")
    v.w("mc", 0x260, (W + 15) // 16 - 1, "PP_X_RANGE")
    v.w("mc", 0x264, (H + 15) // 16 - 1, "PP_Y_RANGE")
    stride_mb = (W + 63) // 64 * 4      # MM21 buffers: 64-pixel aligned rows
    # PP_MB_WIDTH = output stride, PIC_W_MB = reference stride, in MBs
    # (measured 2026-11-18 at 176 pixels)
    v.w("mc", 0x22c, int(os.environ.get("VDEC_PPW", str(stride_mb))), "PP_MB_WIDTH")
    v.w("mc", 0x5e4, 0x20000, "MODE_CTL")
    v.w("mc", 0x560, fb.lo, "Y_OUT_ADDR")
    v.w("mc", 0x55c, (cur.c_lo - fb.lo) & 0xffffffff, "CBCR_OFFSET")
    v.w("mc", 0x980, int(os.environ.get("VDEC_PICWMB", str(stride_mb))), "PIC_W_MB")
    # YC_SEP: reference chroma from the C tables (+0xb60/+0xbe0/+0xc60), not
    # luma + CBCR_OFFSET (measured 2026-11-18 with separate chroma buffers)
    v.rmw("mc", 0xb5c, 0, 1, "YC_SEP")
    v.w("avld", 0x2c8, 0xf900a03b, "RM03R (MT6789)")
    v.w("avld", 0x2d0, 0x8009101)
    v.w("avld", 0x2b4, 0xffffffff)
    v.w("avld", 0x2b8, 0xffffffff)
    v.w("mv", 0x20c, mvb.lo >> 4, "AMV_WR_ADDR")
    shdr2 = (swh["slice_qp_delta"] & 0x7f) | (swh["disable_deblocking"] & 3) << 7 \
        | (swh["alpha_div2"] & 0xf) << 9 | (swh["beta_div2"] & 0xf) << 13 \
        | (nal_ref_idc & 3) << 17 | (nal_type == 5) << 19 | (swh["cabac_init_idc"] & 3) << 20
    v.w("avld", 0x9c, shdr2, "SHDR_2")
    if pps["entropy"]:
        v.w("avld", 0x234, 1, "INIT_CTX_SRAM")
    v.rmw("mc", 0x5e4, 0, 1 << 12)
    v.rmw("mc", 0x920, 0, 0x01000000)
    # NBM_CTRL[2:0] tells the MC how references are laid out: 3 and 4 give
    # bit-exact P frames with the MM21 output (0-2, 5-7 don't); MC +0x90
    # doesn't matter for this (measured 2026-11-18)
    v.rmw("mc", 0x768, 7, int(os.environ.get("VDEC_NBM", "4"), 0), "NBM_CTRL")
    v.rmw("misc", 0xf0, 1 if W >= 176 else 0, 0 if W >= 176 else 1, "LAT_BUF_BYPASS")
    v.w("vldtop", 0x6c, mbs, "TOTAL_MBS_IN_PIC")
    v.w("vldtop", 0x50, 0xffffffff, "TIMEOUT_THD")
    v.w("mc", 0xa20, vldw.lo, "VLD_WRAPPER")
    v.w("mc", 0xa24, ppw.lo, "PP_WRAPPER")
    v.w("avld", 0x2d0, 0x8001201)
    v.w("avld", 0x2d4, 0x204008)
    v.w("misc", 0x160, 0x1eff10)
    v.rmw("pp", 0xb80, 0, 0x1000)
    if "VDEC_INTCFG" in os.environ:
        v.w("misc", 0xa4, int(os.environ["VDEC_INTCFG"], 0), "INT_CFG (experiment)")
    v.w("misc", 0xa4, v.r("misc", 0xa4) | 1 << 12, "INT_CFG: clear the done flag (W1C)")
    t0 = time.monotonic()
    v.w("avld", 0x238, 1, "AVLD_PROC: start")
    res = {"type": "PBISS"[st] if st < 5 else st, "frame_num": swh["frame_num"], "poc": cur.poc,
           "refs": [r.slot for r in l0] or [[r.slot for r in b0], [r.slot for r in b1]]}
    try:
        # AVC_VLD +0x278 bit 31: picture finished (all slices). MISC
        # INT_CFG bit 12 (write 1 to clear) and +0x278 bit 0 are set at the
        # end of the first slice already, while the hardware goes on with
        # the picture's later slices (measured 2026-11-18).
        t_end = time.monotonic() + 1.0
        while not v.r("avld", 0x278) & (1 << 31):
            if time.monotonic() > t_end:
                raise TimeoutError
        res["state"] = hex(v.r("avld", 0x278))
        res["finished"] = True
    except TimeoutError:
        res["finished"] = False
    res["ms"] = round((time.monotonic() - t0) * 1000, 2)
    for name, blk, off in (("err_msg", "avld", 0x270), ("err_acc", "avld", 0x284),
                           ("mbx", "mc", 0x28), ("mby", "mc", 0x2c), ("int_cfg", "misc", 0xa4)):
        res[name] = hex(v.r(blk, off))
    return res, swh


def decode_stream(path, out, nmax=8):
    data = open(path, "rb").read()
    ctx = {"prev_msb": 0, "prev_lsb": 0, "prev_off": 0, "prev_frame_num": 0}
    pics = []
    for off, nal in nals(data):
        t = nal[0] & 0x1f
        if t == 7:
            ctx["sps"] = parse_sps(rbsp(nal[1:]))
        elif t == 8:
            ctx["pps"] = parse_pps(rbsp(nal[1:]))
        elif t in (1, 5):
            if Bits(rbsp(nal[1:])).ue() == 0 or not pics:   # first_mb_in_slice
                pics.append([nal])
            else:
                pics[-1].append(nal)
    sps = ctx["sps"]
    if sps["chroma_format_idc"] != 1 or sps["bit_depth_luma_minus8"] or not sps["frame_mbs_only"]:
        raise NotImplementedError("only 8-bit 4:2:0 progressive")
    W = (sps["width_mbs_minus1"] + 1) * 16
    H = (sps["height_map_units_minus1"] + 1) * 16
    ysize = ((W + 63) // 64 * 64) * ((H + 31) // 32 * 32)
    ctx.update(W=W, H=H, ysize=ysize)
    nslots = sps["num_ref_frames"] + 1
    v = Vdec()
    v.power(True)
    frames, results = bytearray(), []
    try:
        ctx["bs"], ctx["pred"] = v.buf(0, 1 << 20), v.buf(1, 64 << 10)
        ctx["vldw"], ctx["ppw"] = v.buf(2, 64 << 10), v.buf(3, 128 << 10)
        base = int(os.environ.get("VDEC_BUFBASE", "4"))   # fresh buffers for a bigger stream
        mvsize = max(64 << 10, (W // 16) * (H // 16) * 64)
        if os.environ.get("VDEC_SPLITC") == "1":
            # chroma in separate buffers (as V4L2's two-plane MM21), allocated
            # in reverse so that every slot has a different Y-to-C distance
            ys, mvs = [], []
            for k in range(nslots):     # buf() allocates indexes in order
                ys.append(v.buf(base + 2 * k, ysize))
                mvs.append(v.buf(base + 1 + 2 * k, mvsize))
            cs = {k: v.buf(base + 2 * nslots + (nslots - 1 - k), ysize // 2)
                  for k in reversed(range(nslots))}
            slots = [Pic(k, ys[k], mvs[k], cs[k]) for k in range(nslots)]
            print("Y-to-C distances:", [hex((p.c_lo - p.fb.lo) & 0xffffffff) for p in slots])
        else:
            slots = [Pic(k, v.buf(base + 2 * k, ysize * 3 // 2), v.buf(base + 1 + 2 * k, mvsize),
                         ysize=ysize) for k in range(nslots)]
        dpb = []
        for i, slices in enumerate(pics[:nmax]):
            nal = slices[0]
            if nal[0] & 0x1f == 5:
                dpb = []
            cur = next(p for p in slots if p not in dpb)
            pic_data = bytearray(slices[0])
            for n in slices[1:]:
                pic_data += bytes((-(len(pic_data) + 0x40 + 4) % 16)) + b"\x00\x00\x00\x01" + n
            pic_data = bytes(pic_data)
            # One start per picture: with all slice NALs in the bitstream
            # buffer the hardware decodes the later slices (headers included)
            # by itself (measured 2026-11-18; starting it again per slice
            # re-decodes from that slice into macroblock 0).
            per_slice = os.environ.get("VDEC_SLICE") in ("reset", "reinit", "scan")
            for k, sl in enumerate(slices if per_slice else slices[:1]):
                r, hh = decode_slice(v, ctx, sl, cur, dpb, k == 0, pic_data)
                if k == 0:
                    res, h = r, hh
                    res["slices"] = 1
                else:
                    res["slices"] += 1
                    res["finished"] &= r["finished"]
                    res["ms"] = round(res["ms"] + r["ms"], 2)
            res["slices"] = len(slices)
            res["slot"] = cur.slot
            print(json.dumps(res), flush=True)
            results.append(res)
            if cur.cb:
                frames += cur.fb.mm[:ysize] + cur.cb.mm[:ysize // 2]
            else:
                frames += cur.fb.mm[:ysize * 3 // 2]
            if (nal[0] >> 5) & 3:
                if "mmco" in h:   # 8.2.5.4, short-term operations only
                    max_fn = 1 << (sps["log2_max_frame_num_minus4"] + 4)
                    for op, *args in h["mmco"]:
                        if op == 1:
                            pn = h["frame_num"] - (args[0] + 1)
                            for r in dpb:
                                rpn = r.frame_num - max_fn if r.frame_num > h["frame_num"] else r.frame_num
                                if rpn == pn:
                                    dpb.remove(r)
                                    break
                        elif op == 5:
                            dpb = []
                        else:
                            raise NotImplementedError(f"MMCO {op} (long-term)")
                dpb.append(cur)
                if "mmco" not in h and len(dpb) > sps["num_ref_frames"]:
                    dpb.pop(0)
    finally:
        v.power(False)
    open(out, "wb").write(frames)
    json.dump(dict(w=W, h=H, ysize=ysize, frames=len(results), results=results,
                   crop=sps["crop"],
                   sps=sps, pps=ctx["pps"],
                   trace=[(b, hex(o), hex(x), n) for b, o, x, n in v.trace]),
              open(out + ".json", "w"), indent=1)


def probe():
    v = Vdec()
    v.power(True)
    try:
        out = {}
        for blk, n in (("sys", 0x40), ("misc", 0x200), ("vld", 0x200), ("vldtop", 0x100),
                       ("avld", 0x300), ("mc", 0x100), ("mv", 0x100), ("pp", 0x40), ("top", 0x40)):
            out[blk] = v.dump(blk, n)
        print(json.dumps(out, indent=1))
    finally:
        v.power(False)


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        probe()
    elif sys.argv[1] == "h264":
        decode_stream(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 8)
    else:
        sys.exit(__doc__)
