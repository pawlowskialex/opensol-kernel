#!/usr/bin/env python3
"""Build series 25 (ufs-mediatek: no ADAPT attribute on pre-UniPro-1.8 hosts)
on top of v7.4-rc2. Run inside a clean kernel worktree at v7.4-rc2 (cwd).

  1. scsi: ufs: host: mediatek: Don't set the ADAPT type on legacy hosts

Found on the DC-1 (MT6789, "legacy IP version - 0x20160706", UniPro below
1.8): every boot logs "dme-set: attr-id 0x15d4 val 0x3 failed 0 retries"
when the link goes to HS-G3; the link works (HS-G3 x2 rate B, 429 MB/s).
PA_TXHSADAPTTYPE (0x15d4) only exists from UniPro 1.8 (UFS 3.x).
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "drivers/ufs/host/ufs-mediatek.c"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, trailers=""):
    msg = f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


edit(F, """	if (dev_req_params->pwr_rx == FAST_MODE ||
	    dev_req_params->pwr_rx == FASTAUTO_MODE) {
		if (host->hw_ver.major >= 3) {
			ret = ufshcd_dme_configure_adapt(hba,
						   dev_req_params->gear_tx,
						   PA_INITIAL_ADAPT);
		} else {
			ret = ufshcd_dme_configure_adapt(hba,
				   dev_req_params->gear_tx,
				   PA_NO_ADAPT);
		}
	} else {
		ret = ufshcd_dme_configure_adapt(hba,
			   dev_req_params->gear_tx,
			   PA_NO_ADAPT);
	}
""", """	/* PA_TXHSADAPTTYPE only exists from UniPro 1.8 on */
	if (host->hw_ver.major < 3)
		return ret;

	if (dev_req_params->pwr_rx == FAST_MODE ||
	    dev_req_params->pwr_rx == FASTAUTO_MODE)
		ret = ufshcd_dme_configure_adapt(hba,
						 dev_req_params->gear_tx,
						 PA_INITIAL_ADAPT);
	else
		ret = ufshcd_dme_configure_adapt(hba,
						 dev_req_params->gear_tx,
						 PA_NO_ADAPT);
""")
commit("scsi: ufs: host: mediatek: Don't set the ADAPT type on legacy hosts",
       "PA_TXHSADAPTTYPE was added in UniPro 1.8. Hosts with an older UniPro\n"
       "(hw_ver.major 2, the \"legacy IP\") don't have it, yet every power mode\n"
       "change on them now writes PA_NO_ADAPT to it, which fails:\n\n"
       "  ufshcd-mtk ...: dme-set: attr-id 0x15d4 val 0x3 failed 0 retries\n\n"
       "Before commit 7212d624f863 the attribute was only set on hosts with\n"
       "UniPro 1.8 or later. Go back to that; the link mode is unaffected, as\n"
       "these hosts never had the attribute.\n\n"
       "Seen on MT6789 (Daylight DC-1), whose link runs at HS-G3 with or\n"
       "without the write.",
       trailers='Fixes: 7212d624f863 ("scsi: ufs: host: mediatek: Fix PWM mode switch issue")\n')
