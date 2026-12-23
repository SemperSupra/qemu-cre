// SPDX-License-Identifier: GPL-2.0-or-later
// Package virtualprovider is an experimental control-plane contract.
// It does not implement a QEMU device, data path, or process supervisor.
package virtualprovider

import (
 "fmt"
 "path/filepath"
 "strings"
)

const Version = 1

type Transport string
const (
 NBD Transport = "nbd-unix"
 VhostUser Transport = "vhost-user-unix"
 VFIOUser Transport = "vfio-user-unix"
)

type Manifest struct {
 Version int
 ID string
 Kind string
 Transport Transport
 Capabilities []string
}

func (m Manifest) Validate() error {
 if m.Version != Version || strings.TrimSpace(m.ID) == "" || strings.TrimSpace(m.Kind) == "" {
  return fmt.Errorf("unsupported version or missing provider identity")
 }
 switch m.Transport {
 case NBD, VhostUser, VFIOUser:
 default: return fmt.Errorf("unsupported transport")
 }
 seen := make(map[string]bool)
 for _, c := range m.Capabilities {
  if strings.TrimSpace(c) == "" || seen[c] { return fmt.Errorf("empty or duplicate capability") }
  seen[c] = true
 }
 return nil
}

// Negotiate rejects unavailable capabilities instead of silently degrading.
func (m Manifest) Negotiate(required []string) error {
 if err := m.Validate(); err != nil { return err }
 available := make(map[string]bool)
 for _, c := range m.Capabilities { available[c] = true }
 for _, c := range required {
  if !available[c] { return fmt.Errorf("unsupported capability: %s", c) }
 }
 return nil
}

// LocalEndpoint checks syntax only; ownership and actual socket type must be
// independently verified by the process supervisor before attachment.
func LocalEndpoint(path string) error {
 if !filepath.IsAbs(path) || filepath.Clean(path) != path || path == "/" {
  return fmt.Errorf("absolute canonical local socket path required")
 }
 return nil
}

type State string
const (
 Stopped State = "stopped"
 Starting State = "starting"
 Ready State = "ready"
 Attached State = "attached"
 Draining State = "draining"
 Failed State = "failed"
)

// Transition is a pure lifecycle guard, not a claim about runtime health.
// Callers must supply independently observed readiness/detachment.
func Transition(from, to State) error {
 allowed := map[State][]State{
  Stopped: {Starting},
  Starting: {Ready, Failed},
  Ready: {Attached, Draining, Failed},
  Attached: {Draining, Failed},
  Draining: {Stopped, Failed},
  Failed: {Stopped},
 }
 for _, permitted := range allowed[from] {
  if permitted == to { return nil }
 }
 return fmt.Errorf("invalid transition %s -> %s", from, to)
}
