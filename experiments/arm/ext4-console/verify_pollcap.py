#!/usr/bin/env python3
"""Independent userspace boundary oracle for the exact experimental sdio_enable_func.
This is source-level behavior only, not a Linux/QEMU execution claim.
"""
import argparse, hashlib, pathlib, subprocess, tempfile
p=argparse.ArgumentParser()
p.add_argument("source",type=pathlib.Path)
p.add_argument("compiler",choices=["gcc","clang"])
p.add_argument("output",type=pathlib.Path)
a=p.parse_args()
a.output.mkdir(parents=True,exist_ok=True)
raw=a.source.read_bytes()
blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
if blob!="b774bf51981d05a446d5c48c0b0d4f54840f7b09": raise ValueError("pinned source drift")
patch=pathlib.Path(__file__).with_name("patch_poll_cap.py").resolve()
with tempfile.TemporaryDirectory() as d:
    src=pathlib.Path(d)/"drivers/mmc/core/sdio_io.c"
    src.parent.mkdir(parents=True)
    src.write_bytes(raw)
    subprocess.run(["python3",str(patch)],cwd=d,check=True)
    modified=src.read_bytes()
def extract(data,name):
    text=data.decode()
    b=text.index("int sdio_enable_func(")
    e=text.index("EXPORT_SYMBOL_GPL(sdio_enable_func);",b)
    return text[b:e].replace("int sdio_enable_func(","int "+name+"(",1)
