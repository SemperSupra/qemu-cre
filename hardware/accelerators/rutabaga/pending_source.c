/* Generic disposable Linux guest: stock vGEM and DMA-BUF pending sync_file source. */
#define _GNU_SOURCE
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/reboot.h>
#include <sys/ioctl.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <errno.h>
#include <poll.h>
#include <linux/sync_file.h>
#include <linux/dma-buf.h>
#include <string.h>
#include <drm.h>
#include <drm_mode.h>
#include <stddef.h>
/* Minimal stable Linux vGEM UAPI: include/uapi/drm/vgem_drm.h.
 * Do not depend on distro libdrm-dev packaging this optional header. */
struct cre_vgem_attach { uint32_t handle, flags, out_fence, pad; };
struct cre_vgem_signal { uint32_t fence, flags; };
#define CRE_VGEM_FENCE_WRITE 1u
#define CRE_VGEM_FENCE_ATTACH DRM_IOWR(DRM_COMMAND_BASE + 1, struct cre_vgem_attach)
#define CRE_VGEM_FENCE_SIGNAL DRM_IOW(DRM_COMMAND_BASE + 2, struct cre_vgem_signal)
_Static_assert(sizeof(struct cre_vgem_attach)==16 && offsetof(struct cre_vgem_attach,flags)==4 && offsetof(struct cre_vgem_attach,out_fence)==8 && offsetof(struct cre_vgem_attach,pad)==12,"attach ABI");
_Static_assert(sizeof(struct cre_vgem_signal)==8 && offsetof(struct cre_vgem_signal,flags)==4,"signal ABI");
#if defined(__has_include) && !defined(CRE_VGEM_NO_SYSTEM_HEADER)
#if __has_include(<vgem_drm.h>)
#include <vgem_drm.h>
_Static_assert(sizeof(struct cre_vgem_attach)==sizeof(struct drm_vgem_fence_attach) && offsetof(struct drm_vgem_fence_attach,out_fence)==8,"system attach ABI");
_Static_assert(sizeof(struct cre_vgem_signal)==sizeof(struct drm_vgem_fence_signal),"system signal ABI");
_Static_assert(CRE_VGEM_FENCE_WRITE==VGEM_FENCE_WRITE && CRE_VGEM_FENCE_ATTACH==DRM_IOCTL_VGEM_FENCE_ATTACH && CRE_VGEM_FENCE_SIGNAL==DRM_IOCTL_VGEM_FENCE_SIGNAL,"system command ABI");
#endif
#endif
static _Noreturn void finish(const char *state,int rc){
    printf("SOURCE_END %s %d\n",state,rc);sleep(1);reboot(RB_POWER_OFF);for(;;)pause();
}
static int close_checked(int fd){
    if(close(fd))return -1;
    errno=0;return fcntl(fd,F_GETFD)==-1&&errno==EBADF?0:-1;
}
static int status(int e,const char *label,int fd,int expected){
    struct sync_file_info i={0};errno=0;int rc=ioctl(fd,SYNC_IOC_FILE_INFO,&i),err=errno;
    printf("SYNC_INFO %d %s %d %d %d %u\n",e,label,rc,err,i.status,i.num_fences);
    return rc==0&&i.status==expected&&i.num_fences>0?0:-1;
}
static int observe(int e,const char *label,int fd,int ms,int ready){
    struct pollfd p={.fd=fd,.events=POLLIN};errno=0;int rc=poll(&p,1,ms),err=errno;
    printf("SYNC_POLL %d %s %d %d %d %d\n",e,label,ms,rc,err,p.revents);
    return ready?(rc==1&&(p.revents&POLLIN)&&!(p.revents&(POLLERR|POLLHUP|POLLNVAL))?0:-1):(rc==0&&!p.revents?0:-1);
}
static int run_case(int fd,int e,int hold){
    struct drm_mode_create_dumb b={.width=64,.height=64,.bpp=32};
    struct drm_prime_handle p={.flags=DRM_CLOEXEC|DRM_RDWR,.fd=-1};
    struct cre_vgem_attach a={.flags=CRE_VGEM_FENCE_WRITE};
    struct dma_buf_export_sync_file x={.flags=DMA_BUF_SYNC_READ,.fd=-1};
    int base=-1,pending=-1,dmabuf=-1,attached=0,ret=-1;uint32_t handle=0;
    const char *stage="create";
    printf("CASE_BEGIN %d %d\n",e,hold);
    errno=0;int rc=ioctl(fd,DRM_IOCTL_MODE_CREATE_DUMB,&b),err=errno;
    printf("SOURCE_CREATE %d %d %d %u %u %llu\n",e,rc,err,b.handle,b.pitch,(unsigned long long)b.size);
    if(rc||!b.handle||b.pitch<256||b.size<(uint64_t)b.pitch*64)goto done;
    handle=b.handle;p.handle=handle;stage="prime-export";
    errno=0;rc=ioctl(fd,DRM_IOCTL_PRIME_HANDLE_TO_FD,&p);err=errno;
    printf("PRIME_EXPORT %d %d %d %d\n",e,rc,err,p.fd);
    if(rc||p.fd<0)goto done;
    dmabuf=p.fd;stage="invalid-flags";
    struct dma_buf_export_sync_file invalid={.flags=0,.fd=-1};
    errno=0;rc=ioctl(dmabuf,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&invalid);err=errno;
    printf("INVALID_EXPORT %d %d %d %d\n",e,rc,err,invalid.fd);
    if(rc!=-1||err!=EINVAL||invalid.fd!=-1){if(!rc&&invalid.fd>=0)close(invalid.fd);goto done;}
    stage="baseline-export";
    errno=0;rc=ioctl(dmabuf,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&x);err=errno;
    printf("SYNC_EXPORT %d BASE %d %d %d\n",e,rc,err,x.fd);
    if(rc||x.fd<0)goto done;
    base=x.fd;stage="baseline-status";
    if(status(e,"BASE",base,1)||observe(e,"BASE",base,0,1))goto done;
    if(close_checked(base)){base=-1;stage="baseline-close";goto done;}
    printf("SOURCE_CLOSE %d BASE %d\n",e,base);base=-1;
    stage="attach";a.handle=handle;
    errno=0;rc=ioctl(fd,CRE_VGEM_FENCE_ATTACH,&a);err=errno;
    printf("VGEM_ATTACH %d %d %d %u\n",e,rc,err,a.out_fence);
    if(rc||!a.out_fence)goto done;
    attached=1;stage="pending-export";x.fd=-1;
    errno=0;rc=ioctl(dmabuf,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&x);err=errno;
    printf("SYNC_EXPORT %d PENDING %d %d %d\n",e,rc,err,x.fd);
    if(rc||x.fd<0)goto done;
    pending=x.fd;stage="pending-status";
    if(status(e,"PENDING",pending,0)||observe(e,"HELD",pending,hold,0)||status(e,"PRE_SIGNAL",pending,0))goto done;
    stage="explicit-signal";
    struct cre_vgem_signal sig={.fence=a.out_fence};
    errno=0;rc=ioctl(fd,CRE_VGEM_FENCE_SIGNAL,&sig);err=errno;
    printf("VGEM_SIGNAL %d %d %d %u\n",e,rc,err,sig.fence);
    if(rc)goto done;
    attached=0;stage="completed-status";
    if(observe(e,"RELEASED",pending,1000,1)||status(e,"RELEASED",pending,1))goto done;
    ret=0;stage="retired";
done:
    if(attached){
        struct cre_vgem_signal sig={.fence=a.out_fence};errno=0;int clean=ioctl(fd,CRE_VGEM_FENCE_SIGNAL,&sig);
        printf("CLEANUP_SIGNAL %d %d %d\n",e,clean,errno);if(clean)ret=-1;
    }
    if(base>=0){int clean=close_checked(base);printf("SOURCE_CLEANUP %d BASE %d\n",e,clean);if(clean)ret=-1;}
    if(pending>=0){int clean=close_checked(pending);printf("SOURCE_CLOSE %d PENDING %d %d\n",e,pending,clean);if(clean)ret=-1;}
    if(dmabuf>=0){int clean=close_checked(dmabuf);printf("SOURCE_CLOSE %d DMABUF %d %d\n",e,dmabuf,clean);if(clean)ret=-1;}
    if(handle){struct drm_mode_destroy_dumb d={.handle=handle};errno=0;int clean=ioctl(fd,DRM_IOCTL_MODE_DESTROY_DUMB,&d);printf("SOURCE_RETIRE %d %d %d %u\n",e,clean,errno,handle);if(clean)ret=-1;}
    printf("CASE_END %d %s %d\n",e,stage,ret);
    return ret;
}
int main(void){
    setbuf(stdout,0);
    if(mount("devtmpfs","/dev","devtmpfs",0,0)&&errno!=EBUSY)finish("devtmpfs",1);
    FILE *f=fopen("/modules","r");if(!f)finish("modules",1);
    char path[256];
    while(fgets(path,sizeof(path),f)){
        path[strcspn(path,"\r\n")]=0;int m=open(path,O_RDONLY|O_CLOEXEC);
        if(m<0){printf("MODULE %s -1 %d\n",path,errno);continue;}
        errno=0;long rc=syscall(SYS_finit_module,m,"",0);int err=errno;close(m);
        printf("MODULE %s %ld %d\n",path,rc,err);
    }
    fclose(f);
    int fd=-1;
    for(int k=0;k<16;k++){
        char card[64],name[64]={0};snprintf(card,sizeof(card),"/dev/dri/card%d",k);
        int probe=open(card,O_RDWR|O_CLOEXEC);if(probe<0)continue;
        struct drm_version v={.name_len=sizeof(name)-1,.name=name};
        errno=0;int rc=ioctl(probe,DRM_IOCTL_VERSION,&v);int err=errno;
        printf("DEVICE %d %d %d %.63s\n",k,rc,err,name);
        if(!rc&&!strcmp(name,"vgem")){fd=probe;break;}close(probe);
    }
    if(fd<0)finish("vgem-unavailable",2);
    printf("SELECTED vgem\n");
    struct drm_get_cap c={.capability=DRM_CAP_PRIME};
    errno=0;int rc=ioctl(fd,DRM_IOCTL_GET_CAP,&c),err=errno;
    printf("PRIME_CAP %d %d %llu\n",rc,err,(unsigned long long)c.value);
    if(rc||!(c.value&DRM_PRIME_CAP_EXPORT)){close(fd);finish("prime-export-unavailable",2);}
    int r0=run_case(fd,0,100),r1=run_case(fd,1,250);
    int clean=close_checked(fd);printf("DEVICE_CLOSE %d\n",clean);
    finish(!r0&&!r1&&!clean?"retired":"case-failed",!r0&&!r1&&!clean?0:1);
}
