/* SPDX-License-Identifier: GPL-2.0-or-later
 * Experimental single-function low-speed SDIO subset. No data transfers.
 * Only enabled after the Pi GPIO routes storage away from SDHCI.
 */
#include "qemu/timer.h"
static size_t probe_command(SDHCIState *s, SDRequest *r, uint8_t *out)
{
    static const uint8_t cis[] = {
        0x20,4,0xfe,0xff,1,0, 0x22,4,0,0,2,0x32, 0xff
    };
    static const uint8_t fn[31] = {
        0x22,28,1,[14]=0,[15]=2,[30]=0xff
    };
    uint32_t arg=r->arg, val=0, a=(arg>>9)&0x1ffff;
    bool write=arg>>31;
    const char *fault = g_getenv("CRE_FAULT");
    bool active = fault && g_file_test("fault", G_FILE_TEST_EXISTS);
    if (active && !strcmp(fault,"silence")) {
        return 0;
    }
    switch (r->cmd) {
    case 0:
        s->trial_state=s->trial_bus=s->trial_enable=s->trial_delay=0;
        s->trial_ready_ns=0;
        return 0;
    case 5:
        val=0x10ff8000;
        if (arg & 0xff8000) {
            val |= 0x80000000;
            s->trial_state=1;
        }
        break;
    case 3:
        if (s->trial_state!=1) { return 0; }
        s->trial_state=2;
        val=0x12340000;
        break;
    case 7:
        if (s->trial_state<2 || arg!=0x12340000) { return 0; }
        s->trial_state=3;
        val=0x900;
        break;
    case 52:
        if ((arg>>28)&7) {
            val=0x200;
        } else if (a==6 && write && (arg&8)) {
            s->trial_state=s->trial_bus=s->trial_enable=s->trial_delay=0;
        s->trial_ready_ns=0;
        } else if (s->trial_state!=3) {
            return 0;
        } else if (a==0x110 || a==0x111) {
            val=write ? (arg & 255) : (a==0x111 ? 2 : 0);
        } else if (a==2 || a==3) {
            if (write && a==2) {
                s->trial_enable=arg&2;
                s->trial_delay=(active && !strcmp(fault,"delay") && (arg&2)) ? 3 : 0;
                s->trial_ready_ns=0;
                if (active && (arg&2)) {
                    if (!strcmp(fault,"read31")) s->trial_delay=30;
                    if (!strcmp(fault,"read32")) s->trial_delay=31;
                    if (!strcmp(fault,"read33")) s->trial_delay=32;
                    if (!strcmp(fault,"time30")) s->trial_ready_ns=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+30000000LL;
                    if (!strcmp(fault,"time31")) s->trial_ready_ns=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+31000000LL;
                    if (!strcmp(fault,"time32")) s->trial_ready_ns=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+32000000LL;
                }
            }
            val=s->trial_enable;
            if (a==3 && !write && val) {
                if (active && !strcmp(fault,"stuck")) {
                    val=0;
                } else if (s->trial_ready_ns && qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)<s->trial_ready_ns) {
                    val=0;
                } else if (s->trial_delay) {
                    s->trial_delay--;
                    val=0;
                }
            }
        } else if (a==7) {
            if (write) { s->trial_bus=arg&0x80; }
            val=s->trial_bus;
        } else if (write) {
            val=0x100;
        } else if (a==8) {
            val=0x40;
        } else if (a==10 || a==0x10a) {
            val=a==10 ? 0x10 : 0x11;
        } else if (a>=0x1000 && a<0x1000+sizeof(cis)) {
            val=cis[a-0x1000];
        } else if (a>=0x1100 && a<0x1100+sizeof(fn)) {
            val=fn[a-0x1100];
        } else if (a>=0x200) {
            val=0x100;
        }
        break;
    default:
        return 0;
    }
    stl_be_p(out,val);
    return 4;
}
