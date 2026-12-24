#!/bin/sh
# Run vrr-kms on the tablet: copy it over, switch to a text VT (the
# compositor then gives up the display), run it as root with the panel's TE
# line, and switch back to the session's VT.
#
#   scripts/tools/vrr-kms/run.sh [vrr-kms arguments]
#   e.g. run.sh -n 120:2 60:2      fixed refresh rate
#        run.sh                    VRR, the default phases
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
[ -x "$root/out/vrr-kms" ] || "$here/build.sh"
"$root/scripts/dc1" 'cat > /var/tmp/vrr-kms.new && chmod +x /var/tmp/vrr-kms.new && mv /var/tmp/vrr-kms.new /var/tmp/vrr-kms' < "$root/out/vrr-kms"
# Under systemd-run, so that the VT is switched back even if the SSH session
# dies in between.
"$root/scripts/dc1" "sudo systemd-run --quiet --wait --collect --pipe sh -c '
    vt=\$(fgconsole); chvt 3; sleep 1
    /var/tmp/vrr-kms -g /dev/gpiochip0:83 $*; rc=\$?
    chvt \$vt; exit \$rc'"
