#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"failed line %d EGL %x GL %x\n",__LINE__,eglGetError(),glGetError());return 1;}}while(0)
#ifdef __ANDROID__
#define EGL_EGLEXT_PROTOTYPES 1
#define GL_GLEXT_PROTOTYPES 1
#include <android/hardware_buffer.h>
#include <sys/socket.h>
#include <unistd.h>
#include <EGL/eglext.h>
#include <GLES2/gl2ext.h>
#include <errno.h>
#include <fcntl.h>
#include <time.h>
static void mark(const char *phase,int rc){
 struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);
 printf("STEP %d %lld %s %d\n",getpid(),(long long)t.tv_sec*1000000000+t.tv_nsec,phase,rc);fflush(stdout);
}
static int share(EGLDisplay d){
 AHardwareBuffer_Desc desc={.width=16,.height=16,.layers=1,.format=AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
 .usage=AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN|AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT|AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE};
 AHardwareBuffer *a=NULL,*b=NULL;
 mark("allocate-enter",0);int status=AHardwareBuffer_allocate(&desc,&a);mark("allocate-return",status);CHECK(!status);
 AHardwareBuffer_describe(a,&desc);
 void *p=NULL;
 mark("lock-enter",0);CHECK(!AHardwareBuffer_lock(a,AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN,-1,NULL,&p));
 for(int y=0;y<16;y++)for(int x=0;x<16;x++)
 ((uint32_t*)p)[y*desc.stride+x]=x<8?0xff0000ff:0xff00ff00;
 CHECK(!AHardwareBuffer_unlock(a,NULL));
 int fd[2];CHECK(!socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd));
 CHECK(!AHardwareBuffer_sendHandleToUnixSocket(a,fd[0]));
 CHECK(!AHardwareBuffer_recvHandleFromUnixSocket(fd[1],&b));
 close(fd[0]);close(fd[1]);AHardwareBuffer_release(a);
 PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC get=(PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC)eglGetProcAddress("eglGetNativeClientBufferANDROID");
 PFNEGLCREATEIMAGEKHRPROC make=(PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
 PFNEGLDESTROYIMAGEKHRPROC destroy=(PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR");
 PFNGLEGLIMAGETARGETTEXTURE2DOESPROC bind=(PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
 CHECK(get&&make&&destroy&&bind);
 EGLint attr[]={EGL_IMAGE_PRESERVED_KHR,EGL_TRUE,EGL_NONE};
 mark("import-enter",0);EGLImageKHR im=make(d,EGL_NO_CONTEXT,EGL_NATIVE_BUFFER_ANDROID,get(b),attr);CHECK(im);
 GLuint t,f;glGenTextures(1,&t);glBindTexture(GL_TEXTURE_2D,t);bind(GL_TEXTURE_2D,im);
 glGenFramebuffers(1,&f);glBindFramebuffer(GL_FRAMEBUFFER,f);
 glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,t,0);
 CHECK(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
 uint32_t data[256];glReadPixels(0,0,16,16,GL_RGBA,GL_UNSIGNED_BYTE,data);CHECK(glGetError()==GL_NO_ERROR);
 for(int j=0;j<256;j++)CHECK(data[j]==(j%16<8?0xff0000ff:0xff00ff00));
 glDeleteFramebuffers(1,&f);glDeleteTextures(1,&t);CHECK(destroy(d,im));AHardwareBuffer_release(b);mark("released",0);
 puts("AHB_IMPORT_PIXELS_RELEASE_OK");return 0;
}
#endif
int main(int argc,char **argv){
 setbuf(stdout,NULL);
 const char *nodes[]={"/dev/goldfish_address_space","/dev/dri/renderD128"};
 for(int j=0;j<2;j++){int fd=open(nodes[j],O_RDWR|O_CLOEXEC);int e=errno;mark(nodes[j],fd<0?-e:0);if(fd>=0)close(fd);}
 mark("egl-enter",0);
 EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
 EGLint major,minor,n;
 CHECK(eglInitialize(d,&major,&minor));
 printf("EGL %d.%d %s\n",major,minor,eglQueryString(d,EGL_VENDOR));
 EGLint a[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
 EGLConfig cfg; CHECK(eglChooseConfig(d,a,&cfg,1,&n)&&n==1);
 EGLint p[]={EGL_WIDTH,16,EGL_HEIGHT,16,EGL_NONE},v[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};
 for(int i=0;i<2;i++){
 EGLSurface s=eglCreatePbufferSurface(d,cfg,p);CHECK(s);
 EGLContext c=eglCreateContext(d,cfg,EGL_NO_CONTEXT,v);CHECK(c);
 CHECK(eglMakeCurrent(d,s,s,c));
 printf("renderer %s\n",glGetString(GL_RENDERER));
 glClearColor(1-i,i,0,1);glClear(GL_COLOR_BUFFER_BIT);
 glEnable(GL_SCISSOR_TEST);glScissor(8,0,8,16);glClearColor(0,0,1,1);glClear(GL_COLOR_BUFFER_BIT);
 unsigned char b[16*16*4];glReadPixels(0,0,16,16,GL_RGBA,GL_UNSIGNED_BYTE,b);CHECK(glGetError()==GL_NO_ERROR);
 for(int j=0;j<256;j++)for(int k=0;k<3;k++)CHECK(b[4*j+k]==(k==(j%16<8?i:2)?255:0));

#ifdef __ANDROID__
 mark("rgb-ok",0);if(argc>1)CHECK(!share(d));
#endif
 CHECK(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT));
 CHECK(eglDestroySurface(d,s));CHECK(eglDestroyContext(d,c));
 printf("pixels %d 256 OK\n",i);
 }
 CHECK(eglTerminate(d));return 0;
}