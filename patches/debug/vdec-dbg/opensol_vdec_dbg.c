// SPDX-License-Identifier: GPL-2.0
/*
 * DEBUG ONLY: bind the MT6789 video decoder node, power it, hand out
 * IOMMU-mapped buffers and count its interrupts, so that register
 * experiments can run from userspace (/dev/mem) without a driver.
 *
 *   /sys/kernel/debug/<modname>/power   write 1/0, read state
 *   /sys/kernel/debug/<modname>/alloc   write a size in bytes; read the list
 *                                       "idx iova size"
 *   /sys/kernel/debug/<modname>/irq     read "count status-at-last-irq"
 *   /dev/<modname>                      mmap buffer idx at offset idx << 28
 *
 * Touch the decoder registers only while "power" reads 1: the block is in
 * the VDEC power domain and a read while it is off can hang the SoC.
 *
 * CONFIG_MODULE_UNLOAD is off on the DC-1 kernels: to load a changed copy,
 * build it under a new name (the driver name follows the module name),
 * unbind the old one in /sys/bus/platform/drivers/<old>/unbind, insmod.
 */
#include <linux/clk.h>
#include <linux/debugfs.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_runtime.h>
#include <linux/seq_file.h>
#include <linux/sizes.h>

#define NBUF		32
#define BUF_SHIFT	28			/* mmap offset = idx << 28 */
#define MISC_INT_CFG	0xa4

struct vbuf {
	void *cpu;
	dma_addr_t iova;
	size_t size;
};

struct vdbg {
	struct device *dev;
	void __iomem *misc_regs;	/* 0x16025000 */
	struct clk_bulk_data *clks;
	int nclks;
	int irq;
	bool powered;
	atomic_t irq_count;
	u32 irq_status;
	struct vbuf buf[NBUF];
	int nbuf;
	struct mutex lock;
	struct dentry *dbg;
	struct miscdevice misc;
};

static irqreturn_t vdbg_irq(int irq, void *data)
{
	struct vdbg *v = data;
	void __iomem *cfg = v->misc_regs + MISC_INT_CFG;
	u32 st = readl(cfg);

	v->irq_status = st;
	/* ack as mtk-vcodec does: set bits 0 and 4, then clear bit 4 */
	writel(st | 0x11, cfg);
	writel(readl(cfg) & ~0x10, cfg);
	if (atomic_inc_return(&v->irq_count) % 100000 == 0) {
		dev_warn(v->dev, "interrupt storm, status %#x: disabling\n", st);
		disable_irq_nosync(irq);
	}
	return IRQ_HANDLED;
}

static int vdbg_power(struct vdbg *v, bool on)
{
	int ret;

	if (on == v->powered)
		return 0;
	if (on) {
		ret = pm_runtime_resume_and_get(v->dev);
		if (ret)
			return ret;
		ret = clk_bulk_prepare_enable(v->nclks, v->clks);
		if (ret) {
			pm_runtime_put_sync(v->dev);
			return ret;
		}
		v->powered = true;
		enable_irq(v->irq);
	} else {
		disable_irq(v->irq);
		v->powered = false;
		clk_bulk_disable_unprepare(v->nclks, v->clks);
		pm_runtime_put_sync(v->dev);
	}
	return 0;
}

static ssize_t power_write(struct file *f, const char __user *ubuf, size_t n, loff_t *pos)
{
	struct vdbg *v = f->private_data;
	bool on;
	int ret;

	ret = kstrtobool_from_user(ubuf, n, &on);
	if (ret)
		return ret;
	mutex_lock(&v->lock);
	ret = vdbg_power(v, on);
	mutex_unlock(&v->lock);
	return ret ?: n;
}

static ssize_t power_read(struct file *f, char __user *ubuf, size_t n, loff_t *pos)
{
	struct vdbg *v = f->private_data;
	char s[4];
	int len = scnprintf(s, sizeof(s), "%d\n", v->powered);

	return simple_read_from_buffer(ubuf, n, pos, s, len);
}

static const struct file_operations power_fops = {
	.open = simple_open,
	.read = power_read,
	.write = power_write,
};

static ssize_t alloc_write(struct file *f, const char __user *ubuf, size_t n, loff_t *pos)
{
	struct vdbg *v = ((struct seq_file *)f->private_data)->private;
	struct vbuf *b;
	unsigned long size;
	int ret;

	ret = kstrtoul_from_user(ubuf, n, 0, &size);
	if (ret)
		return ret;
	if (!size || size > SZ_128M)
		return -EINVAL;
	size = PAGE_ALIGN(size);
	mutex_lock(&v->lock);
	if (v->nbuf == NBUF) {
		ret = -ENOSPC;
		goto out;
	}
	b = &v->buf[v->nbuf];
	b->cpu = dma_alloc_coherent(v->dev, size, &b->iova, GFP_KERNEL);
	if (!b->cpu) {
		ret = -ENOMEM;
		goto out;
	}
	memset(b->cpu, 0, size);
	b->size = size;
	dev_info(v->dev, "buf %d: iova %pad size %#lx\n", v->nbuf, &b->iova, size);
	v->nbuf++;
	ret = n;
out:
	mutex_unlock(&v->lock);
	return ret;
}

