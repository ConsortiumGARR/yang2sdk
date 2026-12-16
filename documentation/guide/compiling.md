# Compiling an SDK

```bash
yang2sdk --protocol netconf|restconf [--device NAME] [--roots MODULES] [options]
```

`yang2sdk` handles four flags itself: `--protocol`, `--roots`, `--list-roots`
and `--version`. Everything else is forwarded unchanged to the compiler. The
compiler runs pyang **in-process** with yang2sdk's plugin and writes one
installable package.

## A typical compile

```bash
yang2sdk --protocol netconf \
  --roots srl_nokia-system,srl_nokia-interfaces \
  --device srl \
  --release 25.10.1 \
  --yang-dir temp/yang_modules/srl \
  --output-dir temp/netconf_clients/srl
```

```text
Generated NETCONF SDK in: temp/netconf_clients/srl/srl_25_10_1
```

Without `--protocol`, `yang2sdk` prints a short guide and exits with status 2,
so a script that forgot it cannot mistake that for a build.

## Defaults

| Option | Default |
| --- | --- |
| `--device` | `$DEVICE_NAME`; asked for at a terminal if still empty, otherwise an error |
| `--yang-dir` | `./temp/yang_modules/<device>` |
| `--output-dir` | `./temp/<protocol>_clients/<device>` |
| `--release` | see [Package naming](#package-naming) |
| `--package-version` | the release, normalised to PEP 440 |
| features | `<yang-dir>/features.json` if present, else pyang's default (all features on) |

A missing YANG directory is an error (exit 2). It is never created for you,
because an empty directory would hide a forgotten download.

## Package naming

The package is named `<device>_<release>`, with every character outside
`[A-Za-z0-9_]` replaced by `_`: device `srl`, release `25.10.1` →
`srl_25_10_1`.

The release is resolved in this order:

1. `--release` / `--device-version` on the command line, **even if empty**:
   `--release ""` means "no release", and nothing further is consulted;
2. `<yang-dir>/device.json`, when it names the same device (the downloader
   writes it);
3. `$DEVICE_VERSION`, **only** when the device is `$DEVICE_NAME`. The two
   variables describe one lab device, so the version is never stamped on a
   different device's package;
4. at a terminal, you are asked; otherwise it stays empty and the package
   becomes `<device>_0_0_0`.

The package **version** in `pyproject.toml` comes from `--package-version`,
else the release, normalised best-effort to PEP 440 (`23.4R1` → `23.4.1`,
`10.4-4` → `10.4.4`, empty → `0.0.0`).

!!! warning "Do not put the version in `--device`"
    `--device srl_25_10_1 --release 25.10.1` produces
    `srl_25_10_1_25_10_1`. Keep the device name short and pass the release
    separately.

## Feature sets, deviations and errors

| Option | Effect |
| --- | --- |
| `--feature mod:feat[,feat]` | enable extra features (repeatable). Adds to the device set, never narrows it. |
| `--features-file FILE` | use this feature file instead of `<yang-dir>/features.json` |
| `--no-device-features` | ignore `features.json` and compile with every feature on |
| `--deviation-module FILE` | apply a deviation module (RFC 7950 §7.20.3) through pyang; repeatable; recorded in the manifest |
| `--config-only` | drop every `config false` node from models and navigators |
| `--no-augment-closure` | compile only the named roots (see [Choosing roots](choosing-roots.md#the-augment-closure)) |
| `--ignore-error TAG` | downgrade one pyang error tag, e.g. `XPATH_SYNTAX_ERROR` (repeatable) |
| `--check-model-gaps FEATURES_JSON` | NETCONF only: after compiling, compare against a device-feature compile (see [Feature sets](feature-sets.md)) |

## When the compiler refuses

yang2sdk would rather write nothing than write a client that is wrong or
cannot be imported. Each refusal below exits non-zero **before** anything is
written.

**YANG errors.** If pyang reports an error that you did not downgrade with
`--ignore-error`, no client is written:

```text
Error: refusing to generate: 1 YANG error(s) (PATTERN_ERROR). No client written. Fix the model, or pass --ignore-error <TAG> for the errors you accept.
```

The check applies pyang's own filters. Warnings, and errors in modules pulled
in only by `import`, do not count unless pyang itself would fail on them.

**Patterns Python cannot compile.** A YANG `pattern` is an XML Schema regular
expression. yang2sdk translates common `\p{…}` classes (`\p{L}`, `\p{N}`,
`\p{Lu}`, `\p{Ll}`, `\p{Nd}`, `\p{C}`, `\p{P}` and their negations), anchors the
pattern, and compiles it with Python's `re`. A pattern that still does not
compile (for example `\p{IsBasicLatin}`) is refused at build time with its file
and line. Otherwise the error would only surface when someone assigns a value.
Replace such patterns with a deviation module.

**Stale output.** `--output-dir` is a container for **one** package. If it
already holds a different package (another release, say) or a leftover flat
layout from an old yang2sdk, the compile stops and lists what is in the way.
Nothing is deleted automatically.

**Unimportable output.** After writing, every generated `.py` file is compiled.
The aggregate `data_models/__init__.py` is also checked for annotations that
would fail at import time. Any failure aborts the run with a `SyntaxError`
naming the file and line.

## Reproducible builds

Two compiles of the same YANG produce byte-identical output. No timestamp is
written unless `SOURCE_DATE_EPOCH` is set, in which case the manifest records
`created_utc`.

## Programmatic use

The CLI is a thin layer over one function:

```python
from yang2sdk.cli.compiler import compile_in_process

compile_in_process(
    format_type="netconf",
    yang_modules=["temp/yang_modules/srl/srl_nokia-system@2025-10-31.yang"],
    device="srl",
    device_version="25.10.1",
    yang_dir="temp/yang_modules/srl",
    output_dir="temp/netconf_clients/srl",
)
```

It does **not** expand the augment closure or read `features.json`. Those
steps belong to `run_compiler`. Use
`yang2sdk.cli.compiler.expand_augment_closure` and
`yang2sdk.cli.compiler.resolve_features` if you need them.

!!! note
    pyang registers its command-line options globally, so a second in-process
    compile in the same interpreter can fail. Run separate compiles in
    separate processes.
