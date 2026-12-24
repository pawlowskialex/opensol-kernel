#!/bin/sh
# Battery drain with a static picture at a fixed 120 Hz, a fixed 60 Hz and
# with VRR idle (the driver's lowest rate), from the pack gauge's current.
# The picture is vrr-kms's (white with a bar) on a text VT, so the compositor
# is out of the way and the three cases differ only in the refresh.
#
#   scripts/tools/vrr-power.sh [seconds per phase, default 60] [rounds, default 2]
#
# The tablet must be on battery. Result: out/power/vrr-<date>.tsv and a
# summary per case (mean of the samples after the first 15 s of each phase).
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
secs=${1:-60} rounds=${2:-2}
dc1() { "$here/scripts/dc1" "$@"; }
[ -x "$here/out/vrr-kms" ] || "$here/scripts/tools/vrr-kms/build.sh"
dc1 'cat > /var/tmp/vrr-kms.new && chmod +x /var/tmp/vrr-kms.new && mv /var/tmp/vrr-kms.new /var/tmp/vrr-kms' < "$here/out/vrr-kms"
dc1 'grep -q 0 /sys/class/power_supply/mt6375-charger/online' ||
    { echo "the charger is online: unplug the tablet first" >&2; exit 1; }
dc1 "cat > /var/tmp/vrr-power-run.sh" <<EOF2
#!/bin/sh
g=/sys/class/power_supply/bq78z100-0
out=/var/tmp/vrr-power.tsv
printf 'phase\tround\tt\tcurrent_uA\tvoltage_uV\tte_hz\n' > \$out
vt=\$(fgconsole); chvt 3; sleep 1
r=1
while [ \$r -le $rounds ]; do
    for phase in fixed120 vrr fixed60; do
        case \$phase in
            fixed120) args="-n -r 120" ;;
            fixed60) args="-n -r 60" ;;
            vrr) args="-r 120" ;;
        esac
        /var/tmp/vrr-kms \$args idle:$secs > /dev/null 2>&1 &
        pid=\$!
        t=0
        while kill -0 \$pid 2>/dev/null; do
            sleep 3; t=\$((t + 3))
            te=\$(timeout 1 gpiomon -c gpiochip0 -e rising 83 2>/dev/null | wc -l)
            printf '%s\t%s\t%s\t%s\t%s\t%s\n' \$phase \$r \$t "\$(cat \$g/current_now)" "\$(cat \$g/voltage_now)" \$te >> \$out
        done
        wait \$pid
    done
    r=\$((r + 1))
done
chvt \$vt
echo done > \$out.done
EOF2
dc1 "sudo rm -f /var/tmp/vrr-power.tsv /var/tmp/vrr-power.tsv.done; sudo systemd-run --quiet --unit=vrr-power-\$\$ sh /var/tmp/vrr-power-run.sh && echo started"
sleep $(( rounds * 3 * (secs + 3) ))
until dc1 'test -e /var/tmp/vrr-power.tsv.done' 2>/dev/null; do sleep 10; done
mkdir -p "$here/out/power"
f="$here/out/power/vrr-$(date +%Y%m%d-%H%M).tsv"
dc1 'cat /var/tmp/vrr-power.tsv' > "$f"
python3 - "$f" <<'P'
import collections, statistics, sys
by = collections.defaultdict(list)
for l in list(open(sys.argv[1]))[1:]:
    ph, rnd, t, cur, volt, te = l.split("\t")
    if int(t) > 15:
        by[ph, rnd].append((abs(int(cur)) * int(volt) / 1e12, int(te)))
tot = collections.defaultdict(list)
for (ph, rnd), v in sorted(by.items()):
    w = statistics.mean(x[0] for x in v)
    tot[ph].append(w)
    print(f"{ph:9s} round {rnd}: {w:.3f} W over {len(v)} samples, panel {statistics.median(x[1] for x in v)} Hz")
for ph, v in tot.items():
    print(f"{ph:9s} mean {statistics.mean(v):.3f} W")
print(sys.argv[1])
P
