//go:build linux

package qmpbind

import (
    "context"
    "encoding/json"
    "fmt"
    "net"
    "os"
    "os/exec"
    "path/filepath"
    "testing"
    "time"
)

// A source-controlled fake QMP server tests peer binding, NOT QEMU authenticity.
func fakePeer(t *testing.T, corrupt bool) (string, func()) {
    t.Helper()
    base:=t.TempDir()
    socket:=filepath.Join(base,"control.sock")
    ln,err:=net.Listen("unix",socket)
    if err!=nil{t.Fatal(err)}
    done:=make(chan struct{})
    go func(){
        defer close(done)
        c,err:=ln.Accept()
        if err!=nil{return}
        defer c.Close()
        if corrupt {
            _,_=fmt.Fprintln(c,"not-json")
            return
        }
        _,_=fmt.Fprintln(c,`{"QMP":{"version":{"qemu":{"major":8,"minor":2,"micro":2}}}}`)
        dec:=json.NewDecoder(c)
        for i:=0;i<3;i++ {
            var req struct{
                Execute string `json:"execute"`
                ID string `json:"id"`
            }
            if dec.Decode(&req)!=nil{return}
            var output string
            switch req.Execute {
            case "qmp_capabilities": output=`{}`
            case "query-status": output=`{"running":false,"status":"prelaunch"}`
            case "query-version": output=`{"qemu":{"major":8,"minor":2,"micro":2}}`
            default: return
            }
            _,_=fmt.Fprintf(c,`{"return":%s,"id":%q}`+"\n",output,req.ID)
        }
    }()
    cleanup:=func(){_ =ln.Close();select{case <-done:case <-time.After(2*time.Second):}}
    return socket,cleanup
}

func current(t *testing.T,socket string) Expected {
    t.Helper()
    ticks,err:=procStartTicks(os.Getpid())
    if err!=nil{t.Fatal(err)}
    digest,err:=executableSHA(os.Getpid())
    if err!=nil{t.Fatal(err)}
    return Expected{SocketPath:socket,PID:os.Getpid(),
        StartTicks:ticks,ExecutableSHA256:digest}
}

func TestBoundSamePeerPositive(t *testing.T){
    path,closePeer:=fakePeer(t,false)
    defer closePeer()
    ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second)
    defer cancel()
    evidence,err:=ObserveBound(ctx,current(t,path))
    if err!=nil{t.Fatal(err)}
    if !evidence.IdentityBound || evidence.PeerPID!=os.Getpid() ||
        evidence.Authorization!="NOT_ESTABLISHED" ||
        evidence.WorkspaceConnection!="NOT_CONNECTED" ||
        evidence.QMP.GuestEffects || evidence.QMP.Status!="prelaunch" ||
        evidence.GuestExecution!="NOT_OBSERVED" ||
        evidence.DescendantRetirement!="NOT_ESTABLISHED" {
        t.Fatalf("unqualified or false identity evidence: %+v",evidence)
    }
}

func TestBoundFailClosed(t *testing.T){
    tests:=[]struct{
        name string
        modify func(*Expected)
        corrupt bool
    }{
        {"wrong executable hash",func(x *Expected){x.ExecutableSHA256="f"+x.ExecutableSHA256[1:]},false},
        {"expired start ticks",func(x *Expected){x.StartTicks="1"},false},
        {"wrong PID",func(x *Expected){x.PID=9999999},false},
        {"unadmitted relative path",func(x *Expected){x.SocketPath="control.sock"},false},
        {"missing process identity",func(x *Expected){x.PID=0},false},
        {"malformed peer protocol",func(x *Expected){},true},
    }
    for _,tt:=range tests {
        t.Run(tt.name,func(t *testing.T){
            path,closePeer:=fakePeer(t,tt.corrupt)
            defer closePeer()
            expected:=current(t,path)
            tt.modify(&expected)
            ctx,cancel:=context.WithTimeout(context.Background(),1200*time.Millisecond)
            defer cancel()
            if _,err:=ObserveBound(ctx,expected);err==nil {
                t.Fatal("unqualified identity admitted")
            }
        })
    }
}

func TestRefuseSymlinkAndWorldWritableDirectory(t *testing.T){
    t.Run("symlink",func(t *testing.T){
        socket,closePeer:=fakePeer(t,false)
        defer closePeer()
        alias:=filepath.Join(filepath.Dir(socket),"alias.sock")
        if err:=os.Symlink(socket,alias);err!=nil{t.Fatal(err)}
        exp:=current(t,alias)
        if _,err:=ObserveBound(context.Background(),exp);err==nil{
            t.Fatal("symlink socket admitted")
        }
    })
    t.Run("directory",func(t *testing.T){
        socket,closePeer:=fakePeer(t,false)
        defer closePeer()
        if err:=os.Chmod(filepath.Dir(socket),0777);err!=nil{t.Fatal(err)}
        defer os.Chmod(filepath.Dir(socket),0700)
        if _,err:=ObserveBound(context.Background(),current(t,socket));err==nil{
            t.Fatal("world-writable socket directory admitted")
        }
    })
}

func TestRefuseOtherProcessAsQMPPeer(t *testing.T){
    socket,closePeer:=fakePeer(t,false)
    defer closePeer()
    sleep:=exec.Command("sleep","5")
    err:=sleep.Start()
    if err!=nil{t.Skip("no public sleep executable")}
    defer func(){_ =sleep.Process.Kill();_,_=sleep.Process.Wait()}()
    ticks,err:=procStartTicks(sleep.Process.Pid)
    if err!=nil{t.Fatal(err)}
    digest,err:=executableSHA(sleep.Process.Pid)
    if err!=nil{t.Fatal(err)}
    exp:=Expected{SocketPath:socket,PID:sleep.Process.Pid,
        StartTicks:ticks,ExecutableSHA256:digest}
    ctx,cancel:=context.WithTimeout(context.Background(),2*time.Second)
    defer cancel()
    if _,err:=ObserveBound(ctx,exp);err==nil {
        t.Fatal("different but exact source-known process admitted as QMP peer")
    }
}
