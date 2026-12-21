/* SPDX-License-Identifier: MIT
 * Original generic Vulkan transfer-clear fixture, adapted for ordinary Venus driver verification.
 * No protected data, hardware allocation, shader or target inputs.
 */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define VK(call) do { VkResult r=(call); if(r!=VK_SUCCESS){fprintf(stderr,"%s: %d\n",#call,r);return 2;} }while(0)
#define CHECK(test,msg) do {if(!(test)){fprintf(stderr,"%s\n",msg);return 2;}}while(0)
static uint32_t memtype(VkPhysicalDevice p,uint32_t mask,VkMemoryPropertyFlags flags){
 VkPhysicalDeviceMemoryProperties m; vkGetPhysicalDeviceMemoryProperties(p,&m);
 for(uint32_t i=0;i<m.memoryTypeCount;i++)if((mask&(1u<<i)) && (m.memoryTypes[i].propertyFlags&flags)==flags)return i;
 return UINT32_MAX;
}
int main(int argc,char **argv){
 CHECK(argc==3,"usage: clear A|B output.rgba");
 int a=strcmp(argv[1],"A")==0;
 CHECK(a || strcmp(argv[1],"B")==0,"unknown cell");
 uint32_t w=a?17:31,h=a?11:13;
 VkDeviceSize n=(VkDeviceSize)w*h*4;
 VkApplicationInfo ai={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.pApplicationName="exact-clear",.apiVersion=VK_API_VERSION_1_2};
 VkInstanceCreateInfo ii={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&ai};
 VkInstance instance; VK(vkCreateInstance(&ii,NULL,&instance));
 uint32_t cnt=0; VK(vkEnumeratePhysicalDevices(instance,&cnt,NULL)); CHECK(cnt==1,"require exactly one explicit device");
 VkPhysicalDevice p; VK(vkEnumeratePhysicalDevices(instance,&cnt,&p));
 VkPhysicalDeviceProperties pp;vkGetPhysicalDeviceProperties(p,&pp);
 fprintf(stderr,"device=%s type=%u api=%u driver=%u\n",pp.deviceName,(unsigned)pp.deviceType,pp.apiVersion,pp.driverVersion);
 VkPhysicalDeviceDriverProperties driver={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
 VkPhysicalDeviceProperties2 props={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,.pNext=&driver};vkGetPhysicalDeviceProperties2(p,&props);
 printf("VK_DRIVER_ID=%u VK_DRIVER_NAME=%s\\n",(unsigned)driver.driverID,driver.driverName);fflush(stdout);
 CHECK(driver.driverID==VK_DRIVER_ID_MESA_VENUS,"not Venus driver");
 VkFormatProperties fp;vkGetPhysicalDeviceFormatProperties(p,VK_FORMAT_R8G8B8A8_UNORM,&fp);
 CHECK((fp.optimalTilingFeatures&VK_FORMAT_FEATURE_TRANSFER_SRC_BIT) && (fp.optimalTilingFeatures&VK_FORMAT_FEATURE_TRANSFER_DST_BIT),"format transfer features unavailable");
 uint32_t qc=0;vkGetPhysicalDeviceQueueFamilyProperties(p,&qc,NULL);CHECK(qc>0 && qc<128,"queue count");
 VkQueueFamilyProperties qs[128];vkGetPhysicalDeviceQueueFamilyProperties(p,&qc,qs);
 uint32_t qi=UINT32_MAX;for(uint32_t i=0;i<qc;i++)if(qs[i].queueCount && (qs[i].queueFlags&VK_QUEUE_GRAPHICS_BIT)){qi=i;break;}
 CHECK(qi!=UINT32_MAX,"graphics queue unavailable");float priority=1.0f;
 VkDeviceQueueCreateInfo qci={.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,.queueFamilyIndex=qi,.queueCount=1,.pQueuePriorities=&priority};
 VkDeviceCreateInfo di={.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,.queueCreateInfoCount=1,.pQueueCreateInfos=&qci};
 VkDevice d;VK(vkCreateDevice(p,&di,NULL,&d));VkQueue q;vkGetDeviceQueue(d,qi,0,&q);
 VkImageCreateInfo ici={.sType=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,.imageType=VK_IMAGE_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,.extent={w,h,1},.mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,.tiling=VK_IMAGE_TILING_OPTIMAL,.usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED};
 VkImage im;VK(vkCreateImage(d,&ici,NULL,&im));
 VkMemoryRequirements req;vkGetImageMemoryRequirements(d,im,&req);
 uint32_t mt=memtype(p,req.memoryTypeBits,0);CHECK(mt!=UINT32_MAX,"image memory type missing");
 VkMemoryAllocateInfo mai={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=req.size,.memoryTypeIndex=mt};
 VkDeviceMemory imem;VK(vkAllocateMemory(d,&mai,NULL,&imem));VK(vkBindImageMemory(d,im,imem,0));
 VkBufferCreateInfo bci={.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,.size=n,.usage=VK_BUFFER_USAGE_TRANSFER_DST_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE};
 VkBuffer buf;VK(vkCreateBuffer(d,&bci,NULL,&buf));vkGetBufferMemoryRequirements(d,buf,&req);
 mt=memtype(p,req.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);CHECK(mt!=UINT32_MAX,"coherent readback memory missing");
 mai.allocationSize=req.size;mai.memoryTypeIndex=mt;VkDeviceMemory bmem;VK(vkAllocateMemory(d,&mai,NULL,&bmem));VK(vkBindBufferMemory(d,buf,bmem,0));
 VkCommandPoolCreateInfo pci={.sType=VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,.queueFamilyIndex=qi};VkCommandPool pool;VK(vkCreateCommandPool(d,&pci,NULL,&pool));
 VkCommandBufferAllocateInfo cai={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,.commandPool=pool,.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY,.commandBufferCount=1};VkCommandBuffer cmd;VK(vkAllocateCommandBuffers(d,&cai,&cmd));
 VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};VK(vkBeginCommandBuffer(cmd,&begin));
 VkImageSubresourceRange range={.aspectMask=VK_IMAGE_ASPECT_COLOR_BIT,.levelCount=1,.layerCount=1};
 VkImageMemoryBarrier ib={.sType=VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.oldLayout=VK_IMAGE_LAYOUT_UNDEFINED,.newLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.image=im,.subresourceRange=range};
 vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,NULL,0,NULL,1,&ib);
 VkClearColorValue color={.float32={a?1.0f:0.0f,a?0.0f:1.0f,a?0.0f:1.0f,1.0f}};
 vkCmdClearColorImage(cmd,im,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,&color,1,&range);
 ib.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;ib.dstAccessMask=VK_ACCESS_TRANSFER_READ_BIT;ib.oldLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;ib.newLayout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
 vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,NULL,0,NULL,1,&ib);
 VkBufferImageCopy copy={.imageSubresource={.aspectMask=VK_IMAGE_ASPECT_COLOR_BIT,.layerCount=1},.imageExtent={w,h,1}};
 vkCmdCopyImageToBuffer(cmd,im,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,buf,1,&copy);
 VkBufferMemoryBarrier bb={.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.dstAccessMask=VK_ACCESS_HOST_READ_BIT,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.buffer=buf,.size=n};
 vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,NULL,1,&bb,0,NULL);
 VK(vkEndCommandBuffer(cmd));VkSubmitInfo si={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&cmd};VK(vkQueueSubmit(q,1,&si,VK_NULL_HANDLE));VK(vkQueueWaitIdle(q));
 void *mapped=NULL;VK(vkMapMemory(d,bmem,0,n,0,&mapped));
 FILE *f=fopen(argv[2],"wb");CHECK(f,"open output failed");
 size_t written=fwrite(mapped,1,(size_t)n,f);int rc=fclose(f);CHECK(written==(size_t)n && rc==0,"write output failed");
 vkUnmapMemory(d,bmem);vkDestroyCommandPool(d,pool,NULL);vkDestroyBuffer(d,buf,NULL);vkFreeMemory(d,bmem,NULL);vkDestroyImage(d,im,NULL);vkFreeMemory(d,imem,NULL);vkDestroyDevice(d,NULL);vkDestroyInstance(instance,NULL);
 printf("cell=%s width=%u height=%u bytes=%llu cleanup=complete\n",argv[1],w,h,(unsigned long long)n);
 return 0;
}
