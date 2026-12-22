# SPDX-License-Identifier: MIT
"""Source-pinned synthetic-only candidate; fail closed on source drift."""
from pathlib import Path
import hashlib
p=Path("drivers/mmc/core/sdio_io.c")
raw=p.read_bytes()
assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="b774bf51981d05a446d5c48c0b0d4f54840f7b09", "source drift"
s=raw.decode()
begin=s.index("int sdio_enable_func(")
end=s.index("EXPORT_SYMBOL_GPL(sdio_enable_func);",begin)
f=s[begin:end]
def replace(old,new):
    global f
    if f.count(old)!=1: raise ValueError("unexpected source: "+repr(old))
    f=f.replace(old,new)
replace("\tunsigned long timeout;", "\tunsigned long timeout;\n\tunsigned int cre_polls = 0;\n\tbool cre_fixture, cre_exhausted = false;")
replace("\tpr_debug(\"SDIO: Enabling", "\tcre_fixture = func->vendor == 0xfffe && func->device == 0x0001 && func->num == 1;\n\n\tpr_debug(\"SDIO: Enabling")
replace("\twhile (1) {\n", "\twhile (1) {\n\t\tif (cre_fixture) {\n\t\t\tif (cre_polls == 32) {\n\t\t\t\tcre_exhausted = true;\n\t\t\t\tret = -ETIME;\n\t\t\t\tgoto err;\n\t\t\t}\n\t\t\tcre_polls++;\n\t\t}\n")
replace("\treturn 0;\n\nerr:", "\tif (cre_fixture)\n\t\tpr_notice(\"CRE_POLL count=%u exhausted=%u rc=0\\n\", cre_polls, (unsigned int)cre_exhausted);\n\treturn 0;\n\nerr:")
replace("\treturn ret;", "\tif (cre_fixture)\n\t\tpr_notice(\"CRE_POLL count=%u exhausted=%u rc=%d\\n\", cre_polls, (unsigned int)cre_exhausted, ret);\n\treturn ret;")
# Synthetic-only pacing. Never extend the read budget; observe elapsed enable time.
replace("\tunsigned int cre_polls = 0;", "\tunsigned int cre_polls = 0;\n\tu64 cre_start_ns = 0;")
replace("\ttimeout = jiffies + msecs_to_jiffies(func->enable_timeout);", "\ttimeout = jiffies + msecs_to_jiffies(func->enable_timeout);\n\tif (cre_fixture)\n\t\tcre_start_ns = ktime_get_ns();")
replace("\t\t\tcre_polls++;", "\t\t\tif (cre_polls && time_after(jiffies, timeout)) {\n\t\t\t\tret = -ETIME;\n\t\t\t\tgoto err;\n\t\t\t}\n\t\t\tcre_polls++;")
replace("\t\tif (time_after(jiffies, timeout))\n\t\t\tgoto err;", "\t\tif (time_after(jiffies, timeout))\n\t\t\tgoto err;\n\t\tif (cre_fixture && cre_polls < 32)\n\t\t\tusleep_range(1000, 1500);")
replace("\treturn 0;\n\nerr:", "\tif (cre_fixture && cre_start_ns)\n\t\tpr_notice(\"CRE_PACE elapsed_ns=%llu\\n\", (unsigned long long)(ktime_get_ns() - cre_start_ns));\n\treturn 0;\n\nerr:")
replace("\treturn ret;", "\tif (cre_fixture && cre_start_ns)\n\t\tpr_notice(\"CRE_PACE elapsed_ns=%llu\\n\", (unsigned long long)(ktime_get_ns() - cre_start_ns));\n\treturn ret;")
s=s[:begin]+f+s[end:]
old="#include <linux/kernel.h>\n"
if s.count(old)!=1: raise ValueError("header pin")
p.write_text(s.replace(old, old+"#include <linux/delay.h>\n#include <linux/ktime.h>\n"))
