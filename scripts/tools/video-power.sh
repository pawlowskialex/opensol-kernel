#!/bin/sh
# Battery drain during hardware video playback vs. the idle GNOME desktop,
# screen on, from the pack gauge.
#
#   scripts/tools/video-power.sh [seconds per phase, default 180] [rounds, default 2] [sink]
#
# Alternates "desktop" (screen on, nothing moving) and "video" (a 1080p30
# H.264 stream decoded by v4l2slh264dec, looped, fullscreen in waylandsink)
# so slow drift of the gauge hits both alike. sink = "dmabuf" (default:
# zero-copy, the decoder's MM21 buffers go to the compositor) or "sysmem"
# (videoconvert to linear NV12 on the CPU). GNOME's idle blanking/locking is
# inhibited for the run (gnome-session-inhibit). The tablet must be on
# battery and the session unlocked. Result: out/power/video-<date>.tsv, a
# summary per phase (samples after the first 40 s of each phase: the gauge
# settles slowly) and the playback's rendered/dropped frame counts.
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
secs=${1:-180} rounds=${2:-2} sink=${3:-dmabuf}
dc1() { "$here/scripts/dc1" "$@"; }
dc1 'grep -q 0 /sys/class/power_supply/mt6375-charger/online' ||
    { echo "the charger is online: unplug the tablet first" >&2; exit 1; }
case $sink in
    dmabuf) conv="" ;;
    sysmem) conv="video/x-raw ! videoconvert ! video/x-raw,format=NV12 !" ;;
    *) echo "sink: dmabuf or sysmem" >&2; exit 1 ;;
esac
dc1 "cat > /var/tmp/video-power-run.sh" <<EOF2
#!/bin/sh
export XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus WAYLAND_DISPLAY=wayland-0
g=/sys/class/power_supply/bq78z100-0
out=/var/tmp/video-power.tsv log=/var/tmp/video-power-gst.log
printf 'phase\tround\tt\tcurrent_uA\tvoltage_uV\tcpu_busy_pct\tgpu_hz\n' > \$out
: > \$log
cpu() { head -1 /proc/stat | awk '{t=0; for(i=2;i<=NF;i++) t+=\$i; print t, \$5+\$6}'; }
play() {  # loop the 10 s stream until killed
    while :; do
        gst-launch-1.0 -v filesrc location=/var/tmp/vdec/b1080.h264 ! h264parse ! v4l2slh264dec ! $conv \
            fpsdisplaysink video-sink="waylandsink fullscreen=true" text-overlay=false sync=true 2>&1 |
            grep last-message | tail -1 >> \$log
    done
}
r=1
while [ \$r -le $rounds ]; do
    for phase in desktop video; do
        pid=
        [ \$phase = video ] && { play & pid=\$!; }
        t=0; set -- \$(cpu)
        while [ \$t -lt $secs ]; do
            sleep 3; t=\$((t + 3))
            set -- \$(cpu) \$1 \$2
            busy=\$(awk "BEGIN{d=\$1-\$3; printf \"%.1f\", d ? 100*(1-(\$2-\$4)/d) : 0}")
            printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \$phase \$r \$t "\$(cat \$g/current_now)" "\$(cat \$g/voltage_now)" \
                \$busy "\$(cat /sys/class/devfreq/13000000.gpu/cur_freq 2>/dev/null)" >> \$out
            shift 2
        done
        if [ -n "\$pid" ]; then pkill -P \$pid; kill \$pid; pkill -f 'gst-launch-1.0 -v filesrc location=/var/tmp/vdec/b1080'; wait \$pid 2>/dev/null; fi
        sleep 2
    done
    r=\$((r + 1))
done
echo done > \$out.done
EOF2
dc1 "export XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus
     rm -f /var/tmp/video-power.tsv /var/tmp/video-power.tsv.done
     systemd-run --user --quiet --unit=video-power-\$\$ gnome-session-inhibit --inhibit idle --reason 'opensol power test' sh /var/tmp/video-power-run.sh && echo started"
sleep $(( rounds * 2 * (secs + 3) ))
until dc1 'test -e /var/tmp/video-power.tsv.done' 2>/dev/null; do sleep 10; done
mkdir -p "$here/out/power"
f="$here/out/power/video-$sink-$(date +%Y%m%d-%H%M).tsv"
dc1 'cat /var/tmp/video-power.tsv' > "$f"
dc1 'cat /var/tmp/video-power-gst.log' > "${f%.tsv}-gst.log"
python3 - "$f" <<'P'
import collections, statistics, sys
by = collections.defaultdict(list)
for l in list(open(sys.argv[1]))[1:]:
    ph, rnd, t, cur, volt, busy, gpu = l.rstrip("\n").split("\t")
    if int(t) > 40:
        by[ph, rnd].append((abs(int(cur)) * int(volt) / 1e12, float(busy), int(gpu or 0)))
tot = collections.defaultdict(list)
for (ph, rnd), v in sorted(by.items(), key=lambda k: (k[0][1], k[0][0])):
    w = statistics.mean(x[0] for x in v)
    tot[ph].append(w)
    print(f"{ph:8s} round {rnd}: {w:.3f} W, CPU {statistics.mean(x[1] for x in v):.1f} % of 8 cores, "
          f"GPU {statistics.median(x[2] for x in v) / 1e6:.0f} MHz ({len(v)} samples)")
for ph, v in tot.items():
    print(f"{ph:8s} mean {statistics.mean(v):.3f} W")
print(sys.argv[1])
P
tail -3 "${f%.tsv}-gst.log"
