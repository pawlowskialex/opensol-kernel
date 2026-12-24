#!/usr/bin/env bash
# Boot slot b back to back (b -> b), unattended, to tell slot-switch failures
# from failures of the slot-b boot chain itself. See docs/tracing.md.
#
#   bb-trials.sh <out-name> <rounds> [--tries N] [--cmdline 'ARGS'] [--tag TAG]
#                [--stub /work/out/STUB.bin]
#
# Each round: from the proven slot a, stage <out-name> on slot b
# (dc1-test-kernel, padded DTB, stub, relocated ramoops like boot-trials.sh),
# armed with N tries (default 7; slot b is never marked successful),
# then reboot until LK falls back to slot a. Every slot-b boot is one row:
#   tries_left  slot b tries after this boot (LK spends one per attempt)
#   stub_count  the trace stub's entry counter (one per handover to the stub)
#   wdt         log-store wdt_status of this boot (0x2 reboot, 0x800 bite)
#   dram        warm (latch check) or cold (SRAM init) DRAM path this boot
#   panel_fail  "failed to initialize panel" count; te_2s TE (GPIO83) edges in
#               2 s (~236 at 60 Hz, both edges; 0 = dead panel)
# A failed slot-b attempt in between shows as tries dropping by 2, the stub
# counter jumping by 2 (failure after the handover), or a cold DRAM path /
# wdt 0x800 here. The archive of that boot holds the failed attempt's
# relocated console. Stop between boots with: touch out/trials/STOP
set -uo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
name=$1 rounds=$2; shift 2
tries=7 user="" tag=bb-$name stub=/work/out/dtbswap-trace-sw.bin
trace="ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000 ramoops.console_size=0x80000 ramoops.record_size=0x40000 ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000"
while [ $# -gt 0 ]; do
    case $1 in
        --tries) tries=$2; shift 2 ;;
        --cmdline) user=$2; shift 2 ;;
        --tag) tag=$2; shift 2 ;;
        --stub) stub=$2; shift 2 ;;
        *) echo "unknown arg $1" >&2; exit 2 ;;
    esac
done
cmdline="opensol-lk-eats-this $trace${user:+ $user}"
dc1() { "$here/scripts/dc1" "$@"; }
proven=7.2.0-rc5
log="$here/out/trials/$tag.tsv"; mkdir -p "$here/out/trials"
[ -f "$log" ] || printf 'round\tboot\tkernel\ttries_left\tstub_count\twdt\tdram\tuptime\tarchive\tpanel_fail\tte_2s\n' > "$log"

wait_ssh() {
    local end=$((SECONDS + $1))
    while [ $SECONDS -lt $end ]; do
        r=$(dc1 'uname -r' 2>/dev/null) && { echo "$r"; return 0; }
        sleep 8
    done
    return 1
}
reboot_and_wait() { dc1 'sudo systemctl reboot' >/dev/null 2>&1; sleep 35; wait_ssh 480; }
stopfile() {
    [ -e "$here/out/trials/STOP" ] || return 1
    rm -f "$here/out/trials/STOP"; echo "stopped (STOP file)"; return 0
}
# One line describing the running boot (run on the tablet).
probe='t=$(sudo dc1-slotctl status | sed -n "s/.*slot b: pri=[0-9]* *tries=\([0-9]*\).*/\1/p");
c=$(sudo python3 -c "import mmap,os,struct;m=mmap.mmap(os.open(\"/dev/mem\",os.O_RDONLY|os.O_SYNC),4096,mmap.MAP_SHARED,mmap.PROT_READ,offset=0x9fe60000);print(struct.unpack_from(\"<I\",m,4)[0] if m[:4]==b\"OSTB\" else \"-\")");
d=$(ls -1 /var/lib/opensol/boots | tail -n 1); L=/var/lib/opensol/boots/$d/logstore.txt;
w=$(sudo grep -a -m1 "wdt_status" $L | sed "s/.*: //");
if sudo grep -a -q "latch check in channel" $L; then m=warm; else m=cold; fi;
pf=$(sudo dmesg | grep -c "failed to initialize panel");
te=$(sudo timeout 2 gpiomon -c gpiochip0 83 2>/dev/null | wc -l);
printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s" "$t" "$c" "$w" "$m" "$(cut -d" " -f1 /proc/uptime)" "$d" "$pf" "$te"'

for round in $(seq 1 "$rounds"); do
    stopfile && exit 0
    r=$(wait_ssh 480) || { echo "round $round: tablet unreachable, stopping"; exit 1; }
    if [ "$r" != "$proven" ]; then
        # A test slot may still have tries left: prefer the proven slot first.
        dc1 'sudo dc1-slotctl prefer a' >/dev/null 2>&1
        r=$(reboot_and_wait) || { echo "round $round: no SSH after return reboot"; exit 1; }
    fi
    [ "$r" = "$proven" ] || { echo "round $round: not on the proven kernel ($r), stopping"; exit 1; }
    "$here/scripts/dc1-test-kernel" "$name" --dtb "/work/out/$name/dc1-padded.dtb" \
        --stub "$stub" --cmdline "$cmdline" --tries "$tries" >/dev/null 2>&1 ||
        { echo "round $round: staging failed"; exit 1; }
    echo "round $round: staged, slot b tries=$tries"
    boot=0
    while :; do
        stopfile && exit 0
        r=$(reboot_and_wait) || { echo "round $round: no SSH within 8 min; needs a human"; exit 1; }
        boot=$((boot + 1))
        info=$(dc1 "$probe" 2>/dev/null)
        printf '%s\t%s\t%s\t%s\n' "$round" "$boot" "$r" "$info" >> "$log"
        echo "round $round boot $boot: $r $info"
        [ "$r" = "$proven" ] && break   # slot b used up (or given up): next round
    done
done
