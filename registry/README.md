# Capability declarations (static, not a runtime registry service)

`cre.capability/v1` describes a candidate with exact Git producer sources. Do not infer this repo's implementation, deployment, authorization, entitlement, effect or instrumentation connectivity from a declaration.

Required keys: `schema,id,workstream,product,kind,interface,availability,qualification,classification,description,scope,sources,evidence`. Every source needs exact `repository`, 40-character lowercase Git `commit` and optional positive `pull_request`. Every evidence reference has a bounded public HTTPS GitHub `url` and `claim`. Unknown JSON fields or trailing documents fail closed.

v1 permits only `availability=not-connected`, `qualification=candidate|external-synthetic`, and `classification=public-synthetic`. External synthetic declarations need public source-linked evidence, but links are not cryptographic or independent verification. Connected claims are intentionally rejected until a separate signed/verified admission mechanism is implemented. No private Git paths or evidence are acceptable in public manifest files.

```bash
go run ./cmd/crectl validate registry/capabilities
```

Registry modules are not execution plugins and do not authorize a GDB, QMP, filesystem, network or process mutation. See [architecture](../docs/ARCHITECTURE.md).
