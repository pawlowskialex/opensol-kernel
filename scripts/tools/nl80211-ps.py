#!/usr/bin/env python3
# Read-only: query 802.11 power-save state of an interface via nl80211.
import os, socket, struct, sys
NETLINK_GENERIC, GENL_ID_CTRL, CTRL_CMD_GETFAMILY = 16, 0x10, 3
CTRL_ATTR_FAMILY_ID, CTRL_ATTR_FAMILY_NAME = 1, 2
NL80211_CMD_GET_POWER_SAVE, NL80211_ATTR_IFINDEX, NL80211_ATTR_PS_STATE = 62, 3, 93
def attr(t, data):
    l = 4 + len(data)
    return struct.pack("HH", l, t) + data + b"\0" * ((4 - l % 4) % 4)
def attrs(buf):
    out, i = {}, 0
    while i + 4 <= len(buf):
        l, t = struct.unpack_from("HH", buf, i)
        if l < 4: break
        out[t & 0x3fff] = buf[i + 4:i + l]
        i += (l + 3) & ~3
    return out
s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
s.bind((0, 0))
def req(fam, cmd, payload):
    body = struct.pack("BBH", cmd, 1, 0) + payload
    s.send(struct.pack("IHHII", 16 + len(body), fam, 1, 1, 0) + body)
    r, off = s.recv(65536), 0
    while off + 16 <= len(r):
        l, typ = struct.unpack_from("IH", r, off)
        if typ == 2:
            err = struct.unpack_from("i", r, off + 16)[0]
            if err:
                sys.exit(f"netlink error {err}")
        elif typ == fam or cmd == CTRL_CMD_GETFAMILY:
            return attrs(r[off + 20:off + l])
        off += (l + 3) & ~3
    sys.exit("no reply")
fam = struct.unpack("H", req(GENL_ID_CTRL, CTRL_CMD_GETFAMILY, attr(CTRL_ATTR_FAMILY_NAME, b"nl80211\0"))[CTRL_ATTR_FAMILY_ID][:2])[0]
idx = socket.if_nametoindex(sys.argv[1] if len(sys.argv) > 1 else "wlan0")
a = req(fam, NL80211_CMD_GET_POWER_SAVE, attr(NL80211_ATTR_IFINDEX, struct.pack("I", idx)))
ps = struct.unpack("I", a[NL80211_ATTR_PS_STATE][:4])[0] if NL80211_ATTR_PS_STATE in a else None
print("power_save:", {0: "off", 1: "on"}.get(ps, ps))
