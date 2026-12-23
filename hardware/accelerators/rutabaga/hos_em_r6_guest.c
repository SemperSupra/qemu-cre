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
#include <time.h>
#include <termios.h>
#include <drm.h>
#include <drm_mode.h>

static _Noreturn void end(const char *stage,int rc){
    printf("SCANOUT_END %s %d\n",stage,rc);
    sleep(1);
    printf("POWER_OFF_ENTER\n");
    fflush(stdout);
    errno=0;
    int reboot_rc=reboot(RB_POWER_OFF),reboot_errno=errno;
    printf("POWER_OFF_RETURN %d %d\n",reboot_rc,reboot_errno);
    fflush(stdout);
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
    struct drm_mode_modeinfo selected[2]={0};
    unsigned found=0;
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
            int slot=-1;
            if(modes[m].hdisplay==1280&&modes[m].vdisplay==800)slot=0;
            if(modes[m].hdisplay==1920&&modes[m].vdisplay==1080)slot=1;
            if(slot>=0 && !(found&(1u<<slot))){selected[slot]=modes[m];found|=1u<<slot;}
            if(found==3){picked=conn[i];break;}
        }
        if(!picked){cid=0;found=0;}
    }
    if(!picked||!cid)end("mode",1);
    FILE *cmd=fopen("/proc/cmdline","r");char cmdline[1024]={0};
    if(!cmd||!fgets(cmdline,sizeof(cmdline),cmd))end("cmdline",1);
    fclose(cmd);char *order=strstr(cmdline,"pilot_order=");
    if(!order||strlen(order)<15)end("order",1);
    order+=12;for(unsigned r0=0;r0<3;r0++)if(order[r0]!='0'&&order[r0]!='1')end("order",1);
    struct termios t;if(tcgetattr(0,&t))end("console-get",1);cfmakeraw(&t);if(tcsetattr(0,TCSANOW,&t))end("console-set",1);
    struct drm_version ver={0};char drv[64]={0};ver.name=drv;ver.name_len=sizeof(drv)-1;
    if(ioctl(fd,DRM_IOCTL_VERSION,&ver)||strcmp(drv,"virtio_gpu"))end("driver",1);
    printf("PILOT_DRIVER %s\n",drv);
    for(unsigned round=0;round<3;round++){
      for(unsigned cell=0;cell<2;cell++){
        unsigned slot=(unsigned)(order[round]-'0')^cell;
        struct drm_mode_modeinfo mode=selected[slot];struct canvas b[5]={0};
        for(unsigned j=0;j<5;j++){unsigned id=(round*2+cell)*5+j;
          if(canvas(fd,&b[j],mode.hdisplay,mode.vdisplay,id%16))end("canvas",1);
          printf("EM_CREATE %u %u %u %u %u %llu %u %u\n",round*2+cell,j,b[j].handle,b[j].fb,b[j].pitch,(unsigned long long)b[j].size,mode.hdisplay,mode.vdisplay);
        }
        for(unsigned j=0;j<5;j++){
          unsigned id=(round*2+cell)*5+j;
          struct drm_mode_crtc set={.set_connectors_ptr=(uintptr_t)&picked,.count_connectors=1,.crtc_id=cid,.fb_id=b[j].fb,.mode_valid=1,.mode=mode};
          struct drm_mode_fb_dirty_cmd dirty={.fb_id=b[j].fb};struct timespec a,btime,c;
          if(clock_gettime(CLOCK_MONOTONIC,&a))end("clock",1);
          int rc=ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&set);int err=rc?errno:0;
          if(clock_gettime(CLOCK_MONOTONIC,&btime))end("clock",1);
          int rc2=ioctl(fd,DRM_IOCTL_MODE_DIRTYFB,&dirty);int err2=rc2?errno:0;
          if(clock_gettime(CLOCK_MONOTONIC,&c))end("clock",1);
          uint64_t aa=(uint64_t)a.tv_sec*1000000000u+(uint64_t)a.tv_nsec,bb=(uint64_t)btime.tv_sec*1000000000u+(uint64_t)btime.tv_nsec,cc=(uint64_t)c.tv_sec*1000000000u+(uint64_t)c.tv_nsec;
          printf("EM_FRAME_ID %u %u %u %u\n",round*2+cell,j,b[j].handle,b[j].fb);
          printf("PILOT_FRAME %u %u %u %u %u %u %u %llu %llu %llu %d %d %d %d\n",id,round,slot,j,id%16,mode.hdisplay,mode.vdisplay,(unsigned long long)aa,(unsigned long long)bb,(unsigned long long)cc,rc,err,rc2,err2);
          if(rc||rc2||!(aa<cc)||bb<aa||cc<bb)end("measured-ioctl",1);
          char ack=0;if(read(0,&ack,1)!=1||ack!='G')end("ack",1);
        }
        struct drm_mode_crtc off={.crtc_id=cid};int bad=call(fd,DRM_IOCTL_MODE_SETCRTC,&off,"disable")!=0;
        for(unsigned j=0;j<5;j++){
          int rr=retire(fd,&b[j]);bad|=rr;
          printf("EM_RETIRE %u %u %u %u %d\n",round*2+cell,j,b[j].handle,b[j].fb,rr);
        }
        if(bad)end("retire",1);
        printf("PILOT_RETIRED %u %u\n",round,slot);
      }
    }
    close(fd);end("retired",0);
}

