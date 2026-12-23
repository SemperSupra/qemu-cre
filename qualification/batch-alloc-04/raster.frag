#version 450
layout(push_constant) uniform Params { int invert; } params;
layout(location=0) out vec4 color;
void main(){
    int cell=(int(gl_FragCoord.x)/8+int(gl_FragCoord.y)/8+params.invert)%2;
    color=cell==0?vec4(1,0,0,1):vec4(0,1,0,1);
}
