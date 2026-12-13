# MIPS executed-PC and successful-memory sensor

The initial source-exact executable prototype lives at [qualification/fixtures/rdte/cre-mips](../../qualification/fixtures/rdte/cre-mips). Its plugin and Python runner are exact public imports from [agent-dispatch #1566](https://github.com/SemperSupra/agent-dispatch/pull/1566), compiled against an exact [QEMU 8.2.2 GPL header](../../qualification/fixtures/rdte/quest3/vendor/qemu-8.2.2/qemu-plugin.h). QEMU/GDB producer code and artifacts remain provenance sources.

**Not connected:** This sensor has no admitted CRE workspace/Trace RMI/Observatory interface, target-specific FRITZ `meshd` correlation, privileged debugging authorization, causal joining across processes, or full-system device parity. Retire/rewrite upstream only after a separately qualified versioned public CRE module and consumer pins.
