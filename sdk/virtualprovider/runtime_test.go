// SPDX-License-Identifier: GPL-2.0-or-later
//go:build linux

package virtualprovider

import (
	"bytes"
	"context"
	"errors"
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
	session := filepath.Base(dir)
	t.Logf("session=%s guest=%t", session, os.Getenv("CRE_TEST_GUEST") == "1")
	state := Stopped
	move := func(to State) { t.Helper(); must(Transition(state, to)); t.Log(state, "->", to); state = to }
	for round := 0; round < 3; round++ {
		func() {
			guest := os.Getenv("CRE_TEST_GUEST") == "1"
			limit := 12 * time.Second
			if guest {
				limit = 150 * time.Second
			}
			ctx, cancel := context.WithTimeout(context.Background(), limit)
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
				// A failed open can leave a stale socket in our private temp directory.
				// Attribute that removal to the fixture, never to the provider.
				if round == 1 && errors.Is(e, syscall.ECONNREFUSED) {
					if provider.ProcessState == nil || !provider.ProcessState.Exited() || provider.ProcessState.ExitCode() <= 0 {
						t.Fatal("missing failed-open exit")
					}
					info, err := os.Lstat(socket)
					must(err)
					if info.Mode()&os.ModeSocket == 0 || info.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
						t.Fatal("unexpected failed-open endpoint")
					}
					t.Logf("session=%s round=1 stale=ECONNREFUSED owned-socket=true cleanup=fixture", session)
					must(os.Remove(socket))
					c, e = net.DialTimeout("unix", socket, 200*time.Millisecond)
					if e == nil {
						c.Close()
						t.Fatal("endpoint still accepts after cleanup")
					}
				}
				if !errors.Is(e, syscall.ENOENT) {
					t.Fatalf("ambiguous endpoint retirement: %v", e)
				}
				if _, err := os.Lstat(socket); !errors.Is(err, syscall.ENOENT) {
					t.Fatalf("socket path remains or is inaccessible: %v", err)
				}
				if provider.ProcessState == nil || !provider.ProcessState.Exited() {
					t.Fatal("no normal exit observation")
				}
				t.Logf("session=%s round=%d exit=%d dial=ENOENT lstat=ENOENT", session, round, provider.ProcessState.ExitCode())
			}
			if round == 1 {
				e := provider.Wait()
				waited = true
				if e == nil || ctx.Err() != nil || !bytes.Contains(diag.Bytes(), []byte("disk.raw.absent")) {
					t.Fatalf("missing disk control: %v %s", e, diag.String())
				}
				t.Logf("session=%s round=1 missing-media=true", session)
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
			before, err := os.ReadFile(disk)
			must(err)
			deny := exec.CommandContext(ctx, "qemu-io", "-r", "-f", "raw", "-c", "write -P 0xa5 4096 4096", uri)
			deny.Env = append(os.Environ(), "LC_ALL=C")
			out, err := deny.CombinedOutput()
			if err == nil || ctx.Err() != nil || !bytes.Equal(bytes.TrimSpace(out), []byte("qemu-io: Block node is read-only")) {
				t.Fatalf("read-only control: %v %s", err, out)
			}
			after, err := os.ReadFile(disk)
			must(err)
			if !bytes.Equal(before, after) {
				t.Fatal("read-only probe changed backing")
			}
			t.Logf("session=%s round=%d client=read-only unchanged=true diagnostic=%q", session, round, out)
			value := byte(0x51 + round)
			client := exec.CommandContext(ctx, "qemu-io", "-f", "raw", uri)
			if guest {
				client = exec.CommandContext(ctx, "qemu-system-x86_64", "-machine", "q35,accel=tcg", "-cpu", "max", "-m", "768", "-no-reboot", "-display", "none", "-serial", "stdio", "-monitor", "none", "-nodefaults", "-nic", "none", "-kernel", os.Getenv("CRE_KERNEL"), "-initrd", os.Getenv("CRE_INITRD"), "-append", fmt.Sprintf("console=ttyS0 rdinit=/init panic=1 cre_round=%d", round), "-blockdev", "driver=nbd,server.type=unix,server.path="+socket+",node-name=disk", "-device", "virtio-blk-pci,drive=disk")
			}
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
			if !guest {
				_, e = fmt.Fprintf(in, "write -P 0x%x 0 4096\nflush\n", value)
				must(e)
			}
			expected := bytes.Repeat([]byte{value}, 4096)
			match := func() bool {
				b, e := os.ReadFile(disk)
				must(e)
				return len(b) == 1048576 && bytes.Equal(b[:4096], expected) && bytes.Equal(b[4096:], make([]byte, len(b)-4096))
			}
			until = time.Now().Add(limit - 2*time.Second)
			for !match() {
				if time.Now().After(until) {
					client.Process.Kill()
					client.Wait()
					done = true
					t.Fatalf("no backing effect: %s", report.String())
				}
				time.Sleep(10 * time.Millisecond)
			}
			move(Attached)
			move(Draining)
			must(in.Close())
			e = client.Wait()
			done = true
			marker := "wrote 4096/4096"
			if guest {
				marker = fmt.Sprintf("CRE_SDK_GUEST_PASS round=%d", round)
			}
			if e != nil || !bytes.Contains(report.Bytes(), []byte(marker)) || bytes.Contains(report.Bytes(), []byte("CRE_GUEST_FAIL")) {
				t.Fatalf("client %v %s", e, report.String())
			}
			t.Logf("witness %s, backing byte=%02x, 4096 bytes and unchanged tail", marker, value)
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
