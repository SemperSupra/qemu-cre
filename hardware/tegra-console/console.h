/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef CRE_TEGRA_CONSOLE_H
#define CRE_TEGRA_CONSOLE_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t lcr, dll, dlm, ier, enabled;
} CreConsole;

enum { CRE_INVALID = -1, CRE_OK = 0, CRE_TX = 1 };

/* Synchronous sink. CRE_TX transfers exactly the low byte to the caller. */
static inline int cre_access(CreConsole *s, bool utc, unsigned off,
                             unsigned size, bool write, uint32_t *v)
{
    uint8_t *reg = NULL;
    if ((off & 3) || (size != 4 && (utc || size != 1))) {
        return CRE_INVALID;
    }
    if (utc) {
        switch (off) {
        case 0:
            reg = &s->enabled;
            if (write && *v > 1) {
                return CRE_INVALID;
            }
            break;
        case 0x20:
            return write && s->enabled ? CRE_TX : CRE_INVALID;
        case 0x100:
        case 0x104:
            if (write) {
                return CRE_INVALID;
            }
            *v = off == 0x100 ? 1 : 0; /* empty, occupancy zero */
            return CRE_OK;
        default:
            return CRE_INVALID;
        }
    } else {
        switch (off) {
        case 0:
            if (!(s->lcr & 0x80)) {
                return write ? CRE_TX : CRE_INVALID;
            }
            reg = &s->dll;
            break;
        case 4:
            reg = (s->lcr & 0x80) ? &s->dlm : &s->ier;
            break;
        case 12:
            reg = &s->lcr;
            break;
        case 20:
            if (write) {
                return CRE_INVALID;
            }
            *v = 0x60; /* THRE | TEMT */
            return CRE_OK;
        default:
            return CRE_INVALID;
        }
    }
    if (write) {
        *reg = (uint8_t)*v;
    } else {
        *v = *reg;
    }
    return CRE_OK;
}
#endif