static int alloc_show(struct seq_file *s, void *unused)
{
	struct vdbg *v = s->private;
	int i;

	mutex_lock(&v->lock);
	for (i = 0; i < v->nbuf; i++)
		seq_printf(s, "%d %#llx %#zx\n", i, (u64)v->buf[i].iova, v->buf[i].size);
	mutex_unlock(&v->lock);
	return 0;
}

static int alloc_open(struct inode *inode, struct file *f)
{
	return single_open(f, alloc_show, inode->i_private);
}

static const struct file_operations alloc_fops = {
	.open = alloc_open,
	.read = seq_read,
	.write = alloc_write,
	.llseek = seq_lseek,
	.release = single_release,
};

static int irq_show(struct seq_file *s, void *unused)
{
	struct vdbg *v = s->private;

	seq_printf(s, "%d %#x\n", atomic_read(&v->irq_count), v->irq_status);
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(irq);

static int vdbg_mmap(struct file *f, struct vm_area_struct *vma)
{
	struct vdbg *v = container_of(f->private_data, struct vdbg, misc);
	unsigned long idx = vma->vm_pgoff >> (BUF_SHIFT - PAGE_SHIFT);
	unsigned long len = vma->vm_end - vma->vm_start;
	struct vbuf *b;
	int ret;

	mutex_lock(&v->lock);
	if (idx >= v->nbuf || vma->vm_pgoff & ((1UL << (BUF_SHIFT - PAGE_SHIFT)) - 1)) {
		ret = -EINVAL;
		goto out;
	}
	b = &v->buf[idx];
	if (len > b->size) {
		ret = -EINVAL;
		goto out;
	}
	vma->vm_pgoff = 0;
	ret = dma_mmap_coherent(v->dev, vma, b->cpu, b->iova, len);
out:
	mutex_unlock(&v->lock);
	return ret;
}

static const struct file_operations vdbg_fops = {
	.owner = THIS_MODULE,
	.mmap = vdbg_mmap,
};

static int vdbg_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct vdbg *v;
	int ret;

	v = devm_kzalloc(dev, sizeof(*v), GFP_KERNEL);
	if (!v)
		return -ENOMEM;
	v->dev = dev;
	mutex_init(&v->lock);
	platform_set_drvdata(pdev, v);

	/* the decoder node's "misc" region (mediatek,vcodec-decoder binding) */
	v->misc_regs = devm_platform_ioremap_resource_byname(pdev, "misc");
	if (IS_ERR(v->misc_regs))
		return PTR_ERR(v->misc_regs);

	v->nclks = devm_clk_bulk_get_all(dev, &v->clks);
	if (v->nclks < 0)
		return dev_err_probe(dev, v->nclks, "clocks\n");

	v->irq = platform_get_irq(pdev, 0);
	if (v->irq < 0)
		return v->irq;
	ret = devm_request_irq(dev, v->irq, vdbg_irq, IRQF_NO_AUTOEN, KBUILD_MODNAME, v);
	if (ret)
		return ret;

	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(34));
	if (ret)
		return ret;

	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;

	v->misc.minor = MISC_DYNAMIC_MINOR;
	v->misc.name = KBUILD_MODNAME;
	v->misc.fops = &vdbg_fops;
	v->misc.mode = 0600;
	ret = misc_register(&v->misc);
	if (ret)
		return ret;

	v->dbg = debugfs_create_dir(KBUILD_MODNAME, NULL);
	debugfs_create_file("power", 0600, v->dbg, v, &power_fops);
	debugfs_create_file("alloc", 0600, v->dbg, v, &alloc_fops);
	debugfs_create_file("irq", 0400, v->dbg, v, &irq_fops);

	dev_info(dev, "%d clocks, irq %d\n", v->nclks, v->irq);
	return 0;
}

static void vdbg_remove(struct platform_device *pdev)
{
	struct vdbg *v = platform_get_drvdata(pdev);
	int i;

	debugfs_remove_recursive(v->dbg);
	misc_deregister(&v->misc);
	mutex_lock(&v->lock);
	vdbg_power(v, false);
	for (i = 0; i < v->nbuf; i++)
		dma_free_coherent(v->dev, v->buf[i].size, v->buf[i].cpu, v->buf[i].iova);
	v->nbuf = 0;
	mutex_unlock(&v->lock);
}

static const struct of_device_id vdbg_of[] = {
	{ .compatible = "mediatek,mt6789-vcodec-dec" },
	{ }
};
MODULE_DEVICE_TABLE(of, vdbg_of);

static struct platform_driver vdbg_driver = {
	.probe = vdbg_probe,
	.remove = vdbg_remove,
	.driver = {
		.name = KBUILD_MODNAME,
		.of_match_table = vdbg_of,
	},
};
module_platform_driver(vdbg_driver);

MODULE_DESCRIPTION("DEBUG ONLY: MT6789 video decoder exploration");
MODULE_LICENSE("GPL");
