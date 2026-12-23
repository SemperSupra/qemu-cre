// SPDX-License-Identifier: GPL-2.0-or-later
package virtualprovider

import "testing"

func TestManifestAndNegotiation(t *testing.T) {
 valid := Manifest{Version:Version, ID:"fixture", Kind:"block", Transport:NBD, Capabilities:[]string{"read","write","flush"}}
 if err := valid.Negotiate([]string{"flush","read"}); err != nil { t.Fatal(err) }
 for _, c := range []string{"migration","discard",""} {
  if valid.Negotiate([]string{c}) == nil { t.Fatalf("unexpected capability %q", c) }
 }
 bad := []Manifest{
  {Version:2, ID:"x", Kind:"block", Transport:NBD},
  {Version:1, ID:"", Kind:"block", Transport:NBD},
  {Version:1, ID:"x", Kind:"block", Transport:"unknown"},
  {Version:1, ID:"x", Kind:"block", Transport:NBD, Capabilities:[]string{"read","read"}},
 }
 for _, m := range bad { if m.Validate() == nil { t.Fatalf("accepted invalid manifest: %+v",m) } }
}

func TestLifecycle(t *testing.T) {
 states := []State{Stopped, Starting, Ready, Attached, Draining, Stopped}
 for i:=1; i<len(states); i++ { if err:=Transition(states[i-1],states[i]); err!=nil { t.Fatal(err) } }
 for _, pair := range [][2]State{{Stopped,Attached},{Failed,Attached},{Attached,Stopped},{Starting,Attached},{Draining,Ready}} {
  if Transition(pair[0],pair[1])==nil { t.Fatalf("accepted invalid pair %v",pair) }
 }
 if Transition(Attached,Failed)!=nil || Transition(Failed,Stopped)!=nil { t.Fatal("failure retirement rejected") }
}

func TestLocalEndpoint(t *testing.T) {
 if LocalEndpoint("/tmp/fixture/provider.sock")!=nil { t.Fatal("valid path rejected") }
 for _, s := range []string{"tcp://localhost:9000","relative.sock","/tmp/../tmp/sock","/"} {
  if LocalEndpoint(s)==nil { t.Fatalf("invalid endpoint %s",s) }
 }
}
