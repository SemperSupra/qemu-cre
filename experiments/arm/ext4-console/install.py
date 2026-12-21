# SPDX-License-Identifier: MIT
from pathlib import Path
import shutil
def edit(path, old, new):
    p=Path(path)
    s=p.read_text()
    if s.count(old)!=1: raise ValueError(old)
    p.write_text(s.replace(old,new))
shutil.copyfile(Path(__file__).with_name("probe.h"),"hw/sd/cre-probe.h")
edit("include/hw/sd/sdhci.h","    bool sdma_boundary_paused;","    bool trial;\n    uint8_t trial_state, trial_bus, trial_enable, trial_delay;\n    int64_t trial_ready_ns;\n    bool sdma_boundary_paused;")
edit("hw/gpio/bcm2835_gpio.c","        host->clkcon = clock_before_route;",'''        host->clkcon = clock_before_route;
        host->trial = g_strcmp0(g_getenv("CRE_SDIO"), "1") == 0;
        host->trial_state = host->trial_bus = host->trial_enable = host->trial_delay = 0;
        host->trial_ready_ns = 0;''')
edit("hw/gpio/bcm2835_gpio.c","        /* SDHCI controller selected */","        SYSBUS_SDHCI(s->sdbus_sdhci->qbus.parent)->trial = false;")
p="hw/sd/sdhci.c"
edit(p,"    sdhci_reset(s);\n\n    if (s->pending_insert_quirk)", "    s->trial = false;\n    sdhci_reset(s);\n\n    if (s->pending_insert_quirk)")
edit(p,"static void sdhci_send_command(SDHCIState *s)",'#include "cre-probe.h"\nstatic void sdhci_send_command(SDHCIState *s)')
edit(p,"    rlen = sdbus_do_command(&s->sdbus, &request, response, sizeof(response));","    rlen = s->trial ? probe_command(s, &request, response) :\n        sdbus_do_command(&s->sdbus, &request, response, sizeof(response));")
