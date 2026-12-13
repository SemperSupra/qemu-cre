// crectl: read-only CRE capability manifest checker; never controls a VM.
package main

import (
    "fmt"
    "os"
    "github.com/SemperSupra/qemu-cre/pkg/registry"
)

func main() {
    if len(os.Args) != 3 || os.Args[1] != "validate" {
        fmt.Fprintln(os.Stderr, "usage: crectl validate <manifest.json|directory>")
        os.Exit(2)
    }
    n, err := registry.ValidatePath(os.Args[2])
    if err != nil { fmt.Fprintln(os.Stderr, "REFUSED:", err); os.Exit(1) }
    fmt.Printf("CRE manifests syntactically valid: %d (offline metadata only; no runtime qualification)\n", n)
}
