/* SPDX-License-Identifier: MIT — original ordinary Linux display fixture. */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/fb.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <gbm.h>
#define C(x) do { if(!(x)){fprintf(stderr,"FAIL line=%d\n",__LINE__);return 2;} }while(0)
static int fb(void){
 int fd=open("/dev/fb0",O_RDWR);C(fd>=0);
 struct fb_fix_screeninfo f;struct fb_var_screeninfo v;
 C(ioctl(fd,FBIOGET_FSCREENINFO,&f)==0 && ioctl(fd,FBIOGET_VSCREENINFO,&v)==0);
 C(v.bits_per_pixel==32 && v.xres>=64 && v.yres>=64 && v.xres<=4096 && v.yres<=4096 && v.xoffset==0 && v.yoffset==0);
 C(v.red.length==8 && v.green.length==8 && v.blue.length==8 && v.red.offset<32 && v.green.offset<32 && v.blue.offset<32);
 C(f.line_length>=v.xres*4 && (uint64_t)f.line_length*v.yres<=f.smem_len);
 void *m=mmap(NULL,f.smem_len,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);C(m!=MAP_FAILED);
 for(unsigned y=0;y<v.yres;y++){
  uint32_t *p=(uint32_t*)((char*)m+y*f.line_length);
  for(unsigned x=0;x<v.xres;x++){
   if(y<v.yres/2) p[x]=x<v.xres/2 ? (255u<<v.red.offset) : (255u<<v.green.offset)|(255u<<v.blue.offset);
   else p[x]=x<v.xres/2 ? (255u<<v.blue.offset) : (255u<<v.red.offset)|(255u<<v.green.offset);
  }
 }
 (void)msync(m,f.smem_len,MS_SYNC);
 printf("FB_GEOMETRY=%ux%u\n",v.xres,v.yres);fflush(stdout);
 munmap(m,f.smem_len);close(fd);return 0;
}
static int gl(void){
 int fd=open("/dev/dri/renderD128",O_RDWR);C(fd>=0);
 struct gbm_device *gbm=gbm_create_device(fd);C(gbm);
 PFNEGLGETPLATFORMDISPLAYEXTPROC get=(PFNEGLGETPLATFORMDISPLAYEXTPROC)eglGetProcAddress("eglGetPlatformDisplayEXT");C(get);
 EGLDisplay d=get(EGL_PLATFORM_GBM_KHR,gbm,NULL);C(d!=EGL_NO_DISPLAY);C(eglInitialize(d,NULL,NULL));C(eglBindAPI(EGL_OPENGL_ES_API));
 EGLint attrs[]={EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,EGL_SURFACE_TYPE,EGL_WINDOW_BIT,EGL_NONE};
 EGLConfig cfg;EGLint n=0;C(eglChooseConfig(d,attrs,&cfg,1,&n)&&n>0);
 EGLint ca[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};EGLContext ctx=eglCreateContext(d,cfg,EGL_NO_CONTEXT,ca);C(ctx!=EGL_NO_CONTEXT);
 C(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,ctx));
 const char *renderer=(const char*)glGetString(GL_RENDERER);C(renderer);printf("GL_RENDERER=%s\n",renderer);fflush(stdout);
 C(strstr(renderer,"virgl")||strstr(renderer,"VirGL"));
 GLuint tex,fbo;glGenTextures(1,&tex);glBindTexture(GL_TEXTURE_2D,tex);glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,16,16,0,GL_RGBA,GL_UNSIGNED_BYTE,NULL);
 glGenFramebuffers(1,&fbo);glBindFramebuffer(GL_FRAMEBUFFER,fbo);glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex,0);
 C(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
 glViewport(0,0,16,16);glEnable(GL_SCISSOR_TEST);
 const GLfloat colors[4][4]={{1,0,0,1},{0,1,1,1},{0,0,1,1},{1,1,0,1}};
 for(int i=0;i<4;i++){glScissor((i%2)*8,(i/2)*8,8,8);glClearColor(colors[i][0],colors[i][1],colors[i][2],colors[i][3]);glClear(GL_COLOR_BUFFER_BIT);}
 glDisable(GL_SCISSOR_TEST);
 unsigned char p[16*16*4];glReadPixels(0,0,16,16,GL_RGBA,GL_UNSIGNED_BYTE,p);C(glGetError()==GL_NO_ERROR);
 printf("PIXELS=");for(size_t i=0;i<sizeof(p);i++)printf("%02x",p[i]);printf("\n");fflush(stdout);
 glDeleteFramebuffers(1,&fbo);glDeleteTextures(1,&tex);eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);eglDestroyContext(d,ctx);eglTerminate(d);gbm_device_destroy(gbm);close(fd);return 0;
}
int main(int argc,char **argv){C(argc==2);return !strcmp(argv[1],"2d")?fb():gl();}
