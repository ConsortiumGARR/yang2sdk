# Choosing root modules

A device ships hundreds of modules, but you compile only a few **roots**.
pyang loads everything those roots import from the search directory on its
own. The roots decide which top-level nodes and RPCs your client exposes.

## The picker

Run `yang2sdk` without `--roots` (and without naming `.yang` files) and it
proposes candidates:

```bash
yang2sdk --protocol netconf --device notconf --list-roots
```

```text
yang modules in temp/yang_modules/notconf  (67 modules)

Suggested roots -- 22 module(s) that declare top-level data or operations  (45 other modules are reached through them)
    1  ietf-factory-default                         [1 rpc] factory-reset
    2  ietf-interfaces                              interfaces, interfaces-state
    3  ietf-keystore                                keystore
    ...
   20  ietf-netconf-acm                             nacm
   21  ietf-netconf-monitoring                      netconf-state
   22  ietf-yang-library                            yang-library, modules-state
```

How candidates are chosen:

- **A module is suggested when it declares top-level data nodes or top-level
  `rpc`/`action` statements.** The picker validates every module in one pyang
  context to find out. "Nothing imports it" would be the wrong test: it
  rejects shared modules that are perfectly good roots (on SR Linux,
  `srl_nokia-system` is imported by dozens of other modules).
- **Modules that only declare RPCs are kept.** A module whose whole surface is
  operations is still part of the device's API.
- **Protocol plumbing is never suggested:** an `ietf-netconf*` module with no
  data of its own (`get-config`, `edit-config`, `get-data`, …) is an operation
  the client itself performs.
- **Infrastructure modules are listed last**, not hidden:
  `ietf-yang-library`, `ietf-netconf-monitoring`, `ietf-netconf-acm`,
  `ietf-datastores`, `ietf-inet-types` and similar, plus any `*-deviations`
  module.

## Answering the prompt

At a terminal, the list is followed by a prompt:

| Input | Effect |
| --- | --- |
| ++enter++ (empty) | accept every suggestion |
| `1,3-5` | pick by number and range |
| `all`, `a`, `*` | every suggestion |
| a word | treated as a substring filter over module names; the list narrows and you are asked again |
| `q`, `quit`, `n`, `no` | abort (exit 2) |

When stdin is **not** a terminal, the picker prints the list to stderr and
exits with status 2 instead of blocking. In scripts and CI, always pass
`--roots`.

## Naming roots yourself

```bash
yang2sdk --protocol netconf --device srl --roots srl_nokia-system,srl_nokia-interfaces
```

`--roots` takes **module names**, not paths, and resolves each to a file in the
YANG directory. An unknown name stops with exit 2 and points you at
`--list-roots`. You can also name files positionally, which skips the picker:

```bash
yang2sdk --protocol netconf --device srl temp/yang_modules/srl/srl_nokia-system@2025-10-31.yang
```

## The augment closure

RFC 7950 §7.17 lets one module add nodes into another's tree with `augment`.
pyang expands an augment only when the **augmenting** module is also among the
modules it is asked to compile. Name `ietf-interfaces` alone and the generated
`Interface` model has no `ipv4` container, while the device answers with one.
The strict models would then reject that perfectly valid reply.

So after you choose roots, the compiler adds every module that augments them,
transitively, from the YANG directory:

```text
augment closure: 2 root(s) -> 95 module(s) (+93 pulled in by augment)
```

That line is from the SR Linux compile used in CI
(`srl_nokia-system,srl_nokia-interfaces`). Only the `augment` edge is followed.
Modules reached through `import` or `uses` resolve from the search path without
being promoted to roots.

To compile exactly what you named, pass `--no-augment-closure`. The result is a
base-only model that will reject augmented nodes the device returns.

### Inspecting the closure

The resolver is also available as a module:

```bash
python -m yang2sdk.cli.closure srl_nokia-system srl_nokia-interfaces \
  --yang-dir temp/yang_modules/srl --format modules
```

`--yang-dir` is repeatable (the first directory wins). `--format files` (the
default) prints paths. This command follows both `augment` and cross-module
`uses "prefix:grouping"` edges. Some vendor trees reach almost all of their
data through `uses`, so the extra edge shows the whole dependency set.
