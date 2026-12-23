/* Ordinary fixed Vulkan offscreen color clear/readback. No external input. */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define N 1024
#define VK_OK(call) do { VkResult result_=(call); if(result_!=VK_SUCCESS){fprintf(stderr,"%s: %d\n",#call,(int)result_);exit(1);} } while(0)
static void need(int yes,const char *why){if(!yes){fprintf(stderr,"%s\n",why);exit(1);}}
static uint32_t memtype(VkPhysicalDevice p,uint32_t bits,VkMemoryPropertyFlags flags){
    VkPhysicalDeviceMemoryProperties m; vkGetPhysicalDeviceMemoryProperties(p,&m);
    for(uint32_t i=0;i<m.memoryTypeCount;i++)if((bits&(1u<<i))&&(m.memoryTypes[i].propertyFlags&flags)==flags)return i;
    fprintf(stderr,"required memory type unavailable\n");exit(1);
}
int main(int argc,char **argv){
    need(argc==2,"output directory required");
    uint32_t ne=0;VK_OK(vkEnumerateInstanceExtensionProperties(NULL,&ne,NULL));
    VkExtensionProperties *ie=calloc(ne?ne:1,sizeof(*ie));need(ie!=NULL,"alloc");
    VK_OK(vkEnumerateInstanceExtensionProperties(NULL,&ne,ie));
    int portability=0;for(uint32_t i=0;i<ne;i++)if(!strcmp(ie[i].extensionName,"VK_KHR_portability_enumeration"))portability=1;
    free(ie);
    const char *iname="VK_KHR_portability_enumeration";
    VkApplicationInfo ai={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.pApplicationName="ordinary-color-clear",.apiVersion=VK_API_VERSION_1_1};
    VkInstanceCreateInfo ii={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&ai,
        .flags=portability?VK_INSTANCE_CREATE_ENUMERATE_PORTABILITY_BIT_KHR:0,
        .enabledExtensionCount=portability?1u:0u,.ppEnabledExtensionNames=portability?&iname:NULL};
    VkInstance instance;VK_OK(vkCreateInstance(&ii,NULL,&instance));
    uint32_t np=0;VK_OK(vkEnumeratePhysicalDevices(instance,&np,NULL));need(np>0,"no Vulkan physical-device object");
    VkPhysicalDevice *ps=calloc(np,sizeof(*ps));need(ps!=NULL,"alloc");VK_OK(vkEnumeratePhysicalDevices(instance,&np,ps));
    VkPhysicalDevice p=VK_NULL_HANDLE;uint32_t qf=0;
    for(uint32_t i=0;i<np && !p;i++){
        VkFormatProperties fp;vkGetPhysicalDeviceFormatProperties(ps[i],VK_FORMAT_R8G8B8A8_UNORM,&fp);
        VkFormatFeatureFlags needed=VK_FORMAT_FEATURE_TRANSFER_SRC_BIT|VK_FORMAT_FEATURE_TRANSFER_DST_BIT;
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
        .extent={16,16,1},.mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,.tiling=VK_IMAGE_TILING_OPTIMAL,
        .usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED};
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
    int bad=0;
    for(int k=0;k<2;k++){
        if(k)VK_OK(vkResetCommandBuffer(cb,0));
        VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};VK_OK(vkBeginCommandBuffer(cb,&begin));
        VkImageSubresourceRange range={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        VkImageMemoryBarrier bar={.sType=VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,.srcAccessMask=0,.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,
           .oldLayout=VK_IMAGE_LAYOUT_UNDEFINED,.newLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.image=image,.subresourceRange=range};
        vkCmdPipelineBarrier(cb,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,NULL,0,NULL,1,&bar);
        VkClearColorValue color={.float32={k?0.0f:1.0f,k?1.0f:0.0f,0.0f,1.0f}};
        vkCmdClearColorImage(cb,image,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,&color,1,&range);
        bar.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;bar.dstAccessMask=VK_ACCESS_TRANSFER_READ_BIT;
        bar.oldLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;bar.newLayout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
        vkCmdPipelineBarrier(cb,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,NULL,0,NULL,1,&bar);
        VkBufferImageCopy copy={.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},.imageExtent={16,16,1}};
        vkCmdCopyImageToBuffer(cb,image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,buf,1,&copy);
        VkBufferMemoryBarrier bb={.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.dstAccessMask=VK_ACCESS_HOST_READ_BIT,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.buffer=buf,.offset=0,.size=N};
        vkCmdPipelineBarrier(cb,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,NULL,1,&bb,0,NULL);
        VK_OK(vkEndCommandBuffer(cb));VkSubmitInfo sub={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&cb};
        VK_OK(vkQueueSubmit(q,1,&sub,VK_NULL_HANDLE));VK_OK(vkQueueWaitIdle(q));
        void *mapping=NULL;VK_OK(vkMapMemory(d,bmem,0,N,0,&mapping));
        const unsigned char expected[4]={(unsigned char)(k?0:255),(unsigned char)(k?255:0),0,255};
        unsigned char *b=mapping;unsigned mismatch=0;for(unsigned i=0;i<N;i++)if(b[i]!=expected[i%4])mismatch++;
        char path[2048];int len=snprintf(path,sizeof(path),"%s/vk_%s.rgba",argv[1],k?"green":"red");need(len>0 && (size_t)len<sizeof(path),"path length");
        FILE *f=fopen(path,"wb");need(f!=NULL,"open output");need(fwrite(b,1,N,f)==N,"write output");need(fclose(f)==0,"close output");
        printf("VK_CLEAR %s channels=%d mismatches=%u status=%s\n",k?"green":"red",N,mismatch,mismatch?"FAIL":"PASS");bad|=mismatch!=0;vkUnmapMemory(d,bmem);
    }
    vkDestroyCommandPool(d,pool,NULL);vkDestroyBuffer(d,buf,NULL);vkFreeMemory(d,bmem,NULL);vkDestroyImage(d,image,NULL);vkFreeMemory(d,imem,NULL);vkDestroyDevice(d,NULL);vkDestroyInstance(instance,NULL);
    return bad;
}
