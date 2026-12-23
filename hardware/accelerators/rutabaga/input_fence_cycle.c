/* Generic Linux DRM explicit input/output fence rejection and recovery. */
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
#include <poll.h>
#include <linux/sync_file.h>
#include <string.h>
#include <drm.h>
#include <drm_mode.h>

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
        struct canvas b[3]={0};printf("EPOCH_BEGIN %u\n",epoch);
        unsigned f=epoch*4, sample=epoch*5;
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
        struct drm_mode_crtc off={.crtc_id=cid};int bad=call(fd,DRM_IOCTL_MODE_SETCRTC,&off,"disable")!=0;
        for(unsigned j=0;j<3;j++)bad|=retire(fd,&b[j]);
        if(bad)end("retire",1);
        printf("EPOCH_RETIRED %u\n",epoch);
    }
    close(fd);
    end("retired",0);
}

