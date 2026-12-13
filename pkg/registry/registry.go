// Package registry validates read-only public CRE capability declarations.
// This is NOT a runtime permission broker, execution scheduler, or evidence oracle.
package registry

import (
    "bytes"
    "encoding/json"
    "errors"
    "fmt"
    "io"
    "os"
    "path/filepath"
    "regexp"
    "strings"
)

const MaxManifestBytes = 65536

var (
    idRE = regexp.MustCompile(`^cre\.[a-z][a-z0-9._-]{2,100}$`)
    workstreamRE = regexp.MustCompile(`^CRE-(0[1-9]|1[0-8])$`)
    repoRE = regexp.MustCompile(`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`)
    commitRE = regexp.MustCompile(`^[0-9a-f]{40}$`)
)

type Source struct {
    Repository string `json:"repository"`
    Commit string `json:"commit"`
    PullRequest int `json:"pull_request,omitempty"`
}

type Evidence struct {
    URL string `json:"url"`
    Claim string `json:"claim"`
}

type Manifest struct {
    Schema string `json:"schema"`
    ID string `json:"id"`
    Workstream string `json:"workstream"`
    Product string `json:"product"`
    Kind string `json:"kind"`
    Interface string `json:"interface"`
    Availability string `json:"availability"`
    Qualification string `json:"qualification"`
    Classification string `json:"classification"`
    Description string `json:"description"`
    Scope string `json:"scope"`
    Sources []Source `json:"sources"`
    Evidence []Evidence `json:"evidence"`
}

func parse(data []byte) (Manifest, error) {
    var m Manifest
    if len(data) == 0 || len(data) > MaxManifestBytes {
        return m, errors.New("MANIFEST_SIZE")
    }
    d := json.NewDecoder(bytes.NewReader(data))
    d.DisallowUnknownFields()
    if err := d.Decode(&m); err != nil {
        return m, fmt.Errorf("MANIFEST_JSON: %w", err)
    }
    var extra any
    if err := d.Decode(&extra); !errors.Is(err, io.EOF) {
        return m, errors.New("TRAILING_JSON")
    }
    return m, m.Validate()
}

func oneOf(s string, values ...string) bool {
    for _, v := range values {
        if s == v { return true }
    }
    return false
}

func (m Manifest) Validate() error {
    switch {
    case m.Schema != "cre.capability/v1":
        return errors.New("SCHEMA")
    case !idRE.MatchString(m.ID):
        return errors.New("ID")
    case !workstreamRE.MatchString(m.Workstream):
        return errors.New("WORKSTREAM")
    case !oneOf(m.Product, "instrumented-runtime", "monitored-embodiment"):
        return errors.New("PRODUCT")
    case !oneOf(m.Kind, "vantage", "sensor", "actuator", "protector", "integrator", "embodiment", "evidence", "experiment"):
        return errors.New("KIND")
    case len(m.Interface) < 6 || len(m.Interface) > 120 || strings.ContainsAny(m.Interface, "\r\n\t"):
        return errors.New("INTERFACE")
    case m.Availability != "not-connected":
        return errors.New("NOT_CONNECTED_ONLY")
    case !oneOf(m.Qualification, "candidate", "external-synthetic"):
        return errors.New("QUALIFICATION")
    case m.Classification != "public-synthetic":
        return errors.New("PUBLIC_ONLY")
    case len(strings.TrimSpace(m.Description)) < 12 || len(m.Description) > 1024:
        return errors.New("DESCRIPTION")
    case len(strings.TrimSpace(m.Scope)) < 12 || len(m.Scope) > 1024:
        return errors.New("SCOPE")
    case len(m.Sources) == 0 || len(m.Sources) > 16:
        return errors.New("SOURCES")
    case len(m.Evidence) > 64:
        return errors.New("EVIDENCE_BUDGET")
    }
    for _, s := range m.Sources {
        if !repoRE.MatchString(s.Repository) || !commitRE.MatchString(s.Commit) || s.PullRequest < 0 {
            return errors.New("SOURCE_PIN")
        }
        if strings.Contains(strings.ToLower(s.Repository), "private") {
            return errors.New("PRIVATE_SOURCE")
        }
    }
    for _, e := range m.Evidence {
        if !strings.HasPrefix(e.URL, "https://github.com/") || len(e.URL) > 512 ||
            strings.ContainsAny(e.URL, " \t\r\n@?#") ||
            len(strings.TrimSpace(e.Claim)) < 12 || len(e.Claim) > 1024 {
            return errors.New("EVIDENCE_FORMAT")
        }
    }
    if m.Qualification == "external-synthetic" && len(m.Evidence) == 0 {
        return errors.New("EXTERNAL_EVIDENCE_REQUIRED")
    }
    return nil
}

func Read(path string) (Manifest, error) {
    f, err := os.Open(path)
    if err != nil { return Manifest{}, err }
    defer f.Close()
    data, err := io.ReadAll(io.LimitReader(f, MaxManifestBytes+1))
    if err != nil { return Manifest{}, err }
    return parse(data)
}

// ValidatePath checks one manifest or all JSON files directly in a directory.
// No network, child process, dynamic plugin or device operation is performed.
func ValidatePath(path string) (int, error) {
    st, err := os.Stat(path)
    if err != nil { return 0, err }
    paths := []string{path}
    if st.IsDir() {
        entries, err := os.ReadDir(path)
        if err != nil { return 0, err }
        paths = nil
        for _, entry := range entries {
            if entry.Type().IsRegular() && strings.HasSuffix(entry.Name(), ".json") {
                paths = append(paths, filepath.Join(path, entry.Name()))
            }
        }
        if len(paths) == 0 { return 0, errors.New("EMPTY_REGISTRY") }
    }
    seen := map[string]bool{}
    for _, p := range paths {
        m, err := Read(p)
        if err != nil { return 0, fmt.Errorf("%s: %w", filepath.Base(p), err) }
        if seen[m.ID] { return 0, fmt.Errorf("%s: DUPLICATE_ID", filepath.Base(p)) }
        seen[m.ID] = true
    }
    return len(paths), nil
}
