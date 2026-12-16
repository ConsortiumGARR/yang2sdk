# Architecture

yang2sdk is a [pyang](https://github.com/mbj4668/pyang) output plugin with a
CLI around it. The compile has three stages: pyang builds and validates the
YANG AST, an intermediate representation (IR) is built from it, and Jinja
templates render the IR.

```mermaid
flowchart TB
    subgraph CLI["yang2sdk.cli"]
      M[main.py<br/>--protocol, --roots, picker] --> R[rootpicker.py]
      M --> CMP[compiler.py<br/>run_compiler]
      CMP --> CL[closure.py<br/>augment closure]
      CMP --> F[features.py<br/>features.json → --features]
      CMP --> DI[device_info.py<br/>device.json]
    end
    CMP -- "in-process pyang -f netconf|restconf" --> PY[pyang<br/>parse · validate · expand]
    PY --> P["plugin/src/core.py<br/>Yang2Netconf / Yang2Restconf.emit()"]
    P --> IR["plugin/src/ir.py<br/>IRBuilder → IRModule"]
    IR --> J["templates/{netconf,restconf}/*.jinja"]
    J --> OUT["&lt;pkg&gt;/src/&lt;pkg&gt;/…"]
    P --> V["_validate_generated()<br/>compile every .py"]
    L[layout.py] -.-> P
    L -.-> SV[sdk_verify.py]
```

## Source map

| Path | Role |
| --- | --- |
| `cli/main.py` | `yang2sdk` entry point: `--protocol`, `--roots`, `--list-roots`, prompts for device/release, forwards the rest |
| `cli/compiler.py` | argument parsing, release resolution, feature resolution, augment closure, in-process pyang run |
| `cli/rootpicker.py` | candidate root detection (one batched pyang context) and the interactive prompt |
| `cli/closure.py` | regex-based module index; transitive `augment` (and optionally `uses`) closure |
| `cli/features.py` | `<hello>` capability → feature map → pyang `--features` arguments |
| `cli/device_info.py` | `device.json` read and write; TTY prompt helper |
| `cli/downloader.py` | `yang-downloader` |
| `cli/sdk_verify.py` | `sdk-verify` |
| `cli/model_gaps.py` | default-vs-device feature compile diff |
| `cli/canonicalize_ast.py` | AST normaliser for diffing generated code |
| `layout.py` | the on-disk layout of a generated project, shared by emitter and readers |
| `plugin/src/core.py` | pyang plugins, error gating, rendering, packaging files, output validation |
| `plugin/src/ir.py` | IR dataclasses and `IRBuilder` |
| `plugin/src/templates/` | one template set per transport |

## The IR

`IRBuilder(ctx, module, config_only, target_format)` walks one pyang module
and produces an `IRModule`:

| IR class | Represents |
| --- | --- |
| `IRModule` | module name, namespace, revision, prefix map, module→namespace map, instance-identifier leaf paths |
| `IRModel` / `IRField` | a Pydantic class and its fields, with the annotation and `Field(...)`/`element(...)` expression |
| `IREnum` / `IREnumValue` | `str` enums for enumerations with more than three values |
| `IRNavNode` / `IRNavProperty` | navigator classes and their child properties, with keys and URI segments |
| `IRParentProperty` | entries of the aggregate `Data` / `Operations` roots |

The build order matters. Class names are resolved for the whole module first,
by an iterative collision resolver that prepends parent names until every name
is unique. Groupings, top-level containers and lists, the module's aggregate
model, RPCs, notifications and nested actions follow. Navigators come last.
A final pass (`_alias_shadowed_names`) rewrites any annotation that would read
a name an earlier field in the same class body has already rebound. Generated
modules do not use `from __future__ import annotations`, so this matters at
import time.

## Templates

Each transport has the same file set:

| Template | Output |
| --- | --- |
| `__init__.py.jinja` | exports the client class |
| `session_manager.py.jinja` | the client: transport, auth, capability handling, logging |
| `data_models/models.py.jinja` | one per YANG module |
| `data_models/_base.py.jinja` | base model classes and serialisers |
| `data_models/__init__.py.jinja` | aggregate `Data` / `Operations` models |
| `data_navigators/navigators.py.jinja` | one per YANG module with navigable nodes |
| `data_navigators/_base.py.jinja` | `Node`, `ItemNode`, `ListNode`, retrieve/filter/depth helpers |
| `data_navigators/__init__.py.jinja` | `Data` / `Operations` roots |

The NETCONF templates also receive two compile-time literals: the module →
namespace map of every module pyang loaded, and the data paths of every
`instance-identifier` leaf. These let the client bind prefixes and build
`<config>` documents without relying on what the device advertises.

## Lazy model building

Every model is declared with `defer_build=True`. Building a Pydantic schema
is expensive, and a large vendor tree has well over a thousand classes. The
NETCONF base builds **only** the classes a given reply or write actually
reaches: the target model plus its direct children, recursively along the
elements present. A small read on a large tree therefore stays fast.
`rebuild_model_and_dependencies()` still exists for an explicit whole-graph
build. Only the model-gap introspection uses it.
