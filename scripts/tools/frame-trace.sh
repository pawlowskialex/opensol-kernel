#!/bin/sh
# opensol: trace frame delivery on the DC-1 while GNOME animates.
#   frame-trace.sh [seconds=12] [overview-toggles=3]   (run as root on the tablet)
# Records page-flip vblank events (one per presented frame), GPU jobs
# (drm_sched queue/run/done), GPU devfreq changes and CPU frequency changes,
# and toggles GNOME's overview (OverviewActive over D-Bus) as a repeatable
# animation. Output: /var/tmp/opensol-frame-trace.txt
secs=${1:-12}; n=${2:-3}; T=/sys/kernel/tracing
U="runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus"
ov() { $U gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell \
       --method org.freedesktop.DBus.Properties.Set org.gnome.Shell OverviewActive "<boolean $1>" >/dev/null 2>&1; }
echo 0 > $T/tracing_on; echo > $T/trace; echo 8192 > $T/buffer_size_kb
for e in drm/drm_vblank_event drm/drm_vblank_event_queued gpu_scheduler/drm_sched_job_queue \
         gpu_scheduler/drm_sched_job_run gpu_scheduler/drm_sched_job_done devfreq/devfreq_frequency \
         power/cpu_frequency; do echo 1 > $T/events/$e/enable; done
echo 1 > $T/tracing_on
sleep 1
i=0; while [ $i -lt $n ]; do ov true; sleep 1.5; ov false; sleep 1.5; i=$((i+1)); done
rest=$((secs - 3 * n - 1)); [ $rest -gt 0 ] && sleep $rest
echo 0 > $T/tracing_on
for e in drm gpu_scheduler devfreq power/cpu_frequency; do echo 0 > $T/events/$e/enable; done
cp $T/trace /var/tmp/opensol-frame-trace.txt
wc -l /var/tmp/opensol-frame-trace.txt
