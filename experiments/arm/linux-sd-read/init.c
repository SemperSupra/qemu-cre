// SPDX-License-Identifier: MIT
// Read-only Linux guest control for a synthetic SD card.
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

#define DRIVER "/sys/bus/platform/drivers/sdhost-bcm2835/3f202000.mmc"
static _Alignas(4096) unsigned char buf[32768];

static _Noreturn void done(const char *state)
{
    printf("CRE_SD END %s\n", state);
    for (;;) pause();
}

static _Noreturn void fail(const char *stage)
{
    printf("CRE_SD ERROR %s %d\n", stage, errno);
    done("FAIL");
}

static void mount_fs(const char *type, const char *path)
{
    if (mount(type, path, type, 0, NULL) && errno != EBUSY)
        fail(type);
}

static uint32_t crc32_ieee(size_t len)
{
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < len; ++i) {
        crc ^= buf[i];
        for (int j = 0; j < 8; ++j)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
    }
    return ~crc;
}

static void stats(unsigned n, const char *tag)
{
    char path[80];
    unsigned long long reads, sectors;
    snprintf(path, sizeof(path), "/sys/class/block/mmcblk%u/stat", n);
    FILE *f = fopen(path, "r");
    if (!f || fscanf(f, "%llu %*s %llu", &reads, &sectors) != 2)
        fail("stat");
    fclose(f);
    printf("CRE_SD %s %llu %llu\n", tag, reads, sectors);
}

static _Noreturn void probe(unsigned n)
{
    const unsigned sectors[] = {32, 256, 512};
    char path[80];
    struct stat st;
    unsigned maj, min;
    snprintf(path, sizeof(path), "/sys/class/block/mmcblk%u/dev", n);
    FILE *f = fopen(path, "r");
    if (!f || fscanf(f, "%u:%u", &maj, &min) != 2)
        fail("devno");
    fclose(f);
    snprintf(path, sizeof(path), "/dev/mmcblk%u", n);
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_DIRECT | O_NOFOLLOW);
    if (fd < 0 || fstat(fd, &st) || !S_ISBLK(st.st_mode) ||
        st.st_rdev != makedev(maj, min))
        fail("open");
    printf("CRE_SD DEVICE mmcblk%u\n", n);
    stats(n, "BEFORE");
    for (unsigned i = 0; i < 3; ++i) {
        size_t len = i ? sizeof(buf) : 512;
        ssize_t got = pread(fd, buf, len, (off_t)sectors[i] * 512);
        if (got < 0) fail("pread");
        if ((size_t)got != len) {
            errno = EIO;
            fail("short");
        }
        printf("CRE_SD READ %u %zu %08x\n", sectors[i], len,
               (unsigned)crc32_ieee(len));
    }
    stats(n, "AFTER");
    close(fd);
    done("READ");
}

int main(void)
{
    if (getpid() != 1) return 2;
    setvbuf(stdout, NULL, _IONBF, 0);
    puts("CRE_SD INIT");
    mount_fs("proc", "/proc");
    mount_fs("sysfs", "/sys");
    mount_fs("devtmpfs", "/dev");

    struct utsname u;
    char model[256] = {0};
    int fd = open("/proc/device-tree/model", O_RDONLY);
    if (fd < 0 || read(fd, model, sizeof(model)-1) <= 0 || uname(&u))
        fail("identity");
    close(fd);
    printf("CRE_SD MODEL %s\n", model);
    printf("CRE_SD RELEASE %s\n", u.release);
    if (strncmp(model, "Raspberry Pi ", 13) || strcmp(u.sysname, "Linux")) {
        errno = EINVAL;
        fail("platform");
    }

    char controller[PATH_MAX], device[PATH_MAX], path[80];
    int bound = 0;
    for (int tick = 0; tick <= 120; ++tick) {
        if (realpath(DRIVER, controller)) {
            if (!bound) puts("CRE_SD DRIVER sdhost-bcm2835 3f202000.mmc");
            bound = 1;
            size_t len = strlen(controller);
            for (unsigned n = 0; n < 16; ++n) {
                snprintf(path, sizeof(path), "/sys/class/block/mmcblk%u/device", n);
                if (realpath(path, device) && !strncmp(device, controller, len)
                    && device[len] == '/') {
                    snprintf(path, sizeof(path), "/dev/mmcblk%u", n);
                    if (access(path, F_OK) == 0) probe(n);
                    if (tick == 120) fail("node");
                }
            }
        } else if (bound) {
            fail("unbound");
        }
        if (tick < 120) usleep(100000);
    }
    if (!bound) fail("driver");
    done("ABSENT");
}
