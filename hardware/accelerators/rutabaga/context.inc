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