header=r"""
#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#define SDIO_CCCR_IOEx 2
#define SDIO_CCCR_IORx 3
#define pr_debug(...) ((void)0)
static unsigned notices;
static char notice[100];
#define pr_notice(...) do { notices++; snprintf(notice,sizeof notice,__VA_ARGS__); } while(0)
struct sdio_func { unsigned vendor,device,num,enable_timeout; void *card; };
static unsigned long jiffies;
#define msecs_to_jiffies(n) (n)
#define time_after(a,b) ((long)((b)-(a))<0)
static unsigned reads,ioex_reads,ioex_writes,ready_at,error_at,step,fn,ioex_fail;
static void check(bool valid,const char *reason) {
    if (!valid) { fprintf(stderr,"FAIL %s\n",reason); exit(1); }
}
static int mmc_io_rw_direct(void *card,int wr,unsigned f,unsigned addr,unsigned in,unsigned char *out) {
    check(card!=NULL && f==0,"card/function");
    if (addr==SDIO_CCCR_IOEx && !wr) {
        ioex_reads++; if (ioex_fail==1) return -EIO;
        check(out!=NULL,"IOEx read pointer"); *out=0; return 0;
    }
    if (addr==SDIO_CCCR_IOEx && wr) {
        ioex_writes++; check(in==(1U<<fn) && out==NULL,"IOEx write");
        return ioex_fail==2 ? -EIO : 0;
    }
    check(addr==SDIO_CCCR_IORx && !wr && out!=NULL,"readiness access");
    reads++; check(reads<=256,"unbounded mock execution");
    jiffies+=step;
    if (reads==error_at) return -EIO;
    *out=reads==ready_at ? (unsigned char)(1U<<fn) : 0;
    return 0;
}
"""
suite=r"""
struct result { unsigned count, exread, exwrite, logs, exhausted; int rc; };
static unsigned total, controls, exhaustion, wraps;
static struct result expected(bool capped,unsigned ready,unsigned error,unsigned ticks,unsigned timeout,unsigned fail) {
    struct result o={0,1,0,capped?1:0,0,-EIO};
    if(fail==1) return o;
    o.exwrite=1;
    if(fail==2) return o;
    for(unsigned n=1;n<=256;n++) {
        if(capped && n>32) { o.rc=-ETIME; o.exhausted=1; return o; }
        o.count=n;
        if(n==error) { o.rc=-EIO; return o; }
        if(n==ready) { o.rc=0; return o; }
        if(n*ticks>timeout) { o.rc=-ETIME; return o; }
    }
    check(false,"oracle unbounded"); return o;
}
static struct result invoke(int (*f)(struct sdio_func *),struct sdio_func id,unsigned ready,unsigned error,unsigned ticks,unsigned fail,unsigned long start) {
    reads=ioex_reads=ioex_writes=notices=0;
    notice[0]=0; jiffies=start; ready_at=ready; error_at=error; step=ticks; fn=id.num; ioex_fail=fail;
    int rc=f(&id); unsigned cnt=0,ex=0;int logged=0;
    if(notices) {
        check(notices==1 && sscanf(notice,"CRE_POLL count=%u exhausted=%u rc=%d",&cnt,&ex,&logged)==3,"notice shape");
        check(cnt==reads && logged==rc,"notice/observed I/O discrepancy");
    }
    return (struct result){reads,ioex_reads,ioex_writes,notices,ex,rc};
}
static bool eq(struct result a,struct result b) {
    return a.count==b.count && a.exread==b.exread && a.exwrite==b.exwrite &&
           a.logs==b.logs && a.exhausted==b.exhausted && a.rc==b.rc;
}
int main(void) {
    const unsigned readiness[]={0,1,2,31,32,33,64}, errors[]={0,1,31,32,33};
    const unsigned steps[]={0,1,3}, deadlines[]={0,1,31,32,100};
    const unsigned long starts[]={0,ULONG_MAX-10};
    for(unsigned identity=0;identity<4;identity++) {
        bool fixture=identity==0;
        for(unsigned r=0;r<sizeof readiness/sizeof *readiness;r++)
        for(unsigned e=0;e<sizeof errors/sizeof *errors;e++)
        for(unsigned t=0;t<sizeof steps/sizeof *steps;t++)
        for(unsigned d=0;d<sizeof deadlines/sizeof *deadlines;d++)
        for(unsigned w=0;w<sizeof starts/sizeof *starts;w++)
        for(unsigned fail=0;fail<3;fail++) {
            unsigned ready=readiness[r],error=errors[e],ticks=steps[t],timeout=deadlines[d];
            if(!fixture && !ready && !error && !ticks && !fail) continue;
            struct sdio_func id={identity==1?0xfffd:0xfffe,identity==2?2:1,identity==3?2:1,timeout,(void*)1};
            struct result actual=invoke(candidate_enable,id,ready,error,ticks,fail,starts[w]);
            struct result want=expected(fixture,ready,error,ticks,timeout,fail);
            check(eq(actual,want),"candidate differs from independent oracle");
            total++; exhaustion+=actual.exhausted; wraps+=w;
            if(!fixture) {
                struct result old=invoke(original_enable,id,ready,error,ticks,fail,starts[w]);
                check(eq(actual,old),"non-fixture behavior changed"); controls++;
            }
        }
    }
    reads=ioex_reads=ioex_writes=notices=0;
    check(original_enable(NULL)==-EINVAL && candidate_enable(NULL)==-EINVAL &&
          reads==0 && ioex_reads==0 && ioex_writes==0 && notices==0,"null control");
    check(exhaustion>0 && controls>0 && wraps>0,"negative/control coverage");
    printf("BOUNDARY_RESULT cases=%u nonfixture_equivalence=%u count_exhaustion=%u wrap_start=%u null=PASS\n",total,controls,exhaustion,wraps);
    return 0;
}
"""
h=a.output/"harness.c"
h.write_text(header+extract(raw,"original_enable")+extract(modified,"candidate_enable")+suite)
for label,data in (("original",raw),("modified",modified),("patch_script",patch.read_bytes()),("harness",h.read_bytes())):
    print(label,hashlib.sha256(data).hexdigest(),flush=True)
subprocess.run([a.compiler,"--version"],check=True)
binary=a.output/"boundary-test"
subprocess.run([a.compiler,"-std=c11","-Wall","-Wextra","-Werror","-O2","-fsanitize=undefined","-fno-sanitize-recover=all",str(h),"-o",str(binary)],check=True)
subprocess.run([str(binary.resolve())],check=True,timeout=10)
binary.unlink()
