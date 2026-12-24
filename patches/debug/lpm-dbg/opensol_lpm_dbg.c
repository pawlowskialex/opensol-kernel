// SPDX-License-Identifier: GPL-2.0-only
/*
 * DEBUG ONLY, not for upstream: talk to the MT6789 TF-A's low-power
 * manager through MediaTek's SiP call MTK_SIP_MTK_LPM_CONTROL (0x507), to
 * find out why the SPM keeps 26 MHz on in s2idle (docs/power.md).
 *
 * debugfs <module name>/ (module unloading is off: rename to reload)
 *   state   (read)  constraint enable/count/block flags, blocking clock-gate
 *                   bits per group, idle count: GET
 *                   queries only, nothing is changed.
 *   release (write "1") the boot-time calls the stock kernel makes from its
 *                   DT (mtk_lpm resource-ctrl-list and constraint-list):
 *                   release bus26m, infra, syspll, dram_s0, dram_s1
 *                   (value 0) and enable the bus26m, syspll, dram and
 *                   cpu-buck-ldo constraints.
 *
 * Function and argument encoding from the vendor GPL headers
 * (drivers/misc/mediatek/lpm/inc/lpm_module.h); no vendor code copied.
 */
#include <linux/arm-smccc.h>
#include <linux/debugfs.h>
#include <linux/module.h>
#include <linux/seq_file.h>
#include <linux/soc/mediatek/mtk_sip_svc.h>

#define LPM_CONTROL		MTK_SIP_SMC_CMD(0x507)
#define LPM_MAGIC		0xda000000
#define LPM_USER_SPM_DBG	1
#define LPM_ID(user, uid)	(LPM_MAGIC | ((user) << 16) | (uid))

#define ACT_SET			BIT(0)
#define ACT_CLR			BIT(1)
#define ACT_GET			BIT(2)

/* MT_SPM_DBG_SMC_UID_* */
enum {
	DBG_IDLE_CNT = 1,
	DBG_RC_SWITCH = 5,
	DBG_RC_CNT = 6,
	DBG_COND_CHECK = 7,
	DBG_COND_BLOCK = 8,
	DBG_BLOCK_DETAIL = 10,
	DBG_DOE_RESOURCE_CTRL = 17,
	DBG_DOE_RC = 18,
};

static const char * const rc_names[] = { "bus26m", "syspll", "dram", "cpu-buck-ldo" };
/* stock DT spm-cond-list: CG groups from bit 0, PLLs from bit 16 */
static const char * const cg_names[] = { "MTCMOS_0", "INFRA_0", "INFRA_1", "INFRA_2",
					"INFRA_3", "INFRA_4", "MMSYS_0", "MMSYS_3" };
static const char * const res_names[] = { "bus26m", "infra", "syspll", "dram_s0", "dram_s1" };

static unsigned long lpm_dbg(u32 uid, u32 act, u32 v1, u32 v2)
{
	struct arm_smccc_res res;

	arm_smccc_smc(LPM_CONTROL, LPM_ID(LPM_USER_SPM_DBG, uid), act, v1, v2,
		      0, 0, 0, &res);
	return res.a0;
}

static int state_show(struct seq_file *s, void *unused)
{
	int i;

	seq_printf(s, "idle_cnt=%#lx\n", lpm_dbg(DBG_IDLE_CNT, ACT_GET, 0, 0));
	for (i = 0; i < ARRAY_SIZE(rc_names); i++)
		seq_printf(s, "rc%d %-12s switch=%#lx count=%#lx cond_check=%#lx cond_block=%#lx\n",
			   i, rc_names[i],
			   lpm_dbg(DBG_RC_SWITCH, ACT_GET, i, 0),
			   lpm_dbg(DBG_RC_CNT, ACT_GET, i, 0),
			   lpm_dbg(DBG_COND_CHECK, ACT_GET, i, 0),
			   lpm_dbg(DBG_COND_BLOCK, ACT_GET, i, 0));
	for (i = 0; i < 3; i++) {
		unsigned long block = lpm_dbg(DBG_COND_BLOCK, ACT_GET, i, 0);
		int j;

		for (j = 0; j < ARRAY_SIZE(cg_names); j++)
			if (block & BIT(j))
				seq_printf(s, "rc%d %-8s blocking bits %#lx\n", i, cg_names[j],
					   lpm_dbg(DBG_BLOCK_DETAIL, ACT_GET, i, j));
	}
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(state);

static ssize_t release_write(struct file *f, const char __user *buf,
			     size_t len, loff_t *ppos)
{
	int i;

	for (i = 0; i < ARRAY_SIZE(res_names); i++)
		pr_info("opensol-lpm: resource %s release -> %#lx\n", res_names[i],
			lpm_dbg(DBG_DOE_RESOURCE_CTRL, ACT_SET, i, 0));
	for (i = 0; i < ARRAY_SIZE(rc_names); i++)
		pr_info("opensol-lpm: constraint %s enable -> %#lx\n", rc_names[i],
			lpm_dbg(DBG_DOE_RC, ACT_SET, i, 0));
	return len;
}

static const struct file_operations release_fops = {
	.owner = THIS_MODULE,
	.write = release_write,
};

static struct dentry *dir;

static int __init opensol_lpm_init(void)
{
	dir = debugfs_create_dir(KBUILD_MODNAME, NULL);
	debugfs_create_file("state", 0400, dir, NULL, &state_fops);
	debugfs_create_file("release", 0200, dir, NULL, &release_fops);
	return 0;
}
module_init(opensol_lpm_init);

static void __exit opensol_lpm_exit(void)
{
	debugfs_remove_recursive(dir);
}
module_exit(opensol_lpm_exit);

MODULE_DESCRIPTION("DEBUG ONLY: MT6789 TF-A low-power manager queries");
MODULE_LICENSE("GPL");
