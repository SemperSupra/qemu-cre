/* SPDX-License-Identifier: GPL-2.0-only */
#include "console.h"
#include <stdio.h>
#include <stdlib.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%d: %s\n", __LINE__, #x); exit(1); } } while (0)
int main(void)
{
    CreConsole s = {0};
    uint32_t v = 0;
    CHECK(cre_access(&s, false, 20, 4, false, &v) == CRE_OK && v == 0x60);
    for (unsigned i = 0; i < 256; i++) {
        v = i;
        CHECK(cre_access(&s, false, 12, 1, true, &v) == CRE_OK);
        CHECK(cre_access(&s, false, 0, 4, true, &v) == (i < 128 ? CRE_TX : CRE_OK));
        CHECK(cre_access(&s, false, 4, 4, true, &v) == CRE_OK);
        CHECK((i < 128 ? s.ier : s.dlm) == i);
    }
    CHECK(s.dll == 255 && s.ier == 127);
    s = (CreConsole){0};
    CHECK(cre_access(&s, true, 32, 4, true, &v) == CRE_INVALID);
    CHECK(cre_access(&s, true, 0, 4, true, &v) == CRE_INVALID);
    v = 1;
    CHECK(cre_access(&s, true, 0, 4, true, &v) == CRE_OK);
    CHECK(cre_access(&s, true, 32, 4, true, &v) == CRE_TX);
    CHECK(cre_access(&s, true, 256, 4, false, &v) == CRE_OK && v == 1);
    CHECK(cre_access(&s, true, 260, 4, false, &v) == CRE_OK && v == 0);
    for (unsigned i = 0; i < 0x8000; i++) {
        CHECK(cre_access(&s, true, i, 1, true, &v) == CRE_INVALID);
        CHECK(cre_access(&s, false, i, 2, true, &v) == CRE_INVALID);
    }
    CHECK(cre_access(&s, false, 1, 4, true, &v) == CRE_INVALID);
    CHECK(cre_access(&s, false, 20, 4, true, &v) == CRE_INVALID);
    CHECK(cre_access(&s, true, 12, 4, true, &v) == CRE_INVALID);
    puts("PASS UART banking, UTC TX gating, width and offset controls");
}
