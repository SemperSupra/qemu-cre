//go:build linux

// Package qmpbind proves a narrow live Unix QMP peer/process/socket identity.
// This package does NOT authenticate execution authorization or issue a grant.
package qmpbind

import (
    "context"
    "crypto/sha256"
    "encoding/hex"
    "errors"
    "fmt"
    "io"
    "net"
    "os"
    "path/filepath"
    "strconv"
    "strings"
    "syscall"

    "github.com/SemperSupra/qemu-cre/pkg/qmpobs"
)

const maxExeBytes int64 = 128 << 20

type Expected struct {
    SocketPath string
    PID int
    StartTicks string
    ExecutableSHA256 string
}

type Evidence struct {
    Schema string `json:"schema"`
    PeerPID int `json:"peer_pid"`
    PeerUID uint32 `json:"peer_uid"`
    PeerGID uint32 `json:"peer_gid"`
    ProcessStartTicks string `json:"process_start_ticks"`
    ProcessExecutableSHA256 string `json:"process_executable_sha256"`
    SocketInode uint64 `json:"socket_inode"`
    BootID string `json:"boot_id"`
    QMP qmpobs.Observation `json:"qmp"`
    IdentityBound bool `json:"identity_bound"`
    Authorization string `json:"authorization"`
    WorkspaceConnection string `json:"workspace_connection"`
    GuestExecution string `json:"guest_execution"`
    DescendantRetirement string `json:"descendant_retirement"`
}

func validateExpected(e Expected) error {
    if e.PID < 2 { return errors.New("expected PID must be a live non-init process") }
    if !filepath.IsAbs(e.SocketPath) { return errors.New("QMP socket must be absolute") }
    if _,err:=strconv.ParseUint(e.StartTicks,10,64); err!=nil || e.StartTicks=="" {
        return errors.New("expected process start ticks invalid")
    }
    if len(e.ExecutableSHA256)!=64 || strings.ToLower(e.ExecutableSHA256)!=e.ExecutableSHA256 {
        return errors.New("expected executable hash must be lowercase SHA256")
    }
    if _,err:=hex.DecodeString(e.ExecutableSHA256);err!=nil{
        return errors.New("expected executable SHA256 malformed")
    }
    return nil
}

func procStartTicks(pid int) (string,error) {
    raw,err:=os.ReadFile(fmt.Sprintf("/proc/%d/stat",pid))
    if err!=nil{return "",fmt.Errorf("read process incarnation: %w",err)}
    end:=strings.LastIndexByte(string(raw),')')
    if end<0 || end+1>=len(raw) {return "",errors.New("malformed process stat")}
    fields:=strings.Fields(string(raw[end+1:]))
    // /proc/<pid>/stat starttime is field 22; the suffix begins at field 3.
    if len(fields)<=19 {return "",errors.New("missing process start ticks")}
    v:=fields[19]
    if _,err:=strconv.ParseUint(v,10,64);err!=nil{return "",errors.New("invalid process ticks")}
    return v,nil
}

func bootID() (string,error) {
    b,err:=os.ReadFile("/proc/sys/kernel/random/boot_id")
    if err!=nil{return "",fmt.Errorf("read boot identity: %w",err)}
    id:=strings.TrimSpace(string(b))
    if len(id)!=36 {return "",errors.New("invalid boot identity")}
    return id,nil
}

func executableSHA(pid int) (string,error) {
    f,err:=os.Open(fmt.Sprintf("/proc/%d/exe",pid))
    if err!=nil{return "",fmt.Errorf("process exe: %w",err)}
    defer f.Close()
    st,err:=f.Stat()
    if err!=nil{return "",err}
    if !st.Mode().IsRegular() || st.Size()<1 || st.Size()>maxExeBytes {
        return "",errors.New("process executable outside size/type bounds")
    }
    h:=sha256.New()
    n,err:=io.CopyN(h,f,maxExeBytes+1)
    if err!=nil && !errors.Is(err,io.EOF) {return "",fmt.Errorf("process exe bytes: %w",err)}
    if n>maxExeBytes {return "",errors.New("process exe exceeded bounded read")}
    return hex.EncodeToString(h.Sum(nil)),nil
}

