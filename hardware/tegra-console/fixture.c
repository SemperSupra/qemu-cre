/* SPDX-License-Identifier: GPL-2.0-only */
#include "qemu/osdep.h"
#include "hw/boards.h"
#include "hw/core/cpu.h"
#include "hw/loader.h"
#include "qemu/error-report.h"
#include "exec/address-spaces.h"
#include "sysemu/reset.h"
#include "console.h"

typedef struct {
    MemoryRegion mmio;
    CreConsole state;
    bool utc;
} ConsoleFixture;

static MemTxResult fixture_read(void *opaque, hwaddr off, uint64_t *value,
                                unsigned size, MemTxAttrs attrs)
{
    ConsoleFixture *f = opaque;
    uint32_t word = 0;
    int rc = cre_access(&f->state, f->utc, off, size, false, &word);
    *value = word;
    return rc == CRE_OK ? MEMTX_OK : MEMTX_ERROR;
}

static MemTxResult fixture_write(void *opaque, hwaddr off, uint64_t value,
                                 unsigned size, MemTxAttrs attrs)
{
    ConsoleFixture *f = opaque;
    uint32_t word = value;
    int rc = cre_access(&f->state, f->utc, off, size, true, &word);
    if (rc == CRE_TX) {
        fprintf(stderr, "CRE_TX=%02x\n", (unsigned)(word & 255));
    }
    return rc == CRE_INVALID ? MEMTX_ERROR : MEMTX_OK;
}

static const MemoryRegionOps fixture_ops = {
    .read_with_attrs = fixture_read,
    .write_with_attrs = fixture_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = { .min_access_size = 1, .max_access_size = 4 },
};

static void fixture_reset(void *opaque)
{
    ConsoleFixture *f = opaque;
    f->state = (CreConsole){0};
}

static void fixture_init(MachineState *ms)
{
    const char *name = MACHINE_GET_CLASS(ms)->name;
    ConsoleFixture *f = g_new0(ConsoleFixture, 1);
    hwaddr addr = !strcmp(name, "cre-t210") ? 0x70006000 : 0x03100000;
    cpu_create(ms->cpu_type);
    memory_region_add_subregion(get_system_memory(), 0, ms->ram);
    if (ms->firmware && load_image_targphys(ms->firmware, 0, ms->ram_size) <= 0) {
        error_report("Invalid CRE probe image");
        exit(1);
    }
    f->utc = !strcmp(name, "cre-t264");
    if (f->utc) {
        addr = 0x0c4e0000;
    }
    memory_region_init_io(&f->mmio, OBJECT(ms), &fixture_ops, f,
                          "cre-console", f->utc ? 0x8000 : 0x40);
    memory_region_add_subregion(get_system_memory(), addr, &f->mmio);
    qemu_register_reset(fixture_reset, f);
}

static void fixture_class(MachineClass *mc)
{
    mc->desc = "CRE Tegra console qtest fixture";
    mc->init = fixture_init;
    mc->max_cpus = 1;
    mc->default_cpu_type = "cortex-a57-arm-cpu";
    mc->default_ram_size = 1024 * 1024;
    mc->default_ram_id = "cre.ram";
    mc->no_serial = true;
}

static void t210_class(MachineClass *mc) { fixture_class(mc); }
static void t194_class(MachineClass *mc) { fixture_class(mc); }
static void t234_class(MachineClass *mc) { fixture_class(mc); }
static void t264_class(MachineClass *mc) { fixture_class(mc); }
DEFINE_MACHINE("cre-t210", t210_class)
DEFINE_MACHINE("cre-t194", t194_class)
DEFINE_MACHINE("cre-t234", t234_class)
DEFINE_MACHINE("cre-t264", t264_class)
