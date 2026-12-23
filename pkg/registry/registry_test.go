package registry

import (
    "encoding/json"
    "os"
    "path/filepath"
    "strings"
    "testing"
)

func valid() Manifest {
    return Manifest{
        Schema: "cre.capability/v1", ID: "cre.sensor.tcg.exec", Workstream: "CRE-03",
        Product: "instrumented-runtime", Kind: "sensor",
        Interface: "cre.sensor.tcg/1", Availability: "not-connected",
        Qualification: "external-synthetic", Classification: "public-synthetic",
        Description: "Synthetic TCG executed-TB sensor declaration",
        Scope: "Original public QEMU 8.2.2 ARM64 synthetic fixture only",
        Sources: []Source{{Repository: "SemperSupra/agent-dispatch", Commit: "3fed262bb935ae8e07883e423a594ed670f51fb0", PullRequest: 1562}},
        Evidence: []Evidence{{URL: "https://github.com/SemperSupra/agent-dispatch/actions/runs/49066981318", Claim: "External synthetic TCG source venue success, not CRE connection"}},
    }
}

func encode(m Manifest) []byte { b, _ := json.Marshal(m); return b }

func TestValidManifest(t *testing.T) {
    m, err := parse(encode(valid()))
    if err != nil || m.ID != valid().ID { t.Fatalf("valid: %+v %v", m, err) }
}

func TestNegativeAdmissionControls(t *testing.T) {
    tests := map[string]func(*Manifest){
        "unsupported schema": func(m *Manifest) { m.Schema = "cre.capability/v2" },
        "private classification": func(m *Manifest) { m.Classification = "private" },
        "private source": func(m *Manifest) { m.Sources[0].Repository = "SemperSupra/secret-private" },
        "missing SHA": func(m *Manifest) { m.Sources[0].Commit = "" },
        "wrong SHA": func(m *Manifest) { m.Sources[0].Commit = strings.Repeat("X", 40) },
        "connected self-claim": func(m *Manifest) { m.Availability = "connected" },
        "hardware self-claim": func(m *Manifest) { m.Qualification = "hardware-qualified" },
        "no external evidence": func(m *Manifest) { m.Evidence = nil },
        "invalid workstream": func(m *Manifest) { m.Workstream = "CRE-99" },
        "bad product": func(m *Manifest) { m.Product = "self-authorized-agent" },
    }
    for label, change := range tests {
        t.Run(label, func(t *testing.T) {
            m := valid(); change(&m)
            if _, err := parse(encode(m)); err == nil { t.Fatalf("must refuse %s", label) }
        })
    }
}

func TestMalformedEnvelope(t *testing.T) {
    good := encode(valid())
    for _, data := range [][]byte{
        nil, bytesLarge(), append(good, []byte("\n{}")...),
        append(good[:len(good)-1], []byte(`, "unsafe": true}`)...),
    } {
        if _, err := parse(data); err == nil { t.Fatal("bad envelope accepted") }
    }
}

func bytesLarge() []byte { return []byte(strings.Repeat("x", MaxManifestBytes+1)) }

func TestDirectoryRejectsDuplicates(t *testing.T) {
    dir := t.TempDir()
    b := encode(valid())
    for _, name := range []string{"a.json", "b.json"} {
        if err := os.WriteFile(filepath.Join(dir, name), b, 0600); err != nil { t.Fatal(err) }
    }
    if _, err := ValidatePath(dir); err == nil { t.Fatal("duplicate ID accepted") }
}

func TestDirectoryPositive(t *testing.T) {
    dir := t.TempDir()
    if err := os.WriteFile(filepath.Join(dir,"one.json"), encode(valid()), 0600); err != nil {t.Fatal(err)}
    n, err := ValidatePath(dir)
    if err != nil || n != 1 {t.Fatalf("expected one: %d %v", n, err)}
}
