// SPDX-License-Identifier: GPL-2.0-only
/* Test only, binds exclusively to the experimental identity. */
#include <linux/module.h>
#include <linux/mmc/sdio_func.h>
#include <linux/mmc/sdio_ids.h>
#include <linux/delay.h>

static int attempt(struct sdio_func *f, int n)
{
    int ret, ready = -1, lo = -1, hi = -1, dev = -1;
    sdio_claim_host(f);
    ret = sdio_enable_func(f);
    if (!ret)
        ready = sdio_f0_readb(f, 3, &ret);
    if (!ret && ready != 2)
        ret = -EIO;
    if (!ret)
        lo = sdio_f0_readb(f, 0x1002, &ret);
    if (!ret)
        hi = sdio_f0_readb(f, 0x1003, &ret);
    if (!ret)
        dev = sdio_f0_readb(f, 0x1004, &ret);
    if (!ret && (lo != 254 || hi != 255 || dev != 1))
        ret = -EIO;
    sdio_release_host(f);
    pr_notice("CRE_TRY %d rc=%d ready=%d id=%d,%d,%d\n", n, ret, ready, lo, hi, dev);
    return ret;
}
static int live_probe(struct sdio_func *f, const struct sdio_device_id *id)
{
    int n, ret;
    unsigned int saved = f->enable_timeout;
    f->enable_timeout = 100;
    ret = attempt(f, 0);
    if (ret)
        goto done;
    sdio_claim_host(f);
    ret = sdio_disable_func(f);
    sdio_release_host(f);
    if (ret)
        goto done;
    pr_notice("CRE_ARM\n");
    msleep(2500);
    for (n = 1; n <= 6; n++) {
        ret = attempt(f, n);
        if (!ret)
            break;
        if (n == 3)
            pr_notice("CRE_BACKOFF\n");
        if (n < 6)
            msleep(n == 3 ? 2500 : 300);
    }
done:
    f->enable_timeout = saved;
    pr_notice("CRE_FINAL rc=%d\n", ret);
    return ret;
}
static void live_remove(struct sdio_func *f)
{
    sdio_claim_host(f);
    sdio_disable_func(f);
    sdio_release_host(f);
}
static const struct sdio_device_id ids[] = {
    { SDIO_DEVICE(0xfffe, 0x0001) }, {}
};
static struct sdio_driver live = {
    .name = "cre_live", .id_table = ids, .probe = live_probe, .remove = live_remove
};
module_sdio_driver(live);
MODULE_LICENSE("GPL");
