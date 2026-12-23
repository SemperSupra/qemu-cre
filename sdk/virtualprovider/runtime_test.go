// SPDX-License-Identifier: GPL-2.0-or-later
//go:build linux

package virtualprovider

import (
	"bytes"
	"context"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

// TestLocalNBD is opt-in. The fixture owns its raw disk, socket and processes.
// State changes depend on observations, not just child startup.
func TestLocalNBD(t *testing.T) {
	if os.Getenv("CRE_TEST_NBD") != "1" {
		t.Skip("set CRE_TEST_NBD=1 for the disposable QEMU test")
	}
	m := Manifest{Version: Version, ID: "local-test", Kind: "block", Transport: NBD, Capabilities: []string{"write", "flush"}}
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	must(m.Negotiate([]string{"write", "flush"}))
	dir, err := os.MkdirTemp("", "cre-nbd-")
	must(err)
	defer os.RemoveAll(dir)
	disk := filepath.Join(dir, "disk.raw")
	must(os.WriteFile(disk, make([]byte, 1048576), 0600))
	state := Stopped
	move := func(to State) { t.Helper(); must(Transition(state, to)); t.Log(state, "->", to); state = to }
	for round := 0; round < 3; round++ {
		func() {
			ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
			defer cancel()
			socket := filepath.Join(dir, fmt.Sprintf("p%d.sock", round))
			must(LocalEndpoint(socket))
			uri := "nbd+unix:///?socket=" + socket
			move(Starting)
			args := []string{"--persistent", "--format=raw", "--socket=" + socket, disk}
			if round == 1 {
				args[3] = disk + ".absent"
			}
			provider := exec.CommandContext(ctx, "qemu-nbd", args...)
			var diag bytes.Buffer
			provider.Stderr = &diag
			must(provider.Start())
			waited := false
			defer func() {
				if !waited {
					provider.Process.Kill()
					provider.Wait()
				}
			}()
			offline := func() {
				c, e := net.DialTimeout("unix", socket, 200*time.Millisecond)
				if e == nil {
					c.Close()
					t.Fatal("retired provider still accepts connections")
				}
				if provider.ProcessState == nil || !provider.ProcessState.Exited() {
					t.Fatal("no normal exit observation")
				}
			}
			if round == 1 {
				e := provider.Wait()
				waited = true
				if e == nil || ctx.Err() != nil || !bytes.Contains(diag.Bytes(), []byte("disk.raw.absent")) {
					t.Fatalf("missing disk control: %v %s", e, diag.String())
				}
				move(Failed)
				offline()
				move(Stopped)
				return
			}
			until := time.Now().Add(4 * time.Second)
			for {
				info, e := os.Lstat(socket)
				if e == nil {
					if info.Mode()&os.ModeSocket == 0 || info.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
						t.Fatal("unexpected socket")
					}
					break
				}
				if !os.IsNotExist(e) || time.Now().After(until) {
					provider.Process.Kill()
					provider.Wait()
					waited = true
					t.Fatalf("provider socket: %v (%s)", e, diag.String())
				}
				time.Sleep(10 * time.Millisecond)
			}
			pattern := "0x00"
			if round == 2 {
				pattern = "0x51"
			}
			probe := exec.CommandContext(ctx, "qemu-io", "-f", "raw", "-c", "read -P "+pattern+" 0 4096", uri)
			if out, e := probe.CombinedOutput(); e != nil || !bytes.Contains(out, []byte("read 4096/4096")) {
				t.Fatalf("readiness %v %s", e, out)
			}
			move(Ready)
			client := exec.CommandContext(ctx, "qemu-io", "-f", "raw", uri)
			var report bytes.Buffer
			client.Stdout = &report
			client.Stderr = &report
			in, e := client.StdinPipe()
			must(e)
			must(client.Start())
			done := false
			defer func() {
				if !done {
					client.Process.Kill()
					client.Wait()
				}
			}()
			value := byte(0x51 + round)
			_, e = fmt.Fprintf(in, "write -P 0x%x 0 4096\nflush\n", value)
			must(e)
			expected := bytes.Repeat([]byte{value}, 4096)
			match := func() bool {
				b, e := os.ReadFile(disk)
				must(e)
				return len(b) == 1048576 && bytes.Equal(b[:4096], expected) && bytes.Equal(b[4096:], make([]byte, len(b)-4096))
			}
			until = time.Now().Add(4 * time.Second)
			for !match() {
				if time.Now().After(until) {
					t.Fatal("no backing effect")
				}
				time.Sleep(10 * time.Millisecond)
			}
			move(Attached)
			move(Draining)
			must(in.Close())
			e = client.Wait()
			done = true
			if e != nil || !bytes.Contains(report.Bytes(), []byte("wrote 4096/4096")) {
				t.Fatalf("client %v %s", e, report.String())
			}
			must(provider.Process.Signal(syscall.SIGTERM))
			e = provider.Wait()
			waited = true
			must(e)
			offline()
			if !match() {
				t.Fatal("retired backing mismatch")
			}
			move(Stopped)
		}()
	}
}
