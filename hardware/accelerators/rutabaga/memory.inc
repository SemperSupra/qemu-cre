#include <sys/mman.h>
static volatile uint32_t *map_bo(int fd,uint32_t h){
 struct drm_virtgpu_map m={.handle=h};
 if(ioctl(fd,DRM_IOCTL_VIRTGPU_MAP,&m)){printf("MAP_ERR %d\n",errno);return MAP_FAILED;}
 return mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,fd,m.offset);
}
#ifndef DRM_IOCTL_VIRTGPU_CONTEXT_INIT
/* Linux virtgpu UAPI for libdrm distributions predating context init. */
#define VIRTGPU_CONTEXT_PARAM_CAPSET_ID 1
struct drm_virtgpu_context_set_param { uint64_t param, value; };
struct drm_virtgpu_context_init { uint32_t num_params, pad; uint64_t ctx_set_params; };
#define DRM_IOCTL_VIRTGPU_CONTEXT_INIT DRM_IOWR(DRM_COMMAND_BASE + 0x0b, struct drm_virtgpu_context_init)
#endif
_Static_assert(sizeof(struct drm_virtgpu_context_init)==16,"context ABI");
_Static_assert(sizeof(struct drm_virtgpu_context_set_param)==16,"param ABI");
/* CRE-07 guest v1. One independent render node open per requested capset. */
static void context_probe(unsigned id){
 int d=open("/dev/dri/renderD128",O_RDWR);
 if(d<0){printf("NO_RENDER_NODE %d\n",errno);return;}
 struct drm_virtgpu_context_set_param param={.param=VIRTGPU_CONTEXT_PARAM_CAPSET_ID,.value=id};
 struct drm_virtgpu_context_init init={.num_params=1,.ctx_set_params=(uintptr_t)&param};
 errno=0;
 int rc=ioctl(d,DRM_IOCTL_VIRTGPU_CONTEXT_INIT,&init);
 printf("CTX %u rc %d errno %d\n",id,rc,errno);
 if(rc==0){
   struct drm_virtgpu_resource_create r={.target=2,.format=1,.bind=2,.width=32,.height=32,.depth=1,.array_size=1,.size=4096,.stride=128};
   errno=0;
   rc=ioctl(d,DRM_IOCTL_VIRTGPU_RESOURCE_CREATE,&r);
   printf("BUFFER %u rc %d errno %d bo %u resource %u\n",id,rc,errno,r.bo_handle,r.res_handle);
   if(!rc){
    int other=open("/dev/dri/renderD128",O_RDWR);
    struct drm_prime_handle p={.handle=r.bo_handle,.flags=DRM_CLOEXEC|DRM_RDWR};
    struct drm_gem_close a={.handle=r.bo_handle};
    int rc1=ioctl(d,DRM_IOCTL_PRIME_HANDLE_TO_FD,&p);
    printf("EXPORT %u %d %d other %d\n",id,rc1,rc1?errno:0,other);
    if(other>=0 && !rc1){
      int shared=p.fd;p.handle=0;
      int rc2=ioctl(other,DRM_IOCTL_PRIME_FD_TO_HANDLE,&p);
      printf("IMPORT %u %d %d handle %u\n",id,rc2,rc2?errno:0,p.handle);
      if(!rc2 && p.handle){
        struct drm_gem_close b={.handle=p.handle};
        volatile uint32_t *src=map_bo(d,r.bo_handle);
        volatile uint32_t *dst=map_bo(other,p.handle);
        if(src==MAP_FAILED||dst==MAP_FAILED){printf("MMAP_ERR %d\n",errno);return;}
        for(unsigned j=0;j<1024;j++)src[j]=(0x32000000u|id<<16|j);
        if(munmap((void*)src,4096)||ioctl(d,DRM_IOCTL_GEM_CLOSE,&a))return;
        close(shared);shared=-1;
        for(unsigned j=0;j<1024;j++)if(dst[j]!=(0x32000000u|id<<16|j))return;
        printf("RETAIN %u 4096 OK\n",id);
        if(!munmap((void*)dst,4096) && !ioctl(other,DRM_IOCTL_GEM_CLOSE,&b)){
          errno=0;
          int rc3=ioctl(other,DRM_IOCTL_GEM_CLOSE,&b),err=errno;
          printf("RECLOSE %u %d %d\n",id,rc3,err);
          if(rc3==-1 && (err==ENOENT || err==EINVAL))printf("PRIME %u OK\n",id);
        }
      }
      if(shared>=0)close(shared);
    }
    if(other>=0)close(other);
   }
 }
 close(d);
}