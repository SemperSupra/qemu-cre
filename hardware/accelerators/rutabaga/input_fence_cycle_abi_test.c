/*
 * Native mocked ioctl boundary test of the actual generic guest C fixture.
 * Does not open DRM, submit an actual commit or claim runtime qualification.
 */
#include <sys/ioctl.h>
#include <poll.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
static int mock_ioctl(int fd,unsigned long op,...);
static int mock_poll(struct pollfd *p,nfds_t n,int time);
#define ioctl mock_ioctl
#define poll mock_poll
#define main fixture_main
#include "input_fence_cycle.c"
#undef main
#undef poll
#undef ioctl
static int expected_input,atomic_count,info_count,bad;
static int mock_poll(struct pollfd *p,nfds_t n,int time){
    if(n!=1||time!=0||p[0].fd!=17||p[0].events!=POLLIN)bad=1;
    return 0;
}
static int mock_ioctl(int fd,unsigned long op,...){
    va_list ap;va_start(ap,op);void *arg=va_arg(ap,void*);va_end(ap);
    if(op==SYNC_IOC_FILE_INFO){
        struct sync_file_info *s=arg;info_count++;
        if(fd!=expected_input||!s)bad=1;
        if(!s){errno=EINVAL;return -1;}
        s->status=1;s->num_fences=1;return 0;
    }
    atomic_count++;
    if(fd!=17||op!=DRM_IOCTL_MODE_ATOMIC||!arg){bad=1;errno=EINVAL;return -1;}
    struct drm_mode_atomic *a=arg;
    if(a->flags!=(DRM_MODE_ATOMIC_NONBLOCK|DRM_MODE_PAGE_FLIP_EVENT)||a->count_objs!=2||a->user_data!=2||a->reserved||
       !a->objs_ptr||!a->count_props_ptr||!a->props_ptr||!a->prop_values_ptr||a->props_ptr==a->prop_values_ptr){
        bad=1;errno=EINVAL;return -1;
    }
    const uint32_t *objects=(const uint32_t *)(uintptr_t)a->objs_ptr;
    const uint32_t *counts=(const uint32_t *)(uintptr_t)a->count_props_ptr;
    const uint32_t *props=(const uint32_t *)(uintptr_t)a->props_ptr;
    const uint64_t *values=(const uint64_t *)(uintptr_t)a->prop_values_ptr;
    if(objects[0]!=31||objects[1]!=33||counts[0]!=2||counts[1]!=1||
       props[0]!=17||props[1]!=18||props[2]!=19||
       values[0]!=38||values[1]!=(uint64_t)(int64_t)expected_input||
       values[2]<4096||values[2]%_Alignof(int)||
       *(int *)(uintptr_t)values[2]!=-1)bad=1;
    errno=EINVAL;return -1; /* terminal mock error, no kernel access */
}
int main(void){
    int keep=-1;
    expected_input=-1;
    if(submit(17,0,1,31,33,17,18,19,38,-1,&keep)!=-1||keep!=-1)bad=1;
    expected_input=4;
    if(submit(17,0,1,31,33,17,18,19,38,4,0)!=-1)bad=1;
    expected_input=5;
    if(reject(17,0,1,31,33,17,18,19,38,5,"NON_SYNC"))bad=1;
    expected_input=6;
    if(reject(17,0,1,31,33,17,18,19,38,6,"CLOSED_SYNC"))bad=1;
    if(bad||atomic_count!=4||info_count!=1){fprintf(stderr,"ABI FAIL atomic=%d info=%d bad=%d\n",atomic_count,info_count,bad);return 1;}
    printf("ABI PASS MOCK_ONLY 4 atomic requests and 1 input sync info\n");return 0;
}
