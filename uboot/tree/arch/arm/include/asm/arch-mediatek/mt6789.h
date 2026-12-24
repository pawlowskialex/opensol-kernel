/* SPDX-License-Identifier: GPL-2.0 */
/*
 * MediaTek MT6789, chain-loaded by LK.
 */

#ifndef __ASM_ARCH_MEDIATEK_MT6789_H
#define __ASM_ARCH_MEDIATEK_MT6789_H

/**
 * mt6789_lk_fdt() - the devicetree LK passed in x0
 *
 * Return: the devicetree, or NULL if there was none (or not a valid one)
 */
const void *mt6789_lk_fdt(void);

#endif /* __ASM_ARCH_MEDIATEK_MT6789_H */
