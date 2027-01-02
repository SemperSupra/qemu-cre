package qmpobs
import (
    "bufio"
    "context"
    "fmt"
    "net"
    "os"
    "path/filepath"
    "strings"
    "testing"
    "time"
)
const greeting = `{"QMP":{"version":{"qemu":{"major":8,"minor":2,"micro":2}},"capabilities":[]}}`
type broken string
// This synthetic peer tests protocol and refusal only, not QEMU authenticity.
func syntheticServer(t *testing.T, flaw broken) string {
    t.Helper()
    path := filepath.Join(t.TempDir(),"qmp.sock")
    listen,err:=net.Listen("unix",path)
    if err!=nil { t.Fatal(err) }
    t.Cleanup(func(){_ = listen.Close()})
    go func(){
        c,err:=listen.Accept()
        if err!=nil {return}
        defer c.Close()
        peer:=bufio.NewScanner(c)
        write:=func(s string){ _,_ = fmt.Fprintln(c,s) }
        if flaw == "greeting" {write(`{"unexpected":true}`);return}
        write(greeting)
        for peer.Scan() {
            line:=peer.Text()
            var id,reply string
            switch {
            case strings.Contains(line,`"qmp_capabilities"`):
                id="cre-capabilities";reply=`{}`
            case strings.Contains(line,`"query-status"`):
                id="cre-status";reply=`{"running":false,"status":"prelaunch"}`
                if flaw=="status" {reply=`{"status":"prelaunch"}`}
                if flaw=="event" {write(`{"event":"STOP","timestamp":{"seconds":1,"microseconds":2}}`)}
                if flaw=="event-flood" {for i:=0;i<34;i++ {write(`{"event":"STOP"}`)}}
            case strings.Contains(line,`"query-version"`):
                id="cre-version";reply=`{"qemu":{"major":8,"minor":2,"micro":2}}`
                if flaw=="version" {reply=`{"qemu":{"major":9,"minor":0,"micro":0}}`}
            default: return
            }
            if flaw=="id" && id=="cre-status" {id="other-transaction"}
            if flaw=="error" && id=="cre-status" {write(fmt.Sprintf(`{"error":{"class":"GenericError","desc":"refused"},"id":%q}`,id));return}
            if flaw=="malformed" && id=="cre-status" {write(`{not-json`);return}
            if flaw=="oversize" && id=="cre-status" {write(strings.Repeat("z",maxQMPLine+10));return}
            write(fmt.Sprintf(`{"return":%s,"id":%q}`,reply,id))
        }
    }()
    return path
}
func TestObserveSyntheticProtocol(t *testing.T) {
    for _,scenario:=range []broken{"","event"} {
        t.Run(string(scenario),func(t *testing.T){
            socket:=syntheticServer(t,scenario)
            ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second)
            defer cancel()
            got,err:=Observe(ctx,socket)
            if err!=nil {t.Fatal(err)}
            if got.Status!="prelaunch" || got.Running || got.Version.Major!=8 ||
               got.GuestEffects || !got.ProtocolHandshake || got.Source!="qmp-readonly" {
                t.Fatalf("unexpected claimed observation %+v",got)
            }
            if scenario=="event" && got.AsyncEvents!=1 {t.Fatalf("missing async event %+v",got)}
        })
    }
}
func TestRefusesFakeOrMalformedPeer(t *testing.T) {
    for _,scenario:=range []broken{"greeting","status","id","error","version","malformed","oversize","event-flood"} {
        t.Run(string(scenario),func(t *testing.T){
            socket:=syntheticServer(t,scenario)
            ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second)
            defer cancel()
            if _,err:=Observe(ctx,socket);err==nil {t.Fatal("malformed QMP accepted")}
        })
    }
}
func TestRefusesNonSocketAndSymlink(t *testing.T){
    if _,err:=Observe(context.Background(),"relative-qmp.sock");err==nil{t.Fatal("relative path accepted")}
    path:=filepath.Join(t.TempDir(),"fake")
    if err:=os.WriteFile(path,[]byte("not a socket"),0600);err!=nil {t.Fatal(err)}
    if _,err:=Observe(context.Background(),path);err==nil{t.Fatal("regular file accepted")}
    sock:=syntheticServer(t,"")
    link:=filepath.Join(t.TempDir(),"socket-link")
    if err:=os.Symlink(sock,link);err!=nil{t.Fatal(err)}
    if _,err:=Observe(context.Background(),link);err==nil{t.Fatal("symlink accepted")}
}
