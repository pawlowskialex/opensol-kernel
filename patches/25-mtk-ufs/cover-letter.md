Subject: [PATCH] scsi: ufs: host: mediatek: Don't set the ADAPT type on legacy hosts
To: Peter Wang, Chaotian Jing, Stanley Chu (MediaTek UFS); Alim Akhtar, Avri Altman, Bart Van Assche (UFS); Martin K. Petersen (SCSI)
Cc: linux-scsi, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patch before sending)
Base: v7.4-rc2 (rebase onto mkp/scsi for-next before sending)
Depends on: nothing

Single patch, no cover letter needed; notes for the "---" section:

PA_TXHSADAPTTYPE only exists from UniPro 1.8 on. On an MT6789 (Daylight
DC-1, "legacy IP version - 0x20160706") every power mode change logs
"dme-set: attr-id 0x15d4 val 0x3 failed 0 retries" since commit
7212d624f863. With the patch the message is gone and the link still comes
up at HS-G3 x2, rate B (root filesystem on this UFS device). Tested on
MT6789 only; MT8183/MT8192 also have the legacy IP and should see the same
message today.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
