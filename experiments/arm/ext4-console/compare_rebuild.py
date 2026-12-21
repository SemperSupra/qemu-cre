# SPDX-License-Identifier: MIT
"""Compare independently built actual bytes, distinguish source and runner drift."""
import hashlib,json,pathlib,sys
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
original,candidate=map(pathlib.Path,sys.argv[1:3])
names=("Image","cre_live.ko","kernel.config","kernel-candidate.patch","linux-source","apt-pins.txt","gcc.txt","ld.txt","kbuild-env.txt","fixture-sources.sha256","Module.symvers","module.lds","dpkg.tsv")
rows={n:{"original":sha(original/n),"rebuilt":sha(candidate/n),"equal":sha(original/n)==sha(candidate/n)} for n in names}
binary_equal=all(rows[n]["equal"] for n in ("Image","cre_live.ko"))
inputs_equal=all(rows[n]["equal"] for n in ("kernel.config","kernel-candidate.patch","linux-source","apt-pins.txt","gcc.txt","ld.txt","kbuild-env.txt","fixture-sources.sha256"))
verdict="REPRODUCED_BYTES_WITH_CAPTURED_INPUTS" if binary_equal and inputs_equal else "DIFFERENT_OR_INPUT_DRIFT"
print(json.dumps({"scope":"independent synthetic clean build","verdict":verdict,"binary_equal":binary_equal,"captured_inputs_equal":inputs_equal,"installed_inventory_equal":rows["dpkg.tsv"]["equal"],"files":rows},sort_keys=True))
if not (binary_equal and inputs_equal): sys.exit(1)
