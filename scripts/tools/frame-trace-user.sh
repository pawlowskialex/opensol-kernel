#!/bin/sh
# opensol: like frame-trace.sh, but without driving any animation: records for
# N seconds while the user interacts, plus per-process CPU (top, 1 s).
#   frame-trace-user.sh [seconds=60]   (root)  -> /var/tmp/opensol-frame-user.{txt,top}
secs=${1:-60}; T=/sys/kernel/tracing
echo 0 > $T/tracing_on; echo > $T/trace; echo 32768 > $T/buffer_size_kb
for e in drm/drm_vblank_event drm/drm_vblank_event_queued gpu_scheduler/drm_sched_job_queue \
         gpu_scheduler/drm_sched_job_run gpu_scheduler/drm_sched_job_done devfreq/devfreq_frequency \
         power/cpu_frequency; do echo 1 > $T/events/$e/enable; done
echo 1 > $T/tracing_on
top -b -d 1 -n "$secs" > /var/tmp/opensol-frame-user.top 2>/dev/null &
sleep "$secs"
echo 0 > $T/tracing_on
for e in drm gpu_scheduler devfreq power/cpu_frequency; do echo 0 > $T/events/$e/enable; done
cat $T/trace > /var/tmp/opensol-frame-user.txt
wait
chmod 644 /var/tmp/opensol-frame-user.*
