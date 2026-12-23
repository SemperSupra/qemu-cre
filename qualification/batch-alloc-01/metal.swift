import Foundation
import Metal

func must<T>(_ value: T?, _ msg: String) throws -> T {
    guard let value else { throw NSError(domain: msg, code: 1) }
    return value
}
func run() throws {
    guard CommandLine.arguments.count == 2 else { throw NSError(domain:"output directory argument",code:4) }
    let output = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
    let device = try must(MTLCreateSystemDefaultDevice(), "No Metal device")
    print("METAL_DEVICE \(device.name) unifiedMemory=\(device.hasUnifiedMemory)")
    print("METAL_FAMILY apple5=\(device.supportsFamily(.apple5)) apple7=\(device.supportsFamily(.apple7)) metal3=\(device.supportsFamily(.metal3))")
    if #available(macOS 26.0, *) { print("METAL_FAMILY metal4=\(device.supportsFamily(.metal4))") }
    let queue = try must(device.makeCommandQueue(), "queue")
    let shader = """
    #include <metal_stdlib>
    using namespace metal;
    vertex float4 vs_main(uint i [[vertex_id]]) {
        const float2 p[3] = {float2(-1,-1), float2(3,-1), float2(-1,3)};
        return float4(p[i],0,1);
    }
    fragment float4 fs_red() {return float4(1,0,0,1);}
    fragment float4 fs_green() {return float4(0,1,0,1);}
    """
    let library = try device.makeLibrary(source: shader, options: nil)
    let w=16, h=16, row=256
    for (fn, expected) in [("fs_red", [UInt8(255),0,0,255]), ("fs_green", [UInt8(0),255,0,255])] {
        let pd = MTLRenderPipelineDescriptor()
        pd.vertexFunction = library.makeFunction(name: "vs_main")
        pd.fragmentFunction = library.makeFunction(name: fn)
        pd.colorAttachments[0].pixelFormat = .rgba8Unorm
        let pipeline = try device.makeRenderPipelineState(descriptor:pd)
        let td = MTLTextureDescriptor.texture2DDescriptor(pixelFormat:.rgba8Unorm,width:w,height:h,mipmapped:false)
        td.usage = [.renderTarget]
        td.storageMode = .private
        let tex = try must(device.makeTexture(descriptor: td), "texture")
        let buffer = try must(device.makeBuffer(length:row*h,options:.storageModeShared), "buffer")
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = tex
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].clearColor = MTLClearColorMake(0,0,1,1)
        pass.colorAttachments[0].storeAction = .store
        let commands = try must(queue.makeCommandBuffer(), "command buffer")
        let encoder = try must(commands.makeRenderCommandEncoder(descriptor:pass), "render encoder")
        encoder.setRenderPipelineState(pipeline)
        encoder.drawPrimitives(type:.triangle,vertexStart:0,vertexCount:3)
        encoder.endEncoding()
        let blit = try must(commands.makeBlitCommandEncoder(), "blit")
        blit.copy(from:tex,sourceSlice:0,sourceLevel:0,sourceOrigin:MTLOrigin(x:0,y:0,z:0),sourceSize:MTLSize(width:w,height:h,depth:1),to:buffer,destinationOffset:0,destinationBytesPerRow:row,destinationBytesPerImage:row*h)
        blit.endEncoding()
        commands.commit()
        commands.waitUntilCompleted()
        guard commands.status == .completed else { throw commands.error ?? NSError(domain:"GPU completion",code:2) }
        let bytes = buffer.contents().bindMemory(to:UInt8.self,capacity:row*h)
        var bad=0
        for y in 0..<h {for x in 0..<w {for k in 0..<4 { if bytes[y*row+4*x+k] != expected[k] {bad += 1} }}}
        var raw = Data()
        for y in 0..<h { raw.append(bytes.advanced(by:y*row), count:w*4) }
        try raw.write(to: output.appendingPathComponent(fn+".rgba"))
        print("METAL_RENDER \(fn) channels=\(w*h*4) mismatches=\(bad) status=\(bad == 0 ? "PASS" : "FAIL")")
        if bad != 0 { throw NSError(domain:"pixel mismatch",code:3) }
    }
}
do { try run() } catch { print("METAL_ERROR \(error)"); exit(1) }
