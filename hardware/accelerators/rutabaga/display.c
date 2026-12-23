/* Generic ARM64 Linux display lifecycle / buffer exchange fixture. */
#define _GNU_SOURCE
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/reboot.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>
#include <drm.h>
#include <drm_mode.h>

static void end(const char *stage,int rc){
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
    if(frame>=4)return -1;
    for(uint32_t y=0;y<h;y++){
        uint32_t *p=(uint32_t*)((char*)b->mem+(size_t)y*b->pitch);
        for(uint32_t x=0;x<w;x++)p[x]=colors[frame][(y>=h/2?2:0)+(x>=w/2?1:0)];
    }
    return 0;
}
static int attach(int fd,struct canvas *b,uint32_t w,uint32_t h){
    struct drm_mode_fb_cmd f={.width=w,.height=h,.pitch=b->pitch,.bpp=32,.depth=24,.handle=b->handle};
    if(call(fd,DRM_IOCTL_MODE_ADDFB,&f,"addfb"))return -1;
    b->fb=f.fb_id;
    return b->fb?0:-1;
}
#ifdef CRE_EXCHANGE
/* Send only an ordinary, newly allocated synthetic buffer. The receiving
 * socket holds the reference while the producer exits. */
static int produce(int peer,uint32_t w,uint32_t h,unsigned frame){
    int fd=open("/dev/dri/card0",O_RDWR|O_CLOEXEC);
    if(fd<0)return 1;
    struct canvas b={0};
    if(paint(fd,&b,w,h,frame))return 2;
    struct drm_prime_handle p={.handle=b.handle,.flags=DRM_CLOEXEC|DRM_RDWR};
    if(call(fd,DRM_IOCTL_PRIME_HANDLE_TO_FD,&p,"export"))return 3;
    uint32_t pitch=b.pitch;
    struct iovec iov={.iov_base=&pitch,.iov_len=sizeof(pitch)};
    union {struct cmsghdr align;char buf[CMSG_SPACE(sizeof(int))];} c={0};
    struct msghdr msg={.msg_iov=&iov,.msg_iovlen=1,.msg_control=c.buf,.msg_controllen=sizeof(c.buf)};
    struct cmsghdr *cm=CMSG_FIRSTHDR(&msg);
    cm->cmsg_level=SOL_SOCKET;cm->cmsg_type=SCM_RIGHTS;cm->cmsg_len=CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(cm),&p.fd,sizeof(int));
    if(sendmsg(peer,&msg,0)!=(ssize_t)sizeof(pitch))return 4;
    struct drm_mode_destroy_dumb d={.handle=b.handle};
    int bad=munmap(b.mem,b.size)!=0;
    bad|=call(fd,DRM_IOCTL_MODE_DESTROY_DUMB,&d,"producer-destroy")!=0;
    bad|=close(p.fd)!=0;bad|=close(fd)!=0;
    printf("PRODUCER_RELEASE %u %d\n",frame,bad);
    return bad?5:0;
}
static int exchange(int fd,struct canvas *b,uint32_t w,uint32_t h,unsigned frame){
    int sock[2];
    if(socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0,sock))return -1;
    pid_t pid=fork();
    if(pid<0){close(sock[0]);close(sock[1]);return -1;}
    if(pid==0){
        close(sock[0]);close(fd);
        int rc=produce(sock[1],w,h,frame);
        close(sock[1]);_exit(rc);
    }
    close(sock[1]);
    int status=0;
    if(waitpid(pid,&status,0)!=pid||!WIFEXITED(status)||WEXITSTATUS(status)!=0){
        printf("PRODUCER_EXIT_FAILURE %u %d\n",frame,status);close(sock[0]);return -1;
    }
    printf("PRODUCER_EXIT %u %d 0\n",frame,pid);
    uint32_t pitch=0;
    struct iovec iov={.iov_base=&pitch,.iov_len=sizeof(pitch)};
    union {struct cmsghdr align;char buf[CMSG_SPACE(sizeof(int))];} c={0};
    struct msghdr msg={.msg_iov=&iov,.msg_iovlen=1,.msg_control=c.buf,.msg_controllen=sizeof(c.buf)};
    ssize_t n=recvmsg(sock[0],&msg,MSG_CMSG_CLOEXEC);close(sock[0]);
    struct cmsghdr *cm=CMSG_FIRSTHDR(&msg);
    if(n!=(ssize_t)sizeof(pitch)||(msg.msg_flags&(MSG_TRUNC|MSG_CTRUNC))||!cm||
        cm->cmsg_level!=SOL_SOCKET||cm->cmsg_type!=SCM_RIGHTS||cm->cmsg_len!=CMSG_LEN(sizeof(int))||
        pitch<w*4||pitch>16384)return -1;
    int shared=-1;memcpy(&shared,CMSG_DATA(cm),sizeof(shared));
    if(shared<0)return -1;
    struct drm_prime_handle p={.fd=shared};
    int rc=call(fd,DRM_IOCTL_PRIME_FD_TO_HANDLE,&p,"import");
    int closed=close(shared);
    if(rc||closed||!p.handle)return -1;
    printf("CONSUMER_IMPORT %u %u\n",frame,p.handle);
    b->handle=p.handle;b->pitch=pitch;b->imported=1;
    return attach(fd,b,w,h);
}
#endif
static int canvas(int fd,struct canvas *b,uint32_t w,uint32_t h,unsigned frame){
#ifdef CRE_EXCHANGE
    return exchange(fd,b,w,h,frame);
#else
    if(paint(fd,b,w,h,frame))return -1;
    return attach(fd,b,w,h);
#endif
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
int main(void){
    setbuf(stdout,NULL);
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
    int fd=-1;
    for(int k=0;k<100&&fd<0;k++){
        fd=open("/dev/dri/card0",O_RDWR);
        if(fd<0)usleep(100000);
    }
    if(fd<0)end("card",1);
    struct drm_mode_card_res r={0};
    uint32_t crtc[32],conn[32],enc[32];
    if(call(fd,DRM_IOCTL_MODE_GETRESOURCES,&r,"resources")||!r.count_crtcs||!r.count_connectors||
        r.count_crtcs>32||r.count_connectors>32||r.count_encoders>32)end("resources",1);
    r.crtc_id_ptr=(uintptr_t)crtc;r.connector_id_ptr=(uintptr_t)conn;r.encoder_id_ptr=(uintptr_t)enc;
    r.count_fbs=0;
    uint32_t nc=r.count_connectors,nt=r.count_crtcs,ne=r.count_encoders;
    if(call(fd,DRM_IOCTL_MODE_GETRESOURCES,&r,"resource-list")||r.count_connectors>nc||r.count_crtcs>nt||r.count_encoders>ne)end("resource-list",1);
    uint32_t picked=0,cid=0;
    struct drm_mode_modeinfo mode={0};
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
                mode=modes[m];picked=conn[i];break;
            }
        }
        if(!picked)cid=0;
    }
    if(!picked||!cid)end("mode",1);
    printf("MODE %u %u\n",mode.hdisplay,mode.vdisplay);
