// crebind binds a finite read-only QMP observation to the exact Linux Unix
// peer PID, process incarnation, executable digest and local socket inode.
// It NEVER admits an execution assignment or authorizes a guest effect.
package main

import (
    "context"
    "encoding/json"
    "flag"
    "fmt"
    "os"
    "time"

    "github.com/SemperSupra/qemu-cre/pkg/qmpbind"
)

func main(){
    socket:=flag.String("socket","","absolute Unix QMP socket")
    pid:=flag.Int("pid",0,"expected independently obtained QEMU process PID")
    ticks:=flag.String("start-ticks","","expected /proc/<pid>/stat field 22")
    digest:=flag.String("exe-sha256","","expected actual process executable SHA256")
    timeout:=flag.Duration("timeout",8*time.Second,"bounded observation timeout, <=30s")
    flag.Parse()
    if flag.NArg()!=0 || *socket=="" || *pid<2 || *ticks=="" ||
        *digest=="" || *timeout<=0 || *timeout>30*time.Second {
        fmt.Fprintln(os.Stderr,"refused: -socket, -pid, -start-ticks, -exe-sha256 required; timeout in (0,30s]; no positional arguments")
        os.Exit(2)
    }
    ctx,cancel:=context.WithTimeout(context.Background(),*timeout)
    defer cancel()
    result,err:=qmpbind.ObserveBound(ctx,qmpbind.Expected{
        SocketPath:*socket,PID:*pid,StartTicks:*ticks,ExecutableSHA256:*digest,
    })
    if err!=nil{
        fmt.Fprintln(os.Stderr,"identity preflight refused:",err)
        os.Exit(1)
    }
    if err:=json.NewEncoder(os.Stdout).Encode(result);err!=nil{
        fmt.Fprintln(os.Stderr,"evidence encoding refused:",err)
        os.Exit(1)
    }
}
