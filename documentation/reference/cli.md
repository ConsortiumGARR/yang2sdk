# CLI reference

## `yang2sdk`

```text
yang2sdk [--version] [--protocol {netconf,restconf}] [--roots MODULES] [--list-roots]
         [compiler options] [FILE.yang ...]
```

### Front-end options

| Option | Description |
| --- | --- |
| `--protocol {netconf,restconf}` | Transport to generate. Required: without it the command prints a guide and exits 2. |
| `--roots MODULES` | Comma-separated module **names** to compile. Skips the picker. Unknown names exit 2. |
| `--list-roots` | Print the candidate root modules and exit without compiling. |
| `--version` | Print the installed version. |
| `FILE.yang ...` | Root files named positionally. Skips the picker. |

With neither `--roots` nor files, the [root picker](../guide/choosing-roots.md)
runs. At a terminal it prompts. Without one it prints the candidates and exits 2.

!!! note
    `yang2sdk --help` shows only the front-end options above. The compiler
    options below are forwarded unchanged and are listed only here.

### Compiler options

| Option | Default | Description |
| --- | --- | --- |
| `--device NAME` | `$DEVICE_NAME` | Device name. Used for the package name and the default directories. Asked for at a terminal if missing. |
| `--yang-dir DIR` | `temp/yang_modules/<device>` | YANG search directory. Must exist. |
| `--output-dir DIR` | `temp/<protocol>_clients/<device>` | Container for the generated project. |
| `--release VER`, `--device-version VER` | see [naming](../guide/compiling.md#package-naming) | OS release for the package name and manifest. `""` means none. |
| `--package-version VER` | the release | PEP 440 version written to `pyproject.toml`. |
| `--config-only` | off | Leave out `config false` nodes. |
| `--deviation-module FILE` | | Apply a deviation module (repeatable). |
| `--feature MOD:FEAT[,FEAT]` | | Enable extra features (repeatable, additive only). |
| `--features-file FILE` | `<yang-dir>/features.json` if present | Device feature set. |
| `--no-device-features` | | Ignore `features.json`. |
| `--no-augment-closure` | | Do not add modules that augment the roots. |
| `--ignore-error TAG` | | Downgrade a pyang error tag (repeatable). |
| `--check-model-gaps FILE` | | NETCONF only: compare the default and device-feature compiles after building. |

### Exit status

| Status | Meaning |
| --- | --- |
| `0` | generated (or `--list-roots` printed) |
| `1` | pyang/YANG error, untranslatable pattern, stale output, unimportable output, or model gaps found |
| `2` | usage error: no `--protocol`, unknown root, missing YANG directory, picker aborted or no TTY |

## `yang-downloader`

```text
yang-downloader
```

No options. Configured through `DEVICE_IP`, `DEVICE_NAME`, `DEVICE_VERSION`,
`NETCONF_PORT`, `DEVICE_USER`, and `DEVICE_PASS` or `DEVICE_SSH_KEY` /
`DEVICE_SSH_KEY_PASSPHRASE`, read from the environment or `.env`. Missing
values are asked for at a terminal. Writes to `temp/yang_modules/<DEVICE_NAME>/`.
Logging: `YANG_DOWNLOADER_DEBUG=1`, `YANG_DOWNLOADER_LOG_FILE=<path>`. See
[Downloading](../guide/downloading.md).

| Status | Meaning |
| --- | --- |
| `0` | all modules saved |
| `1` | some module failed, or the session failed |
| `2` | configuration error |

## `sdk-verify`

```text
sdk-verify [--device D] [--protocol {restconf,netconf,both}] [--client-dir DIR]
           [--tiers read,rpc,crud] [--depth N] [--max-depth N]
           [--username U] [--password P] [--ssh-key K] [--ssh-key-passphrase S]
           [--write] [--allow-running-writes] [--allow-restconf-writes]
           [--rpc-allowlist A,B] [--containers /x,/y] [--snapshot FILE]
           [--verify-tls | --no-verify-tls] [--restconf-scheme {https,http}]
           [--json-out FILE] [--debug]
```

Target from `DEVICE_IP`, `NETCONF_PORT` (830) or `RESTCONF_PORT` (443). Every
option is described in [Verifying](../guide/verifying.md#options). Exit `0`
when at least one check passed and none failed. Exit `1` on any failure, or
when every row was a skip.

## Module entry points

These helpers have no console script. Run them with `python -m`:

| Command | Purpose |
| --- | --- |
| `python -m yang2sdk.cli.closure ROOT... --yang-dir DIR [--format files\|modules]` | Print the augment and `uses` closure of root modules. |
| `python -m yang2sdk.cli.model_gaps FILE.yang... --yang-dir DIR --features-file F [--device D] [--json OUT] [--keep-work] [--work-dir DIR] [--config-only] [--ignore-error TAG] [--max-list N] [--max-depth N] [--max-paths N] [--timeout S]` | Feature-set [gap report](../guide/feature-sets.md#checking-for-gaps). Exit 0/1/2. |
| `python -m yang2sdk.cli.canonicalize_ast FILE.py [-o OUT] [--format ast\|source] [--ignore-docstrings] [--keep-order]` | Normalise a generated Python file (definitions sorted, docstrings optionally removed) so two compiles can be diffed. |

## Environment variables

| Variable | Read by |
| --- | --- |
| `DEVICE_NAME` | `yang2sdk` (`--device`), `yang-downloader`, `sdk-verify` (`--device`) |
| `DEVICE_VERSION` | `yang2sdk` (only when the device is `$DEVICE_NAME`), `yang-downloader` |
| `DEVICE_IP` | `yang-downloader`, `sdk-verify` |
| `NETCONF_PORT`, `RESTCONF_PORT` | `yang-downloader` (NETCONF), `sdk-verify` |
| `DEVICE_USER`, `DEVICE_PASS` | lab tools and both generated clients |
| `DEVICE_SSH_KEY`, `DEVICE_SSH_KEY_PASSPHRASE` | `yang-downloader`, `sdk-verify`, generated NETCONF client |
| `SOURCE_DATE_EPOCH` | `yang2sdk`: records `created_utc` in the manifest |
| `YANG_DOWNLOADER_DEBUG`, `YANG_DOWNLOADER_LOG_FILE` | `yang-downloader` |
