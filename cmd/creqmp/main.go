// creqmp exposes a finite read-only QMP observation to human, automation and
// agent consumers. It does not authorize or change a guest or process.
package main

import (
    "context"
    "encoding/json"
    "flag"
    "fmt"
    "os"
    "time"
    "github.com/SemperSupra/qemu-cre/pkg/qmpobs"
)
func main() {
    socket := flag.String("socket","","absolute path to an already-authorized local QMP Unix socket")
    duration := flag.Duration("timeout",8*time.Second,"bounded QMP observation timeout (max 30s)")
    flag.Parse()
    if *socket == "" || *duration <= 0 || *duration > 30*time.Second || flag.NArg()!=0 {
        fmt.Fprintln(os.Stderr,"refused: -socket is required; -timeout must be in (0,30s]; no positional arguments")
        os.Exit(2)
    }
    ctx,cancel:=context.WithTimeout(context.Background(),*duration)
    defer cancel()
    result,err:=qmpobs.Observe(ctx,*socket)
    if err!=nil { fmt.Fprintln(os.Stderr,"observation refused:",err); os.Exit(1) }
    if err:=json.NewEncoder(os.Stdout).Encode(result); err!=nil {
        fmt.Fprintln(os.Stderr,"output refused:",err);os.Exit(1)
    }
}
