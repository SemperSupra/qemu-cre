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
 }
 close(d);
}