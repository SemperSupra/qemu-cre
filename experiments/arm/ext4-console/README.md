# Linux interrupt receipt replay

Run python3 read_irq.py PATH_TO_UART for the fixed four-CPU Pi 3B profile from [#120](https://github.com/SemperSupra/qemu-cre/pull/120). Run python3 test_irq_order.py for synthetic controls. MIT, standard library. The producer’s exact order is IRQ 60/62/98 before, disk before, disk after, IRQ 60/62/98 after. Count only complete warm and direct pairs. A report describes associations within a fixed workload, without causal or hardware inference. No retained inputs ship with this analyzer.
