#!/usr/bin/env bash
# Boot a staged test kernel N times, unattended, and log the outcome of each.
#
#   boot-trials.sh <out-name> <count> [--cmdline 'ARGS'] [--tag TAG] [--no-trace]
#                 [--stub /work/out/STUB.bin] [--image /work/out/.../boot.img]
#
# --image stages a ready boot image instead (U-Boot: /work/out/uboot/<out-name>/
# boot.img from scripts/in-container/uboot-payload.sh); its kernel must be
# <out-name>, whose modules are installed. No stub, so a fallback is FAIL.
#
# Each trial: make sure the tablet runs the proven slot (reboot there if not),
# stage <out-name> on the other slot (dc1-test-kernel, padded DTB, stub) with
# 2 tries, reboot, wait for SSH, and record which kernel came up. A test
# kernel that fails falls back to the proven slot by itself; one that boots is
# inspected and then rebooted back (slot a re-preferred first).
#
# Outcomes (docs/tracing.md): OK = the test kernel booted; FAIL = back on the
# proven slot although the stub's entry counter advanced (the kernel ran and
# died); NOHANDOVER = back on the proven slot and the counter did not move,
# i.e. LK never handed over. That is the boot chain's response to an ATF
# "0x800" reset (full PMIC reset + an extra pass that spends a slot try), not
# a kernel failure; 2 tries make it rare. The counter needs the trace stub
# (default); with --stub dtbswap-livefb.bin every fallback counts as FAIL.
#
# Results: out/trials/<tag>.tsv (trial, outcome, kernel, uptime, iommu faults,
# TE edges / 2 s, ramoops moved: 1) and out/trials/<tag>-<n>.dmesg for every successful boot.
#
# --cmdline goes into the boot.img header. LK drops its first 20 bytes, so
# this script pads it.
#
# Tracing (docs/tracing.md; off with --no-trace): the test kernel's ramoops is
# moved into debug-met@9f670000, which LK leaves alone, so a failed boot's
# console survives the watchdog reset. After every FAIL the recovery boot's
# archive (that console + the boot-chain log saying why the SoC reset) is
# fetched to out/trials/<tag>-<n>-fail/. --stub /work/out/dtbswap-trace.bin
# (debug stub with a persistent breadcrumb) also records whether LK handed
# over and whether the kernel reached DRAM intact (scripts/tools/stub-trace.py).
set -uo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
name=$1 count=$2; shift 2
cmdline="" tag=$name
trace="ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000 ramoops.console_size=0x80000 ramoops.record_size=0x40000 ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000"
user="" stub=/work/out/dtbswap-trace-sw.bin image=""
while [ $# -gt 0 ]; do
    case $1 in
        --cmdline) user=$2; shift 2 ;;
        --tag) tag=$2; shift 2 ;;
        --no-trace) trace=""; shift ;;
        --stub) stub=$2; shift 2 ;;
        --image) image=$2; shift 2 ;;
        *) echo "unknown arg $1" >&2; exit 2 ;;
    esac
done
[ -n "$trace$user" ] && cmdline="opensol-lk-eats-this $trace${user:+ $user}"
dc1() { "$here/scripts/dc1" "$@"; }
proven=7.2.0-rc5
# The trace stub's entry counter (0x9fe60000, magic OSTB), or "-".
stubcount() {
    dc1 'sudo python3 -c "import mmap,os,struct;m=mmap.mmap(os.open(\"/dev/mem\",os.O_RDONLY|os.O_SYNC),4096,mmap.MAP_SHARED,mmap.PROT_READ,offset=0x9fe60000);print(struct.unpack_from(\"<I\",m,4)[0] if m[:4]==b\"OSTB\" else \"-\")"' 2>/dev/null
}
# kbuild doesn't produce the padded DTB that staging needs
docker run --rm -v opensol-work:/work -v "$here:/opensol:ro" opensol-env:latest bash -c "
    test -f /work/out/$name/dc1-padded.dtb || bash /opensol/scripts/in-container/pad-dtb.sh \
        /work/out/$name/dtbs/mt8781-daylight-dc1.dtb /work/out/$name/dc1-padded.dtb" ||
    { echo "padding the DTB failed" >&2; exit 1; }
log="$here/out/trials/$tag.tsv"; mkdir -p "$here/out/trials"
[ -f "$log" ] || printf 'trial\toutcome\tkernel\tuptime\tiommu_faults\tte_2s\tramoops_moved\n' > "$log"

wait_ssh() {  # wait_ssh <seconds>: print the running kernel release
    local end=$((SECONDS + $1))
    while [ $SECONDS -lt $end ]; do
        r=$(dc1 'uname -r' 2>/dev/null) && { echo "$r"; return 0; }
        sleep 8
    done
    return 1
}

