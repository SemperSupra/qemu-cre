#define main probe
#include "pixels.c"
#undef main
#include <jni.h>
#include <android/native_window_jni.h>
#include <android/log.h>
static int draw(ANativeWindow *w,int green){
 EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
 CHECK(eglInitialize(d,NULL,NULL));
 EGLint a[]={EGL_SURFACE_TYPE,EGL_WINDOW_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
 EGLConfig cfg; EGLint n,fmt;
 CHECK(eglChooseConfig(d,a,&cfg,1,&n)&&n);
 CHECK(eglGetConfigAttrib(d,cfg,EGL_NATIVE_VISUAL_ID,&fmt));
 CHECK(!ANativeWindow_setBuffersGeometry(w,0,0,fmt));
 EGLint v[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};
 EGLContext c=eglCreateContext(d,cfg,EGL_NO_CONTEXT,v);CHECK(c);
 EGLSurface s=eglCreateWindowSurface(d,cfg,w,NULL);CHECK(s);
 CHECK(eglMakeCurrent(d,s,s,c));
 glClearColor(!green,green,0,1);glClear(GL_COLOR_BUFFER_BIT);
 CHECK(glGetError()==GL_NO_ERROR && eglSwapBuffers(d,s));
 __android_log_print(ANDROID_LOG_INFO,"CRE_PIXEL","SWAP %d %s",green,glGetString(GL_RENDERER));
 CHECK(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT));
 CHECK(eglDestroySurface(d,s));CHECK(eglDestroyContext(d,c));CHECK(eglTerminate(d));return 0;
}
JNIEXPORT void JNICALL Java_org_cre_probe_Main_render(JNIEnv *env,jobject o,jobject surface,jint green){
 ANativeWindow *w=ANativeWindow_fromSurface(env,surface);
 if(!w)return;
 int p=probe(),r=draw(w,green);
#ifdef __aarch64__
 const char *abi="arm64";
#else
 const char *abi="x86_64";
#endif
 __android_log_print(ANDROID_LOG_INFO,"CRE_PIXEL","RESULT %s %d %d %d",abi,green,p,r);
 ANativeWindow_release(w);
}