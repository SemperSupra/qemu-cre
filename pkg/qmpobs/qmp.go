// Package qmpobs reads a bounded set of QMP observables from an explicitly
// named local Unix socket. It does not create, command, or retire the VM.
package qmpobs

import (
    "bufio"
    "context"
    "encoding/json"
    "errors"
    "fmt"
    "net"
    "os"
    "path/filepath"
    "time"
)

const maxQMPLine = 1 << 20
const maxAsyncEvents = 32
const defaultTimeout = 8 * time.Second

// Observation is a single read-only view of one QMP connection, not proof
// of a guest process, device fidelity, or the lifetime of a VM owner.
type Observation struct {
    Schema string `json:"schema"`
    Source string `json:"source"`
    Running bool `json:"running"`
    Status string `json:"status"`
    Version Version `json:"version"`
    AsyncEvents int `json:"async_events"`
    GuestEffects bool `json:"guest_effects"`
    ProtocolHandshake bool `json:"protocol_handshake"`
}
type Version struct {
    Major int `json:"major"`
    Minor int `json:"minor"`
    Micro int `json:"micro"`
}
type message struct {
    Greeting *struct{ Version struct{ QEMU Version `json:"qemu"` } `json:"version"` } `json:"QMP"`
    Event string `json:"event"`
    ID json.RawMessage `json:"id"`
    Return json.RawMessage `json:"return"`
    Error json.RawMessage `json:"error"`
}

// Observe permits only QMP negotiation, query-status, and query-version.
// A user-provided socket must be an absolute, existing Unix socket, not a
// symlink. The caller must separately authorize the VM/socket owner.
func Observe(ctx context.Context, socket string) (Observation, error) {
    var result Observation
    if !filepath.IsAbs(socket) { return result, errors.New("QMP socket must be an absolute path") }
    stat, err := os.Lstat(socket)
    if err != nil { return result, fmt.Errorf("QMP socket: %w",err) }
    if stat.Mode() & os.ModeSocket == 0 || stat.Mode() & os.ModeSymlink != 0 {
        return result, errors.New("QMP endpoint is not a direct Unix socket")
    }
    if _, ok := ctx.Deadline(); !ok {
        var cancel context.CancelFunc
        ctx, cancel = context.WithTimeout(ctx,defaultTimeout)
        defer cancel()
    }
    c, err := (&net.Dialer{}).DialContext(ctx,"unix",socket)
    if err != nil { return result,fmt.Errorf("QMP connect: %w",err) }
    defer c.Close()
    return ObserveConnected(ctx,c)
}

// ObserveConnected reuses the already-open transport, allowing a caller to
// verify SO_PEERCRED on this EXACT connection before any QMP negotiation.
// It does not own/close the transport or establish execution authorization.
func ObserveConnected(ctx context.Context,c net.Conn) (Observation,error) {
    var result Observation
    if c==nil { return result,errors.New("nil QMP connection") }
    if _,ok:=ctx.Deadline(); !ok {
        var cancel context.CancelFunc
        ctx,cancel=context.WithTimeout(ctx,defaultTimeout)
        defer cancel()
    }
    if deadline, ok := ctx.Deadline(); ok { _ = c.SetDeadline(deadline) }
    scanner := bufio.NewScanner(c)
    scanner.Buffer(make([]byte,0,4096), maxQMPLine)
    read := func() (message,error) {
        var msg message
        if !scanner.Scan() {
            if err := scanner.Err(); err != nil { return msg,fmt.Errorf("QMP frame: %w",err) }
            return msg, errors.New("QMP closed before expected response")
        }
        if err := json.Unmarshal(scanner.Bytes(), &msg); err != nil {
            return msg,fmt.Errorf("QMP malformed JSON: %w",err)
        }
        return msg,nil
    }
    greet, err := read()
    if err != nil { return result,err }
    if greet.Greeting == nil || greet.Greeting.Version.QEMU.Major <= 0 {
        return result,errors.New("QMP expected genuine versioned greeting")
    }
    eventCount := 0
    query := func(command,id string) (json.RawMessage,error) {
        request,err := json.Marshal(map[string]string{"execute":command,"id":id})
        if err != nil { return nil,err }
        request = append(request,'\n')
        for len(request)>0 {
            var n int
            n,err = c.Write(request)
            if err != nil { return nil,fmt.Errorf("QMP write: %w",err) }
            if n==0 { return nil,errors.New("QMP write zero progress") }
            request=request[n:]
        }
        for i:=0;i<maxAsyncEvents+1;i++ {
            msg,err := read()
            if err != nil { return nil,err }
            if msg.Event != "" {
                eventCount++
                if eventCount>maxAsyncEvents { return nil,errors.New("QMP event bound exceeded") }
                continue
            }
            var actual string
            if err := json.Unmarshal(msg.ID,&actual); err != nil || actual != id {
                return nil,errors.New("QMP reply identity mismatch")
            }
            if len(msg.Error)>0 && string(msg.Error)!="null" { return nil,errors.New("QMP command refused") }
            if len(msg.Return)==0 { return nil,errors.New("QMP no return object") }
            return msg.Return,nil
        }
        return nil,errors.New("QMP async event limit exceeded")
    }
    cap,err := query("qmp_capabilities","cre-capabilities")
    if err != nil { return result,err }
    var capObj map[string]any
    if err:= json.Unmarshal(cap,&capObj); err!=nil || capObj==nil { return result,errors.New("QMP negotiation did not return object") }
    statusRaw,err := query("query-status","cre-status")
    if err != nil { return result,err }
    var status struct { Running *bool `json:"running"`; Status string `json:"status"` }
    if err := json.Unmarshal(statusRaw,&status); err!=nil || status.Running==nil || status.Status=="" {
        return result,errors.New("QMP status envelope invalid")
    }
    versionRaw,err := query("query-version","cre-version")
    if err != nil { return result,err }
    var version struct { QEMU Version `json:"qemu"` }
    if err := json.Unmarshal(versionRaw,&version); err!=nil || version.QEMU.Major<=0 {
        return result,errors.New("QMP version envelope invalid")
    }
    if version.QEMU != greet.Greeting.Version.QEMU {
        return result,errors.New("QMP greeting/version disagreement")
    }
    return Observation{Schema:"cre.qmp.observation/v1",Source:"qmp-readonly",
        Running:*status.Running,Status:status.Status,Version:version.QEMU,
        AsyncEvents:eventCount,GuestEffects:false,ProtocolHandshake:true},nil
}
