/* Generic Linux DRM explicit input/output fence rejection and recovery. */
#define _GNU_SOURCE
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/reboot.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <sys/random.h>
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


static _Noreturn void end(const char *stage,int rc){
    printf("SCANOUT_END %s %d\n",stage,rc);
    sleep(1);
    reboot(RB_POWER_OFF);
    for(;;)pause();
}
static int call(int fd,unsigned long op,void *arg,const char *label){
    errno=0;
    int rc=ioctl(fd,op,arg),err=errno;
    printf("KMS %s %d %d\n",label,rc,err);
    return rc;
}
struct canvas {uint32_t handle,fb,pitch;uint64_t size;void *mem;int imported;};
static int paint(int fd,struct canvas *b,uint32_t w,uint32_t h,unsigned frame){
    struct drm_mode_create_dumb req={.width=w,.height=h,.bpp=32};
    if(call(fd,DRM_IOCTL_MODE_CREATE_DUMB,&req,"create"))return -1;
    b->handle=req.handle;b->size=req.size;b->pitch=req.pitch;
    if(!b->handle||b->pitch<w*4||b->size<(uint64_t)b->pitch*h||b->size>64*1024*1024)return -1;
    struct drm_mode_map_dumb m={.handle=b->handle};
    if(call(fd,DRM_IOCTL_MODE_MAP_DUMB,&m,"map"))return -1;
    b->mem=mmap(NULL,b->size,PROT_READ|PROT_WRITE,MAP_SHARED,fd,m.offset);
    if(b->mem==MAP_FAILED)return -1;
    const uint32_t colors[4][4]={{0xff0000,0x00ff00,0x0000ff,0xffffff},{0x00ffff,0xff00ff,0xffff00,0x000000},{0x0000ff,0xffffff,0xff0000,0x00ff00},{0xffff00,0x000000,0x00ffff,0xff00ff}};
    if(frame>=16)return -1;
    printf("BUFFER %u %u %u %u %llu\n",frame,w,h,b->pitch,(unsigned long long)b->size);
    for(uint32_t y=0;y<h;y++){
        uint32_t *p=(uint32_t*)((char*)b->mem+(size_t)y*b->pitch);
        for(uint32_t x=0;x<w;x++)p[x]=colors[frame%4][(y>=h/2?2:0)+(x>=w/2?1:0)] ^ ((frame/4)*0x111111u);
    }
    return 0;
}
static int attach(int fd,struct canvas *b,uint32_t w,uint32_t h){
    struct drm_mode_fb_cmd f={.width=w,.height=h,.pitch=b->pitch,.bpp=32,.depth=24,.handle=b->handle};
    if(call(fd,DRM_IOCTL_MODE_ADDFB,&f,"addfb"))return -1;
    b->fb=f.fb_id;
    return b->fb?0:-1;
}
static int canvas(int fd,struct canvas *b,uint32_t w,uint32_t h,unsigned frame){
    if(paint(fd,b,w,h,frame))return -1;
    return attach(fd,b,w,h);
}
static int retire(int fd,struct canvas *b){
    struct drm_mode_destroy_dumb d={.handle=b->handle};
    int bad=0;
    if(!b->imported)bad|=munmap(b->mem,b->size)!=0;
    bad|=call(fd,DRM_IOCTL_MODE_RMFB,&b->fb,"rmfb")!=0;
    if(b->imported){
        struct drm_gem_close g={.handle=b->handle};
        bad|=call(fd,DRM_IOCTL_GEM_CLOSE,&g,"consumer-close")!=0;
    }else bad|=call(fd,DRM_IOCTL_MODE_DESTROY_DUMB,&d,"destroy")!=0;
    return bad;
}
/* Discover standard, advertised plane properties without hardcoded IDs. */
static int objprop(int fd,uint32_t object,uint32_t type,const char *name,uint32_t *id,uint64_t *value){
    struct drm_mode_obj_get_properties q={.obj_id=object,.obj_type=type};
    if(ioctl(fd,DRM_IOCTL_MODE_OBJ_GETPROPERTIES,&q)||!q.count_props||q.count_props>128)return -1;
    uint32_t ids[128];uint64_t vals[128];uint32_t count=q.count_props;
    q.props_ptr=(uintptr_t)ids;q.prop_values_ptr=(uintptr_t)vals;
    if(ioctl(fd,DRM_IOCTL_MODE_OBJ_GETPROPERTIES,&q)||q.count_props>count)return -1;
    for(uint32_t i=0;i<q.count_props;i++){
        struct drm_mode_get_property p={.prop_id=ids[i]};
        if(ioctl(fd,DRM_IOCTL_MODE_GETPROPERTY,&p))return -1;
        if(!strncmp(p.name,name,sizeof(p.name))){*id=ids[i];*value=vals[i];return 0;}
    }return -1;
}
static int prop(int fd,uint32_t plane,const char *name,uint32_t *id,uint64_t *value){
    return objprop(fd,plane,DRM_MODE_OBJECT_PLANE,name,id,value);
}
static uint32_t primary(int fd,uint32_t cid){
    struct drm_mode_get_plane_res r={0};
    if(ioctl(fd,DRM_IOCTL_MODE_GETPLANERESOURCES,&r)||!r.count_planes||r.count_planes>128)return 0;
    uint32_t ids[128],count=r.count_planes;r.plane_id_ptr=(uintptr_t)ids;
    if(ioctl(fd,DRM_IOCTL_MODE_GETPLANERESOURCES,&r)||r.count_planes>count)return 0;
    for(uint32_t i=0;i<r.count_planes;i++){
        struct drm_mode_get_plane p={.plane_id=ids[i]};uint32_t propid=0;uint64_t value=0;
        if(!ioctl(fd,DRM_IOCTL_MODE_GETPLANE,&p)&&p.crtc_id==cid&&!prop(fd,ids[i],"type",&propid,&value)&&value==1)return ids[i];
    }return 0;
}
static int wait_readable(int fd){
    struct pollfd p={.fd=fd,.events=POLLIN};int n=poll(&p,1,5000);
    return n==1&&(p.revents&POLLIN)&&!(p.revents&(POLLERR|POLLHUP|POLLNVAL));
}
static int close_checked(int fd){
    if(close(fd))return -1;
    errno=0;return fcntl(fd,F_GETFD)==-1&&errno==EBADF?0:-1;
}
static int no_event(int fd){
    struct pollfd p={.fd=fd,.events=POLLIN};return poll(&p,1,0)==0;
}
static int reject(int fd,unsigned e,unsigned sample,uint32_t plane,uint32_t cid,uint32_t fbprop,uint32_t inprop,uint32_t outprop,uint32_t fb,int badfd,const char *kind){
    int fence=-1;uint64_t token=(uint64_t)sample+1;
    uint32_t objects[2]={plane,cid},counts[2]={2,1},props[3]={fbprop,inprop,outprop};
    uint64_t values[3]={fb,(uint64_t)badfd,(uintptr_t)&fence};
    struct drm_mode_atomic a={.flags=DRM_MODE_ATOMIC_NONBLOCK|DRM_MODE_PAGE_FLIP_EVENT,.count_objs=2,.objs_ptr=(uintptr_t)objects,.count_props_ptr=(uintptr_t)counts,.props_ptr=(uintptr_t)props,.prop_values_ptr=(uintptr_t)values,.user_data=token};
    if(!no_event(fd))return -1;
    printf("INVALID_INPUT %u %u %s %d %u %llu\n",e,sample,kind,badfd,fb,(unsigned long long)token);
    errno=0;int rc=ioctl(fd,DRM_IOCTL_MODE_ATOMIC,&a),err=errno;
    printf("REJECTED %u %u %d %d %d\n",e,sample,rc,err,fence);
    if(rc!=-1||err!=EINVAL||fence!=-1||!no_event(fd)){if(fence>=0)close(fence);return -1;}
    printf("NO_EVENT %u %u 0\n",e,sample);
    return 0;
}
static int submit(int fd,unsigned e,unsigned sample,uint32_t plane,uint32_t cid,uint32_t fbprop,uint32_t inprop,uint32_t outprop,uint32_t fb,int input,int *keep){
    int fence=-1;uint64_t token=(uint64_t)sample+1;
    uint32_t objects[2]={plane,cid},counts[2]={2,1},props[3]={fbprop,inprop,outprop};
    uint64_t values[3]={fb,(uint64_t)(int64_t)input,(uintptr_t)&fence};
    struct drm_mode_atomic a={.flags=DRM_MODE_ATOMIC_NONBLOCK|DRM_MODE_PAGE_FLIP_EVENT,.count_objs=2,.objs_ptr=(uintptr_t)objects,.count_props_ptr=(uintptr_t)counts,.props_ptr=(uintptr_t)props,.prop_values_ptr=(uintptr_t)values,.user_data=token};
    if(!no_event(fd))return -1;
    if(input>=0){
        struct sync_file_info in={0};
        if(ioctl(input,SYNC_IOC_FILE_INFO,&in)||in.status!=1||!in.num_fences)return -1;
        printf("INPUT_VALID %u %u %d %d %u\n",e,sample,input,in.status,in.num_fences);
    }
    printf("FENCE_REQUEST %u %u %llu %u %d\n",e,sample,(unsigned long long)token,fb,input);
    errno=0;int rc=ioctl(fd,DRM_IOCTL_MODE_ATOMIC,&a),err=errno;
    printf("ATOMIC_NONBLOCK %u %u %d %d\n",e,sample,rc,err);
    if(rc||fence<0||fcntl(fence,F_GETFD)<0){if(fence>=0)close(fence);return -1;}
    if(input>=0){
        if(fence==input||close_checked(input)){close(fence);return -1;}
        printf("INPUT_CLOSED %u %u %d\n",e,sample,input);
    }
    printf("FENCE_FD %u %u %d\n",e,sample,fence);
    if(!wait_readable(fence)){close(fence);return -1;}
    struct sync_file_info info={0};
    if(ioctl(fence,SYNC_IOC_FILE_INFO,&info)||info.status!=1||!info.num_fences){close(fence);return -1;}
    printf("FENCE_SIGNALED %u %u %d %u\n",e,sample,info.status,info.num_fences);
    if(!wait_readable(fd)){close(fence);return -1;}
    struct drm_event_vblank ev={0};ssize_t n=read(fd,&ev,sizeof(ev));
    if(n!=(ssize_t)sizeof(ev)||ev.base.type!=DRM_EVENT_FLIP_COMPLETE||ev.base.length!=sizeof(ev)||ev.user_data!=token||ev.crtc_id!=cid||ev.tv_usec>=1000000){close(fence);return -1;}
    printf("FLIP_COMPLETE %u %u %llu %u %u %u %u\n",e,sample,(unsigned long long)ev.user_data,ev.crtc_id,ev.sequence,ev.tv_sec,ev.tv_usec);
    if(keep){
        *keep=fence;printf("FENCE_RETAINED %u %u %d\n",e,sample,fence);
    }else{
        if(close_checked(fence))return -1;
        printf("FENCE_CLOSED %u %u %d\n",e,sample,fence);
    }
    return 0;
}
static int find_driver(const char *driver){
    for(int k=0;k<16;k++){
        char card[64],name[64]={0};snprintf(card,sizeof(card),"/dev/dri/card%d",k);
        int fd=open(card,O_RDWR|O_CLOEXEC);if(fd<0)continue;
        struct drm_version v={.name_len=sizeof(name)-1,.name=name};
        errno=0;int rc=ioctl(fd,DRM_IOCTL_VERSION,&v),err=errno;
        printf("P1_DEVICE %d %d %d %s\n",k,rc,err,name);
        if(!rc&&!strcmp(name,driver))return fd;
        close(fd);
    }return -1;
}
static int p1info(unsigned e,const char *label,int fd,int expected){
    struct sync_file_info i={0};errno=0;int rc=ioctl(fd,SYNC_IOC_FILE_INFO,&i),err=errno;
    printf("P1_INFO %u %s %d %d %d %d %u\n",e,label,fd,rc,err,i.status,i.num_fences);
    return rc==0&&i.status==expected&&i.num_fences>0?0:-1;
}
/* Fresh per-case nonce and bounded ACK over the owned guest serial console. */
static int held_ack(unsigned e,unsigned pattern,uint32_t w,uint32_t h){
    unsigned char random[16];char nonce[33],expected[33],reply[33];
    if(getrandom(random,sizeof(random),GRND_NONBLOCK)!=(ssize_t)sizeof(random))return -1;
    for(size_t i=0;i<sizeof(random);i++)snprintf(nonce+2*i,3,"%02x",(unsigned)random[i]);
    expected[0]='A';memcpy(expected+1,nonce,32);
    struct timespec begin,now;
    if(clock_gettime(CLOCK_MONOTONIC,&begin))return -1;
    printf("P2_READY %u %s %u %u %u\n",e,nonce,pattern,w,h);
    size_t off=0;
    while(off<sizeof(reply)){
        if(clock_gettime(CLOCK_MONOTONIC,&now))return -1;
        int64_t elapsed=((int64_t)now.tv_sec-begin.tv_sec)*1000+(now.tv_nsec-begin.tv_nsec)/1000000;
        if(elapsed<0)return -1;
        if(elapsed>=2000){printf("P3_REJECT %u %s TIMEOUT\n",e,nonce);return -3;}
        struct pollfd p={.fd=0,.events=POLLIN};
        int n=poll(&p,1,(int)(2000-elapsed));
        if(n==0){printf("P3_REJECT %u %s TIMEOUT\n",e,nonce);return -3;}
        if(n!=1||!(p.revents&POLLIN)||(p.revents&(POLLERR|POLLHUP|POLLNVAL)))return -1;
        ssize_t got=read(0,reply+off,sizeof(reply)-off);
        if(got<=0)return -1;
        off+=(size_t)got;
    }
    if(memcmp(expected,reply,sizeof(reply))){printf("P3_REJECT %u %s WRONG\n",e,nonce);return -2;}
    printf("P2_ACK %u %s\n",e,nonce);
    return 0;
}
static int post_ack(unsigned e,int fd,int input,int output){
    struct sync_file_info a={0},b={0};
    int ar=ioctl(input,SYNC_IOC_FILE_INFO,&a),br=ioctl(output,SYNC_IOC_FILE_INFO,&b),ne=no_event(fd);
    printf("P2_RECHECK %u %d %d %d %d %d %u %u\n",e,ar,a.status,br,b.status,ne,a.num_fences,b.num_fences);
    return ar==0&&br==0&&a.status==0&&b.status==0&&ne&&a.num_fences>0&&b.num_fences>0?0:-1;
}
static int pending_commit(int fd,int vg,unsigned e,unsigned sample,uint32_t plane,uint32_t cid,uint32_t fbprop,uint32_t inprop,uint32_t outprop,uint32_t fb,int hold,uint32_t w,uint32_t h){
    struct drm_mode_create_dumb b={.width=64,.height=64,.bpp=32};
    struct drm_prime_handle p={.flags=DRM_CLOEXEC|DRM_RDWR,.fd=-1};
    struct cre_vgem_attach a={.flags=CRE_VGEM_FENCE_WRITE};
    struct dma_buf_export_sync_file x={.flags=DMA_BUF_SYNC_READ,.fd=-1};
    uint32_t handle=0;int dmabuf=-1,input=-1,output=-1,attached=0,ret=-1;
    const char *stage="source-create";uint64_t token=(uint64_t)sample+1;
    printf("P1_BEGIN %u %u %d %u %u %u\n",e,sample,hold,plane,cid,fb);
    errno=0;int rc=ioctl(vg,DRM_IOCTL_MODE_CREATE_DUMB,&b),err=errno;
    printf("P1_CREATE %u %d %d %u %u %llu\n",e,rc,err,b.handle,b.pitch,(unsigned long long)b.size);
    if(rc||!b.handle||b.pitch<256||b.size<(uint64_t)b.pitch*64)goto done;
    handle=b.handle;p.handle=handle;stage="prime-export";
    errno=0;rc=ioctl(vg,DRM_IOCTL_PRIME_HANDLE_TO_FD,&p);err=errno;
    printf("P1_PRIME %u %d %d %d\n",e,rc,err,p.fd);
    if(rc||p.fd<0)goto done;
    dmabuf=p.fd;a.handle=handle;stage="attach";
    errno=0;rc=ioctl(vg,CRE_VGEM_FENCE_ATTACH,&a);err=errno;
    printf("P1_ATTACH %u %d %d %u\n",e,rc,err,a.out_fence);
    if(rc||!a.out_fence)goto done;
    attached=1;stage="sync-export";
    errno=0;rc=ioctl(dmabuf,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&x);err=errno;
    printf("P1_EXPORT %u %d %d %d\n",e,rc,err,x.fd);
    if(rc||x.fd<0||x.fd==dmabuf)goto done;
    input=x.fd;stage="pre-submit";
    if(p1info(e,"INPUT_INITIAL",input,0)||!no_event(fd))goto done;
    uint32_t objects[2]={plane,cid},counts[2]={2,1},props[3]={fbprop,inprop,outprop};
    uint64_t values[3]={fb,(uint64_t)(int64_t)input,(uintptr_t)&output};
    struct drm_mode_atomic atomic={.flags=DRM_MODE_ATOMIC_NONBLOCK|DRM_MODE_PAGE_FLIP_EVENT,.count_objs=2,.objs_ptr=(uintptr_t)objects,.count_props_ptr=(uintptr_t)counts,.props_ptr=(uintptr_t)props,.prop_values_ptr=(uintptr_t)values,.user_data=token};
    stage="atomic-submit";errno=0;rc=ioctl(fd,DRM_IOCTL_MODE_ATOMIC,&atomic);err=errno;
    printf("P1_ATOMIC %u %d %d %d %d %llu\n",e,rc,err,input,output,(unsigned long long)token);
    if(rc||output<0||output==input||output==dmabuf||fcntl(output,F_GETFD)<0)goto done;
    stage="held";
    struct pollfd waits[3]={{.fd=input,.events=POLLIN},{.fd=output,.events=POLLIN},{.fd=fd,.events=POLLIN}};
    errno=0;rc=poll(waits,3,hold);err=errno;
    printf("P1_HELD %u %d %d %d %d %d %d\n",e,hold,rc,err,waits[0].revents,waits[1].revents,waits[2].revents);
    if(rc||waits[0].revents||waits[1].revents||waits[2].revents||p1info(e,"INPUT_HELD",input,0)||p1info(e,"OUTPUT_HELD",output,0)||!no_event(fd))goto done;
    stage="negative-held-ack";int ack=held_ack(e,e*4+2,w,h);
    if(ack!=(e?-3:-2)||post_ack(e,fd,input,output))goto done;
    printf("P3_DENY %u %s\n",e,e?"TIMEOUT":"WRONG");
    /* A submitted atomic commit cannot be cancelled by this fixture.
     * Release the auxiliary source ONLY on the separately evidenced cleanup path.
     * It can cause the candidate scanout; this is not rollback or no-effect denial. */
    stage="denial-cleanup-signal";struct cre_vgem_signal sig={.fence=a.out_fence};
    errno=0;rc=ioctl(vg,CRE_VGEM_FENCE_SIGNAL,&sig);err=errno;
    printf("P3_CLEANUP_SIGNAL %u %d %d %u\n",e,rc,err,sig.fence);
    if(rc)goto done;
    attached=0;stage="completion";
    if(!wait_readable(input)||p1info(e,"INPUT_RELEASED",input,1)||!wait_readable(output)||p1info(e,"OUTPUT_RELEASED",output,1)||!wait_readable(fd))goto done;
    struct drm_event_vblank ev={0};ssize_t n=read(fd,&ev,sizeof(ev));
    if(n!=(ssize_t)sizeof(ev)||ev.base.type!=DRM_EVENT_FLIP_COMPLETE||ev.base.length!=sizeof(ev)||ev.user_data!=token||ev.crtc_id!=cid||ev.tv_usec>=1000000||!no_event(fd))goto done;
    printf("P1_FLIP %u %llu %u %u %u %u\n",e,(unsigned long long)ev.user_data,ev.crtc_id,ev.sequence,ev.tv_sec,ev.tv_usec);
    ret=0;stage="retired";
done:
    if(attached){struct cre_vgem_signal s={.fence=a.out_fence};int c=ioctl(vg,CRE_VGEM_FENCE_SIGNAL,&s);printf("P1_CLEANUP_SIGNAL %u %d\n",e,c);if(c)ret=-1;}
    if(output>=0){int c=close_checked(output);printf("P1_CLOSE %u OUTPUT %d %d\n",e,output,c);if(c)ret=-1;}
    if(input>=0&&input!=output){int c=close_checked(input);printf("P1_CLOSE %u INPUT %d %d\n",e,input,c);if(c)ret=-1;}
    if(dmabuf>=0&&dmabuf!=input&&dmabuf!=output){int c=close_checked(dmabuf);printf("P1_CLOSE %u DMABUF %d %d\n",e,dmabuf,c);if(c)ret=-1;}
    if(handle){struct drm_mode_destroy_dumb d={.handle=handle};errno=0;int c=ioctl(vg,DRM_IOCTL_MODE_DESTROY_DUMB,&d);printf("P1_RETIRE %u %d %d %u\n",e,c,errno,handle);if(c)ret=-1;}
    printf("P1_END %u %s %d\n",e,stage,ret);return ret;
}
static int readback(int fd,unsigned e,unsigned sample,uint32_t plane,uint32_t expected){
    uint32_t id=0;uint64_t actual=0;
    if(prop(fd,plane,"FB_ID",&id,&actual))return -1;
    printf("READBACK %u %u %u %llu %u\n",e,sample,plane,(unsigned long long)actual,expected);
    return actual==expected?0:-1;
}
static void capture(unsigned sample,unsigned pattern,uint32_t w,uint32_t h){
    printf("FRAME_READY %u %u %u %u\n",sample,pattern,w,h);sleep(7);
}
int main(void){
    setbuf(stdout,NULL);
    struct termios t;if(tcgetattr(0,&t))end("console-get",1);cfmakeraw(&t);if(tcsetattr(0,TCSANOW,&t))end("console-set",1);
    mount("devtmpfs","/dev","devtmpfs",0,NULL);
    mount("proc","/proc","proc",0,NULL);
    mount("sysfs","/sys","sysfs",0,NULL);
    char name[256];
    FILE *mods=fopen("/modules","r");
    while(mods&&fgets(name,sizeof(name),mods)){
        name[strcspn(name,"\n")]=0;
        int f=open(name,O_RDONLY);
        if(f<0||syscall(SYS_finit_module,f,"",0)<0)printf("module %s errno %d\n",name,errno);
        if(f>=0)close(f);
    }
    if(mods)fclose(mods);
    int fd=-1,vg=-1;
    for(int k=0;k<100&&fd<0;k++){fd=find_driver("virtio_gpu");if(fd<0)usleep(100000);}
    if(fd<0)end("card",1);
    vg=find_driver("vgem");if(vg<0)end("vgem-unavailable",2);
    struct drm_get_cap pc={.capability=DRM_CAP_PRIME};
    if(ioctl(vg,DRM_IOCTL_GET_CAP,&pc)||!(pc.value&DRM_PRIME_CAP_EXPORT))end("vgem-prime",2);
    printf("P1_DRIVERS virtio_gpu vgem %llu\n",(unsigned long long)pc.value);
    struct drm_set_client_cap cap={.capability=DRM_CLIENT_CAP_ATOMIC,.value=1};
    if(call(fd,DRM_IOCTL_SET_CLIENT_CAP,&cap,"atomic-cap"))end("atomic-cap",1);
    struct drm_mode_card_res r={0};
    uint32_t crtc[32],conn[32],enc[32];
    if(call(fd,DRM_IOCTL_MODE_GETRESOURCES,&r,"resources")||!r.count_crtcs||!r.count_connectors||
        r.count_crtcs>32||r.count_connectors>32||r.count_encoders>32)end("resources",1);
    r.crtc_id_ptr=(uintptr_t)crtc;r.connector_id_ptr=(uintptr_t)conn;r.encoder_id_ptr=(uintptr_t)enc;
    r.count_fbs=0;
    uint32_t nc=r.count_connectors,nt=r.count_crtcs,ne=r.count_encoders;
    if(call(fd,DRM_IOCTL_MODE_GETRESOURCES,&r,"resource-list")||r.count_connectors>nc||r.count_crtcs>nt||r.count_encoders>ne)end("resource-list",1);
    uint32_t picked=0,cid=0;
    struct drm_mode_modeinfo selected[2]={0};
    unsigned nmode=0;
    for(uint32_t i=0;i<r.count_connectors&&!picked;i++){
        struct drm_mode_get_connector co={.connector_id=conn[i]};
        struct drm_mode_modeinfo modes[128];
        uint32_t encs[32],props[128];uint64_t values[128];
        if(call(fd,DRM_IOCTL_MODE_GETCONNECTOR,&co,"connector")||co.connection!=1||
           !co.count_modes||co.count_modes>128||co.count_encoders>32||co.count_props>128)continue;
        uint32_t nm=co.count_modes,np=co.count_props,nenc=co.count_encoders;
        co.modes_ptr=(uintptr_t)modes;co.encoders_ptr=(uintptr_t)encs;
        co.props_ptr=(uintptr_t)props;co.prop_values_ptr=(uintptr_t)values;
        if(call(fd,DRM_IOCTL_MODE_GETCONNECTOR,&co,"mode-list")||co.count_modes>nm||co.count_props>np||co.count_encoders>nenc)continue;
        for(uint32_t e=0;e<co.count_encoders&&!cid;e++){
            struct drm_mode_get_encoder en={.encoder_id=encs[e]};
            if(call(fd,DRM_IOCTL_MODE_GETENCODER,&en,"encoder"))continue;
            for(uint32_t j=0;j<r.count_crtcs;j++)if(en.possible_crtcs&(1u<<j)){cid=crtc[j];break;}
        }
        if(!cid)continue;
        for(uint32_t m=0;m<co.count_modes;m++){
            if(modes[m].hdisplay>=64&&modes[m].vdisplay>=64&&modes[m].hdisplay<=1920&&modes[m].vdisplay<=1080){
                if(!nmode || (modes[m].hdisplay!=selected[0].hdisplay && modes[m].vdisplay!=selected[0].vdisplay)){
                    selected[nmode++]=modes[m];
                    if(nmode==2){picked=conn[i];break;}
                }
            }
        }
        if(!picked){cid=0;nmode=0;}
    }
    if(!picked||!cid)end("mode",1);
    for(unsigned epoch=0;epoch<2;epoch++){
        struct drm_mode_modeinfo mode=selected[epoch];uint32_t w=mode.hdisplay,h=mode.vdisplay;
        printf("MODE %u %u %u\n",epoch,w,h);
        struct canvas b[4]={0};printf("EPOCH_BEGIN %u\n",epoch);
        unsigned f=epoch*4, sample=epoch*6;
        if(canvas(fd,&b[0],w,h,f))end("old-canvas",1);
        struct drm_mode_crtc set={.set_connectors_ptr=(uintptr_t)&picked,.count_connectors=1,.crtc_id=cid,.fb_id=b[0].fb,.mode_valid=1,.mode=mode};
        if(call(fd,DRM_IOCTL_MODE_SETCRTC,&set,"setcrtc"))end("setcrtc",1);
        struct drm_mode_fb_dirty_cmd dirty={.fb_id=b[0].fb};
        if(call(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty,"dirty"))end("dirty",1);
        uint32_t plane=primary(fd,cid),fbprop=0,outprop=0,inprop=0;uint64_t prev=0,outval=0,inval=0;
        if(!plane||prop(fd,plane,"FB_ID",&fbprop,&prev)||prev!=b[0].fb)end("plane-properties",1);
        if(objprop(fd,cid,DRM_MODE_OBJECT_CRTC,"OUT_FENCE_PTR",&outprop,&outval))end("out-fence-unsupported",1);
        if(prop(fd,plane,"IN_FENCE_FD",&inprop,&inval))end("in-fence-unsupported",1);
        printf("FENCE_PROP %u %u %u %u %u %u %u\n",epoch,plane,cid,fbprop,inprop,outprop,b[0].fb);
        if(readback(fd,epoch,sample,plane,b[0].fb))end("initial-readback",1);
        capture(sample,f,w,h);
        int seed=-1;
        if(canvas(fd,&b[1],w,h,f+1)||b[1].fb==b[0].fb)end("seed-canvas",1);
        if(submit(fd,epoch,sample+1,plane,cid,fbprop,inprop,outprop,b[1].fb,-1,&seed))end("seed-fence",1);
        if(readback(fd,epoch,sample+1,plane,b[1].fb))end("seed-readback",1);
        dirty.fb_id=b[1].fb;if(call(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty,"dirty"))end("seed-dirty",1);
        capture(sample+1,f+1,w,h);
        if(canvas(fd,&b[2],w,h,f+2)||b[2].fb==b[0].fb||b[2].fb==b[1].fb)end("candidate-canvas",1);
        int badfd=open("/dev/null",O_RDONLY);struct sync_file_info unsuitable={0};
        if(badfd<0||badfd==seed||fcntl(badfd,F_GETFD)<0||ioctl(badfd,SYNC_IOC_FILE_INFO,&unsuitable)!=-1||errno!=ENOTTY)end("nonsync-fixture",1);
        printf("NON_SYNC_FD %u %u %d %d\n",epoch,sample+2,badfd,ENOTTY);
        if(reject(fd,epoch,sample+2,plane,cid,fbprop,inprop,outprop,b[2].fb,badfd,"NON_SYNC")||close_checked(badfd))end("nonsync-rejection",1);
        if(readback(fd,epoch,sample+2,plane,b[1].fb))end("nonsync-readback",1);
        capture(sample+2,f+1,w,h);
        badfd=dup(seed);if(badfd<0||badfd==seed||close_checked(badfd))end("closed-fixture",1);
        printf("CLOSED_SYNC_FD %u %u %d %d\n",epoch,sample+3,badfd,EBADF);
        if(reject(fd,epoch,sample+3,plane,cid,fbprop,inprop,outprop,b[2].fb,badfd,"CLOSED_SYNC"))end("closed-rejection",1);
        if(readback(fd,epoch,sample+3,plane,b[1].fb))end("closed-readback",1);
        capture(sample+3,f+1,w,h);
        if(submit(fd,epoch,sample+4,plane,cid,fbprop,inprop,outprop,b[2].fb,seed,NULL))end("valid-input-recovery",1);
        if(readback(fd,epoch,sample+4,plane,b[2].fb))end("commit-readback",1);
        dirty.fb_id=b[2].fb;if(call(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty,"dirty"))end("commit-dirty",1);
        capture(sample+4,f+2,w,h);
        if(canvas(fd,&b[3],w,h,f+3)||b[3].fb==b[0].fb||b[3].fb==b[1].fb||b[3].fb==b[2].fb)end("pending-canvas",1);
        if(pending_commit(fd,vg,epoch,sample+5,plane,cid,fbprop,inprop,outprop,b[3].fb,epoch?250:100,w,h))end("pending-commit",1);
        if(readback(fd,epoch,sample+5,plane,b[3].fb))end("pending-readback",1);
        dirty.fb_id=b[3].fb;if(call(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty,"dirty"))end("pending-dirty",1);
        capture(sample+5,f+3,w,h);
        struct drm_mode_crtc off={.crtc_id=cid};int bad=call(fd,DRM_IOCTL_MODE_SETCRTC,&off,"disable")!=0;
        for(unsigned j=0;j<4;j++)bad|=retire(fd,&b[j]);
        if(bad)end("retire",1);
        printf("EPOCH_RETIRED %u\n",epoch);
    }
    if(close_checked(vg)||close_checked(fd))end("device-close",1);
    printf("P1_DEVICE_CLOSE 0\n");
    end("retired",0);
}


