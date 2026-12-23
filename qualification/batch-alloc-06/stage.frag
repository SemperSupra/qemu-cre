#version 450
layout(push_constant) uniform Params { int invert; int halfSide; int rounds; } params;
layout(location=0) out vec4 color;
void main(){
    int x=int(gl_FragCoord.x), y=int(gl_FragCoord.y);
    int cell=(x/params.halfSide+y/params.halfSide+params.invert)%2;
    if(params.rounds>0){
        uint v=uint(x+y*(params.halfSide*2));
        for(int i=0;i<params.rounds;i++){v=v*1664525u+1013904223u;v^=v>>13;}
        cell=int(v&1u);
    }
    color=cell==0?vec4(1,0,0,1):vec4(0,1,0,1);
}
