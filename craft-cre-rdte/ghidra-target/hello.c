/* Synthetic analysis target for the ghidra-candidate RDTE job.
 * Compiled in-job (gcc, not stripped) so Ghidra headless analysis has
 * known symbols to find: craft_cre_add and main. */
#include <stdio.h>

static int craft_cre_add(int a, int b)
{
    return a + b;
}

int main(void)
{
    int total = craft_cre_add(19, 23);
    printf("CRAFT_CRE_GHIDRA_SYNTHETIC_TARGET total=%d\n", total);
    return 0;
}
