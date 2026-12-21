#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"failed line %d EGL %x GL %x\n",__LINE__,eglGetError(),glGetError());return 1;}}while(0)
int main(void){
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
 CHECK(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT));
 CHECK(eglDestroySurface(d,s));CHECK(eglDestroyContext(d,c));
 printf("pixels %d 256 OK\n",i);
 }
 CHECK(eglTerminate(d));return 0;
}