reboot_and_wait() {
    dc1 'sudo systemctl reboot' >/dev/null 2>&1
    sleep 35
    wait_ssh 420
}

n0=$(($(wc -l < "$log")))
for i in $(seq "$n0" $((n0 + count - 1))); do
    # Stop cleanly between trials: touch out/trials/STOP (killing the script
    # mid-trial can leave a staged-and-rebooting tablet behind).
    if [ -e "$here/out/trials/STOP" ]; then
        rm -f "$here/out/trials/STOP"; echo "stopped before trial $i (STOP file)"; exit 0
    fi
    r=$(wait_ssh 420) || { echo "trial $i: tablet unreachable, stopping"; exit 1; }
    if [ "$r" != "$proven" ]; then
        dc1 'sudo dc1-slotctl prefer a' >/dev/null 2>&1
        r=$(reboot_and_wait) || { echo "trial $i: no SSH after return reboot, stopping"; exit 1; }
    fi
    [ "$r" = "$proven" ] || { echo "trial $i: not on the proven kernel ($r), stopping"; exit 1; }

    c0=$(stubcount)
    if [ -n "$image" ]; then
        "$here/scripts/dc1-test-kernel" "$name" --image "$image" --tries 2 \
            >/dev/null 2>&1 || { echo "trial $i: staging failed"; exit 1; }
    else
        "$here/scripts/dc1-test-kernel" "$name" \
            --dtb "/work/out/$name/dc1-padded.dtb" --stub "$stub" --tries 2 \
            ${cmdline:+--cmdline "$cmdline"} >/dev/null 2>&1 || { echo "trial $i: staging failed"; exit 1; }
    fi

    if ! r=$(reboot_and_wait); then
        printf '%s\tno-ssh\t-\t-\t-\t-\t-\n' "$i" >> "$log"
        echo "trial $i: no SSH within 7 min after test reboot; needs a human"; exit 1
    fi
    if [ "$r" = "$proven" ]; then
        c1=$(stubcount)
        if [ -z "$image" ] && [ "$c0" != "-" ] && [ "$c0" = "$c1" ]; then
            printf '%s\tNOHANDOVER\t%s\t-\t-\t-\t-\n' "$i" "$r" >> "$log"
            echo "trial $i: NOHANDOVER (LK never handed over; boot-chain 0x800 effect, not a kernel failure)"
            continue
        fi
        printf '%s\tFAIL\t%s\t-\t-\t-\t-\n' "$i" "$r" >> "$log"
        echo "trial $i: FAIL (back on $r)"
        "$here/scripts/tools/fetch-boot-archive.sh" "$here/out/trials/$tag-$i-fail" >/dev/null 2>&1 &&
            echo "  archive: out/trials/$tag-$i-fail ($(grep -a -m1 wdt_status "$here/out/trials/$tag-$i-fail/reset.txt" 2>/dev/null); console tail:)" &&
            tail -n 3 "$here/out/trials/$tag-$i-fail/prev-console.txt" 2>/dev/null | sed 's/^/    /'
        st=$(ls "$here/out/trials/$tag-$i-fail"/*/stub-trace.bin 2>/dev/null | head -n 1)
        if [ -n "$st" ] && [ -z "$image" ]; then  # needs the packed files locally: scripts/opensol export out/$name
            python3 "$here/scripts/tools/stub-trace.py" "$st" \
                ${here:+--image "$here/out/$name/Image" --dtb "$here/out/$name/dc1-padded.dtb"} \
                > "$here/out/trials/$tag-$i-fail/stub.txt" 2>&1
            sed 's/^/    stub: /' "$here/out/trials/$tag-$i-fail/stub.txt"
        fi
        continue
    fi
    info=$(dc1 'cut -d" " -f1 /proc/uptime; sudo dmesg | grep -c "mtk-iommu.*fault"; sudo timeout 2 gpiomon -c gpiochip0 83 2>/dev/null | wc -l; sudo dmesg | grep -c "ramoops: using 0x100000@0x9f670000"' 2>/dev/null | tr '\n' '\t')
    [ -z "$image" ] || info="$info$(dc1 'tr -d "\0" < /sys/firmware/devicetree/base/chosen/u-boot,version 2>/dev/null || echo no-u-boot')"
    dc1 'sudo dmesg' > "$here/out/trials/$tag-$i.dmesg" 2>/dev/null
    printf '%s\tOK\t%s\t%s\n' "$i" "$r" "$info" >> "$log"
    echo "trial $i: OK ($r) $info"
done