func checkedSocket(path string) (os.FileInfo, uint64, error) {
    st,err:=os.Lstat(path)
    if err!=nil {return nil,0,fmt.Errorf("socket path: %w",err)}
    if st.Mode() & os.ModeSocket == 0 || st.Mode() & os.ModeSymlink != 0 {
        return nil,0,errors.New("not a direct Unix socket")
    }
    dir,err:=os.Stat(filepath.Dir(path))
    if err!=nil{return nil,0,err}
    if !dir.IsDir() || dir.Mode().Perm()&0022!=0 {
        return nil,0,errors.New("socket directory writable by group/others")
    }
    raw,ok:=st.Sys().(*syscall.Stat_t)
    if !ok{return nil,0,errors.New("Unix socket inode unavailable")}
    return st,raw.Ino,nil
}

func peerCred(c *net.UnixConn) (*syscall.Ucred,error) {
    fd,err:=c.SyscallConn()
    if err!=nil{return nil,err}
    var cred *syscall.Ucred
    var serr error
    if err=fd.Control(func(n uintptr){
        cred,serr=syscall.GetsockoptUcred(int(n),syscall.SOL_SOCKET,syscall.SO_PEERCRED)
    });err!=nil{return nil,err}
    if serr!=nil{return nil,serr}
    if cred==nil{return nil,errors.New("missing socket peer credentials")}
    return cred,nil
}

// ObserveBound uses SO_PEERCRED and procfs to bind a QMP observation to the
// very SAME Unix connection. Caller-provided expected values are NOT proof of
// an admitted assignment; this returns authorization NOT_ESTABLISHED always.
func ObserveBound(ctx context.Context,e Expected) (Evidence,error) {
    var out Evidence
    if err:=validateExpected(e);err!=nil{return out,err}
    original,ino,err:=checkedSocket(e.SocketPath)
    if err!=nil{return out,err}
    before,err:=procStartTicks(e.PID)
    if err!=nil{return out,err}
    if before!=e.StartTicks{return out,errors.New("process incarnation mismatch")}
    bootBefore,err:=bootID()
    if err!=nil{return out,err}
    binaryBefore,err:=executableSHA(e.PID)
    if err!=nil{return out,err}
    if binaryBefore!=e.ExecutableSHA256{return out,errors.New("process executable digest mismatch")}

    d:=net.Dialer{}
    conn,err:=d.DialContext(ctx,"unix",e.SocketPath)
    if err!=nil{return out,fmt.Errorf("socket connect: %w",err)}
    defer conn.Close()
    unix,ok:=conn.(*net.UnixConn)
    if !ok{return out,errors.New("expected Unix transport")}
    credentials,err:=peerCred(unix)
    if err!=nil{return out,err}
    if int(credentials.Pid)!=e.PID {
        return out,errors.New("QMP peer PID mismatches process identity")
    }
    // Same transport, not a second potentially substituted socket.
    observation,err:=qmpobs.ObserveConnected(ctx,conn)
    if err!=nil{return out,fmt.Errorf("bounded same-peer QMP observation: %w",err)}

    after,err:=procStartTicks(e.PID)
    if err!=nil{return out,err}
    if after!=before{return out,errors.New("process incarnation changed during observation")}
    binaryAfter,err:=executableSHA(e.PID)
    if err!=nil{return out,err}
    if binaryAfter!=binaryBefore{return out,errors.New("process executable changed during observation")}
    bootAfter,err:=bootID()
    if err!=nil{return out,err}
    if bootAfter!=bootBefore{return out,errors.New("host boot identity changed")}
    current,currentIno,err:=checkedSocket(e.SocketPath)
    if err!=nil{return out,err}
    if !os.SameFile(original,current)||currentIno!=ino {
        return out,errors.New("QMP endpoint replaced during observation")
    }
    return Evidence{Schema:"cre.qmp.peer-binding/v1",PeerPID:e.PID,
        PeerUID:credentials.Uid,PeerGID:credentials.Gid,
        ProcessStartTicks:before, ProcessExecutableSHA256:binaryBefore,
        SocketInode:ino,BootID:bootBefore,QMP:observation,
        IdentityBound:true,Authorization:"NOT_ESTABLISHED",
        WorkspaceConnection:"NOT_CONNECTED",GuestExecution:"NOT_OBSERVED",
        DescendantRetirement:"NOT_ESTABLISHED"},nil
}
