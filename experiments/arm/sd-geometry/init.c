// SPDX-License-Identifier: MIT
// PID 1 for the synthetic SD fixture. Only the guest tracing controls are changed.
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
#include <unistd.h>

#define TR "/sys/kernel/tracing/"
static _Alignas(4096) unsigned char memory[256 * 512];

static _Noreturn void finish(const char *state)
{
    printf("CRE_SD END %s\n", state);
    for (;;) pause();
}

static int put(const char *path, const char *s)
{
    int fd = open(path, O_WRONLY | O_TRUNC);
    if (fd < 0) return 0;
    int ok = write(fd, s, strlen(s)) == (ssize_t)strlen(s);
    close(fd);
    return ok;
}

static int tracing(void)
{
    if (mount("tracefs", TR, "tracefs", 0, NULL) && errno != EBUSY) return 0;
    return put(TR "tracing_on", "0") &&
           put(TR "events/mmc/mmc_request_start/enable", "1") &&
           put(TR "events/mmc/mmc_request_done/enable", "1");
}

static void dump(void)
{
    if (!put(TR "tracing_on", "0")) return;
    FILE *f = fopen(TR "trace", "r");
    if (!f) return;
    char line[2048];
    unsigned count = 0;
    while (fgets(line, sizeof(line), f)) {
        char *s = strstr(line, "mmc_request_");
        if (!s || !strchr(s, '\n')) continue;
        if (++count > 64) { puts("TRACE OVERFLOW"); break; }
        printf("TRACE %s", s);
    }
    fclose(f);
}

static void stats(const char *tag)
{
    unsigned long long reads, sectors;
    FILE *f = fopen("/sys/class/block/mmcblk0/stat", "r");
    if (!f || fscanf(f, "%llu %*s %llu", &reads, &sectors) != 2) finish("FAIL");
    fclose(f);
    printf("%s %llu %llu\n", tag, reads, sectors);
}

int main(void)
{
    if (getpid() != 1) return 2;
    setvbuf(stdout, NULL, _IONBF, 0);
    if (mount("sysfs", "/sys", "sysfs", 0, NULL) ||
        mount("devtmpfs", "/dev", "devtmpfs", 0, NULL)) finish("FAIL");
    char parent[PATH_MAX], dev[PATH_MAX];
    for (int i = 0; i < 100 && access("/dev/mmcblk0", F_OK); ++i) usleep(100000);
    if (!realpath("/sys/bus/platform/drivers/sdhost-bcm2835/3f202000.mmc", parent) ||
        !realpath("/sys/class/block/mmcblk0/device", dev) ||
        strncmp(parent, dev, strlen(parent)) || dev[strlen(parent)] != '/') finish("FAIL");
    int fd = open("/dev/mmcblk0", O_DIRECT | O_RDONLY | O_NOFOLLOW);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || !S_ISBLK(st.st_mode) ||
        st.st_rdev != makedev(179, 0)) finish("FAIL");
    int trace = tracing();
    printf("SDHOST mmcblk0 trace=%d\n", trace);
    const unsigned lba[] = {1024, 4096, 8192}, blocks[] = {64, 200, 256};
    for (unsigned i = 0; i < 3; ++i) {
        size_t bytes = blocks[i] * 512;
        printf("BEGIN %u %u\n", lba[i], blocks[i]);
        stats("BEFORE");
        trace = trace && put(TR "trace", "\n") && put(TR "tracing_on", "1");
        ssize_t got = pread(fd, memory, bytes, 512LL * lba[i]);
        int err = errno;
        if (trace) dump();
        stats("AFTER");
        if (got != (ssize_t)bytes) {
            printf("SHORT %zd %d\n", got, got < 0 ? err : 0);
            finish("FAIL");
        }
        uint32_t crc = UINT32_MAX;
        for (size_t j = 0; j < bytes; ++j) {
            crc ^= memory[j];
            for (int bit = 0; bit < 8; ++bit)
                crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
        }
        printf("READ %zu %08x\n", bytes, (unsigned)~crc);
    }
    close(fd);
    finish("READ");
}