#ifdef CRE_EXCHANGE
    const unsigned epochs=1;
#else
    const unsigned epochs=2;
#endif
    for(unsigned epoch=0;epoch<epochs;epoch++){
        struct canvas b[2]={0};
        printf("EPOCH_BEGIN %u\n",epoch);
        for(unsigned j=0;j<2;j++){
            unsigned frame=epoch*2+j;
            if(canvas(fd,&b[j],mode.hdisplay,mode.vdisplay,frame))end("canvas",1);
            struct drm_mode_crtc set={.set_connectors_ptr=(uintptr_t)&picked,.count_connectors=1,.crtc_id=cid,.fb_id=b[j].fb,.mode_valid=1,.mode=mode};
            if(call(fd,DRM_IOCTL_MODE_SETCRTC,&set,"setcrtc"))end("setcrtc",1);
            struct drm_mode_fb_dirty_cmd dirty={.fb_id=b[j].fb};
            if(call(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty,"dirty"))end("dirty",1);
            printf("FRAME_READY %u %u %u\n",frame,mode.hdisplay,mode.vdisplay);
            sleep(15);
        }
        struct drm_mode_crtc off={.crtc_id=cid};
        int bad=call(fd,DRM_IOCTL_MODE_SETCRTC,&off,"disable")!=0;
        bad|=retire(fd,&b[0]);bad|=retire(fd,&b[1]);
        if(bad)end("retire",1);
        printf("EPOCH_RETIRED %u\n",epoch);
    }
    close(fd);
    end("retired",0);
}
