/* Fixed ordinary Vulkan raster response-surface and stage timing. No external data. */
#define _GNU_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <sched.h>
#include <dirent.h>
#include <errno.h>
#include <time.h>
#include <inttypes.h>
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define N ((size_t)side*side*4)
#define VK_OK(call) do { VkResult result_=(call); if(result_!=VK_SUCCESS){fprintf(stderr,"%s: %d\n",#call,(int)result_);exit(1);} } while(0)
static void need(int yes,const char *why){if(!yes){fprintf(stderr,"%s\n",why);exit(1);}}
static uint32_t memtype(VkPhysicalDevice p,uint32_t bits,VkMemoryPropertyFlags flags){
    VkPhysicalDeviceMemoryProperties m; vkGetPhysicalDeviceMemoryProperties(p,&m);
    for(uint32_t i=0;i<m.memoryTypeCount;i++)if((bits&(1u<<i))&&(m.memoryTypes[i].propertyFlags&flags)==flags)return i;
    fprintf(stderr,"required memory type unavailable\n");exit(1);
}
static VkShaderModule shader(VkDevice d,const char *path){
    FILE *f=fopen(path,"rb");need(f!=NULL,"open SPIR-V");
    need(fseek(f,0,SEEK_END)==0,"seek");long len=ftell(f);
    need(len>0 && len<=1048576 && len%4==0,"SPIR-V size");
    rewind(f);uint32_t *words=malloc((size_t)len);need(words!=NULL,"shader alloc");
    need(fread(words,1,(size_t)len,f)==(size_t)len,"shader read");fclose(f);
    VkShaderModuleCreateInfo ci={.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,.codeSize=(size_t)len,.pCode=words};
    VkShaderModule s;VK_OK(vkCreateShaderModule(d,&ci,NULL,&s));free(words);return s;
}
static int64_t now_ns(void){struct timespec t;need(clock_gettime(CLOCK_MONOTONIC,&t)==0,"clock");return (int64_t)t.tv_sec*1000000000LL+t.tv_nsec;}
static cpu_set_t initial;
static void print_mask(cpu_set_t *mask) {
    int first=1;
    for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,mask)){printf("%s%d",first?"":",",i);first=0;}
    need(!first,"empty CPU mask");
}
static void affinity(const char *stage) {
    cpu_set_t mainmask,combined;CPU_ZERO(&mainmask);CPU_ZERO(&combined);
    need(sched_getaffinity(0,sizeof(mainmask),&mainmask)==0,"main affinity");
    if(!strcmp(stage,"start"))initial=mainmask;
    need(CPU_EQUAL(&mainmask,&initial),"main affinity changed");
    DIR *dir=opendir("/proc/self/task");need(dir!=NULL,"own task enumeration");
    struct dirent *entry;int threads=0,skipped=0,escaped=0;
    while((entry=readdir(dir))!=NULL) {
        char *end=NULL;long tid=strtol(entry->d_name,&end,10);
        if(tid<=0||*end)continue;
        cpu_set_t mask,extra;CPU_ZERO(&mask);CPU_ZERO(&extra);
        if(sched_getaffinity((pid_t)tid,sizeof(mask),&mask)!=0){if(errno==ESRCH){skipped++;continue;}need(0,"thread affinity");}
        threads++;
        CPU_OR(&combined,&combined,&mask);
        for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&mask)&&!CPU_ISSET(i,&initial))CPU_SET(i,&extra);
        escaped+=CPU_COUNT(&extra)>0;
    }
    closedir(dir);need(threads>0,"no thread census");
    printf("DOE_AFFINITY stage=%s main=",stage);print_mask(&mainmask);printf(" union=");print_mask(&combined);printf(" threads=%d skipped=%d escaped=%d\n",threads,skipped,escaped);
    need(!escaped,"worker mask outside requested process treatment");
}
int main(int argc,char **argv){
    need(argc==8,"output directory, vertex SPIR-V, fragment SPIR-V, side, draws, ALU rounds, copies required");
    unsigned side=(unsigned)atoi(argv[4]);int draws=atoi(argv[5]);need(side==64||side==112||side==224||side==256,"side");need(draws==1||draws==3||draws==7||draws==8,"draw count");int rounds=atoi(argv[6]),copies=atoi(argv[7]);need(rounds==0||rounds==1||rounds==32,"ALU rounds");need(copies==1||copies==8,"copies");
    affinity("start");
    uint32_t ne=0;VK_OK(vkEnumerateInstanceExtensionProperties(NULL,&ne,NULL));
    VkExtensionProperties *ie=calloc(ne?ne:1,sizeof(*ie));need(ie!=NULL,"alloc");
    VK_OK(vkEnumerateInstanceExtensionProperties(NULL,&ne,ie));
    int portability=0;for(uint32_t i=0;i<ne;i++)if(!strcmp(ie[i].extensionName,"VK_KHR_portability_enumeration"))portability=1;
    free(ie);
    const char *iname="VK_KHR_portability_enumeration";
    VkApplicationInfo ai={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.pApplicationName="ordinary-shader-raster",.apiVersion=VK_API_VERSION_1_1};
    VkInstanceCreateInfo ii={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&ai,
        .flags=portability?VK_INSTANCE_CREATE_ENUMERATE_PORTABILITY_BIT_KHR:0,
        .enabledExtensionCount=portability?1u:0u,.ppEnabledExtensionNames=portability?&iname:NULL};
    VkInstance instance;VK_OK(vkCreateInstance(&ii,NULL,&instance));
    uint32_t np=0;VK_OK(vkEnumeratePhysicalDevices(instance,&np,NULL));need(np>0,"no Vulkan physical-device object");
    VkPhysicalDevice *ps=calloc(np,sizeof(*ps));need(ps!=NULL,"alloc");VK_OK(vkEnumeratePhysicalDevices(instance,&np,ps));
    VkPhysicalDevice p=VK_NULL_HANDLE;uint32_t qf=0;
    for(uint32_t i=0;i<np && !p;i++){
        VkFormatProperties fp;vkGetPhysicalDeviceFormatProperties(ps[i],VK_FORMAT_R8G8B8A8_UNORM,&fp);
        VkFormatFeatureFlags needed=VK_FORMAT_FEATURE_TRANSFER_SRC_BIT|VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT;
        if((fp.optimalTilingFeatures&needed)!=needed)continue;
        uint32_t nq=0;vkGetPhysicalDeviceQueueFamilyProperties(ps[i],&nq,NULL);
        VkQueueFamilyProperties *qs=calloc(nq?nq:1,sizeof(*qs));need(qs!=NULL,"alloc");
        vkGetPhysicalDeviceQueueFamilyProperties(ps[i],&nq,qs);
        for(uint32_t j=0;j<nq;j++)if(qs[j].queueCount&&(qs[j].queueFlags&VK_QUEUE_GRAPHICS_BIT)){p=ps[i];qf=j;break;}
        free(qs);
    }
    free(ps);need(p!=VK_NULL_HANDLE,"no graphics queue with RGBA8 transfer");
    VkPhysicalDeviceProperties prop;vkGetPhysicalDeviceProperties(p,&prop);
    printf("VK_DEVICE name=%s type=%u api=%u.%u.%u driver=%u portability_enum=%d\n",prop.deviceName,prop.deviceType,VK_VERSION_MAJOR(prop.apiVersion),VK_VERSION_MINOR(prop.apiVersion),VK_VERSION_PATCH(prop.apiVersion),prop.driverVersion,portability);
    ne=0;VK_OK(vkEnumerateDeviceExtensionProperties(p,NULL,&ne,NULL));VkExtensionProperties *de=calloc(ne?ne:1,sizeof(*de));need(de!=NULL,"alloc");
    VK_OK(vkEnumerateDeviceExtensionProperties(p,NULL,&ne,de));int subset=0;for(uint32_t i=0;i<ne;i++)if(!strcmp(de[i].extensionName,"VK_KHR_portability_subset"))subset=1;free(de);
    const char *dname="VK_KHR_portability_subset";float priority=1.0f;
    VkDeviceQueueCreateInfo qi={.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,.queueFamilyIndex=qf,.queueCount=1,.pQueuePriorities=&priority};
    VkDeviceCreateInfo di={.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,.queueCreateInfoCount=1,.pQueueCreateInfos=&qi,
        .enabledExtensionCount=subset?1u:0u,.ppEnabledExtensionNames=subset?&dname:NULL};
    VkDevice d;VK_OK(vkCreateDevice(p,&di,NULL,&d));VkQueue q;vkGetDeviceQueue(d,qf,0,&q);
    VkImageCreateInfo im={.sType=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,.imageType=VK_IMAGE_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,
        .extent={side,side,1},.mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,.tiling=VK_IMAGE_TILING_OPTIMAL,
        .usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED};
    VkImage image;VK_OK(vkCreateImage(d,&im,NULL,&image));VkMemoryRequirements mr;vkGetImageMemoryRequirements(d,image,&mr);
    VkMemoryAllocateInfo ma={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=mr.size,.memoryTypeIndex=memtype(p,mr.memoryTypeBits,0)};
    VkDeviceMemory imem;VK_OK(vkAllocateMemory(d,&ma,NULL,&imem));VK_OK(vkBindImageMemory(d,image,imem,0));
    VkBufferCreateInfo bi={.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,.size=N,.usage=VK_BUFFER_USAGE_TRANSFER_DST_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE};
    VkBuffer buf;VK_OK(vkCreateBuffer(d,&bi,NULL,&buf));vkGetBufferMemoryRequirements(d,buf,&mr);
    ma.allocationSize=mr.size;ma.memoryTypeIndex=memtype(p,mr.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    VkDeviceMemory bmem;VK_OK(vkAllocateMemory(d,&ma,NULL,&bmem));VK_OK(vkBindBufferMemory(d,buf,bmem,0));
    VkCommandPoolCreateInfo pi={.sType=VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,.flags=VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT,.queueFamilyIndex=qf};
    VkCommandPool pool;VK_OK(vkCreateCommandPool(d,&pi,NULL,&pool));
    VkCommandBufferAllocateInfo ca={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,.commandPool=pool,.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY,.commandBufferCount=1};
    VkCommandBuffer cb;VK_OK(vkAllocateCommandBuffers(d,&ca,&cb));
    VkImageViewCreateInfo vi={.sType=VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,.image=image,.viewType=VK_IMAGE_VIEW_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,
        .subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
    VkImageView view;VK_OK(vkCreateImageView(d,&vi,NULL,&view));
    VkAttachmentDescription a={.format=VK_FORMAT_R8G8B8A8_UNORM,.samples=VK_SAMPLE_COUNT_1_BIT,.loadOp=VK_ATTACHMENT_LOAD_OP_CLEAR,.storeOp=VK_ATTACHMENT_STORE_OP_STORE,
        .stencilLoadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE,.stencilStoreOp=VK_ATTACHMENT_STORE_OP_DONT_CARE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED,.finalLayout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL};
    VkAttachmentReference ar={0,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkSubpassDescription sp={.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS,.colorAttachmentCount=1,.pColorAttachments=&ar};
    VkSubpassDependency deps[2]={
        {.srcSubpass=VK_SUBPASS_EXTERNAL,.dstSubpass=0,.srcStageMask=VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,.dstStageMask=VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,.dstAccessMask=VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT},
        {.srcSubpass=0,.dstSubpass=VK_SUBPASS_EXTERNAL,.srcStageMask=VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,.dstStageMask=VK_PIPELINE_STAGE_TRANSFER_BIT,.srcAccessMask=VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,.dstAccessMask=VK_ACCESS_TRANSFER_READ_BIT}};
    VkRenderPassCreateInfo ri={.sType=VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,.attachmentCount=1,.pAttachments=&a,.subpassCount=1,.pSubpasses=&sp,.dependencyCount=2,.pDependencies=deps};
    VkRenderPass rp;VK_OK(vkCreateRenderPass(d,&ri,NULL,&rp));
    VkFramebufferCreateInfo fi={.sType=VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,.renderPass=rp,.attachmentCount=1,.pAttachments=&view,.width=side,.height=side,.layers=1};
    VkFramebuffer fb;VK_OK(vkCreateFramebuffer(d,&fi,NULL,&fb));
    VkShaderModule vs=shader(d,argv[2]),fs=shader(d,argv[3]);
    VkPipelineShaderStageCreateInfo stages[2]={
        {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_VERTEX_BIT,.module=vs,.pName="main"},
        {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_FRAGMENT_BIT,.module=fs,.pName="main"}};
    VkPipelineVertexInputStateCreateInfo vin={.sType=VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo ia={.sType=VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,.topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkViewport vp={0,0,(float)side,(float)side,0,1};VkRect2D rect={{0,0},{side,side}};
    VkPipelineViewportStateCreateInfo vpstate={.sType=VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,.viewportCount=1,.pViewports=&vp,.scissorCount=1,.pScissors=&rect};
    VkPipelineRasterizationStateCreateInfo raster={.sType=VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,.polygonMode=VK_POLYGON_MODE_FILL,.cullMode=VK_CULL_MODE_NONE,.frontFace=VK_FRONT_FACE_COUNTER_CLOCKWISE,.lineWidth=1};
    VkPipelineMultisampleStateCreateInfo ms={.sType=VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,.rasterizationSamples=VK_SAMPLE_COUNT_1_BIT};
    VkPipelineColorBlendAttachmentState blend={.colorWriteMask=VK_COLOR_COMPONENT_R_BIT|VK_COLOR_COMPONENT_G_BIT|VK_COLOR_COMPONENT_B_BIT|VK_COLOR_COMPONENT_A_BIT};
    VkPipelineColorBlendStateCreateInfo bs={.sType=VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,.attachmentCount=1,.pAttachments=&blend};
    VkPushConstantRange pc={.stageFlags=VK_SHADER_STAGE_FRAGMENT_BIT,.offset=0,.size=3*sizeof(int32_t)};
    VkPipelineLayoutCreateInfo li={.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,.pushConstantRangeCount=1,.pPushConstantRanges=&pc};
    VkPipelineLayout layout;VK_OK(vkCreatePipelineLayout(d,&li,NULL,&layout));
    VkGraphicsPipelineCreateInfo gp={.sType=VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,.stageCount=2,.pStages=stages,.pVertexInputState=&vin,.pInputAssemblyState=&ia,
        .pViewportState=&vpstate,.pRasterizationState=&raster,.pMultisampleState=&ms,.pColorBlendState=&bs,.layout=layout,.renderPass=rp,.subpass=0};
    VkPipeline pipeline;VK_OK(vkCreateGraphicsPipelines(d,VK_NULL_HANDLE,1,&gp,NULL,&pipeline));
    affinity("ready");
    int bad=0;
    for(int k=0;k<5;k++){
        int64_t record_start=now_ns();
        if(k)VK_OK(vkResetCommandBuffer(cb,0));
        VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};VK_OK(vkBeginCommandBuffer(cb,&begin));
        VkClearValue blue={.color={.float32={0,0,1,1}}};
        VkRenderPassBeginInfo rb={.sType=VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,.renderPass=rp,.framebuffer=fb,.renderArea=rect,.clearValueCount=1,.pClearValues=&blue};
        vkCmdBeginRenderPass(cb,&rb,VK_SUBPASS_CONTENTS_INLINE);
        int32_t params[3]={0,(int32_t)side/2,rounds};
        vkCmdBindPipeline(cb,VK_PIPELINE_BIND_POINT_GRAPHICS,pipeline);
        vkCmdPushConstants(cb,layout,VK_SHADER_STAGE_FRAGMENT_BIT,0,sizeof(params),params);
        for(int j=0;j<draws;j++)vkCmdDraw(cb,3,1,0,0);
        vkCmdEndRenderPass(cb);
        VkBufferImageCopy copy={.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},.imageExtent={side,side,1}};
        for(int rep=0;rep<copies;rep++){
            if(rep){VkBufferMemoryBarrier waw={.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.buffer=buf,.offset=0,.size=N};
                vkCmdPipelineBarrier(cb,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,NULL,1,&waw,0,NULL);}
            vkCmdCopyImageToBuffer(cb,image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,buf,1,&copy);
        }
        VkBufferMemoryBarrier bb={.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.dstAccessMask=VK_ACCESS_HOST_READ_BIT,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.buffer=buf,.offset=0,.size=N};
        vkCmdPipelineBarrier(cb,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,NULL,1,&bb,0,NULL);
        VK_OK(vkEndCommandBuffer(cb));VkSubmitInfo sub={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&cb};
        int64_t record_end=now_ns(),submit_start=now_ns();
        VK_OK(vkQueueSubmit(q,1,&sub,VK_NULL_HANDLE));int64_t submit_end=now_ns();
        VK_OK(vkQueueWaitIdle(q));int64_t wait_end=now_ns();
        int64_t ns=wait_end-submit_start;need(ns>0,"timing");
        int64_t map_start=now_ns();
        void *mapping=NULL;VK_OK(vkMapMemory(d,bmem,0,N,0,&mapping));
        unsigned char *b=mapping;size_t mismatch=0;
        for(size_t i=0;i<N;i++){
            size_t pix=i/4,x=pix%side,y=pix/side,channel=i%4;
            int red=((x/(side/2)+y/(side/2))%2)==0;
            if(rounds){uint32_t v=(uint32_t)(x+y*side);for(int t=0;t<rounds;t++){v=v*1664525u+1013904223u;v^=v>>13;}red=(v&1u)==0;}
            unsigned char expected=(channel==3 || (red && channel==0)||(!red && channel==1))?255:0;
            if(!draws)expected=(channel>=2)?255:0;
            if(b[i]!=expected)mismatch++;
        }
        int64_t check_end=now_ns();
        if(k==4){
            char path[2048];int len=snprintf(path,sizeof(path),"%s/output.rgba",argv[1]);need(len>0 && (size_t)len<sizeof(path),"path length");
            FILE *f=fopen(path,"wb");need(f!=NULL,"open output");need(fwrite(b,1,N,f)==N,"write output");need(fclose(f)==0,"close output");
        }
        printf("DOE_PHASE iteration=%d phase=%s ns=%" PRId64 " record=%" PRId64 " submit=%" PRId64 " wait=%" PRId64 " mapcheck=%" PRId64 " mismatches=%zu bytes=%zu\n",k,k<2?"warmup":"measured",ns,record_end-record_start,submit_end-submit_start,wait_end-submit_end,check_end-map_start,mismatch,N);
        bad|=mismatch!=0;vkUnmapMemory(d,bmem);
    }
    affinity("end");
    vkDestroyPipeline(d,pipeline,NULL);vkDestroyPipelineLayout(d,layout,NULL);vkDestroyShaderModule(d,vs,NULL);vkDestroyShaderModule(d,fs,NULL);
    vkDestroyFramebuffer(d,fb,NULL);vkDestroyRenderPass(d,rp,NULL);vkDestroyImageView(d,view,NULL);
    vkDestroyCommandPool(d,pool,NULL);vkDestroyBuffer(d,buf,NULL);vkFreeMemory(d,bmem,NULL);vkDestroyImage(d,image,NULL);vkFreeMemory(d,imem,NULL);vkDestroyDevice(d,NULL);vkDestroyInstance(instance,NULL);
    return bad;
}
