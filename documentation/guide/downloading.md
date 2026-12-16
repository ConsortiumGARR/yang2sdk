# Downloading YANG modules

`yang-downloader` connects to a device over NETCONF and saves every YANG module
it advertises. Use it whenever you can: it captures the modules and the
feature set of the exact release you are automating, not those of a vendor's
public repository.

!!! danger "Lab devices only"
    The downloader connects with host-key verification **disabled**
    (`hostkey_verify=False`) and logs a warning saying so. Point it only at
    lab equipment.

## Running it

```bash
yang-downloader
```

It takes no command-line flags. The target comes from the environment (a
`.env` file in the working directory is loaded first):

| Variable | Required | Meaning |
| --- | --- | --- |
| `DEVICE_IP` | yes | address of the lab device |
| `DEVICE_NAME` | yes | short device name; becomes the output directory and later the package name |
| `DEVICE_VERSION` | no | OS release, recorded in `device.json` (empty means unknown) |
| `NETCONF_PORT` | no | defaults to `830`; must be an integer |
| `DEVICE_USER` | yes | NETCONF username |
| `DEVICE_PASS` | one of | password |
| `DEVICE_SSH_KEY` | one of | private key, or its OpenSSH `<key>-cert.pub` certificate |
| `DEVICE_SSH_KEY_PASSPHRASE` | no | passphrase for an encrypted key |

At a terminal, missing values are **asked for** (the password with `getpass`,
so it is not echoed). Without a terminal, a missing `DEVICE_IP`, `DEVICE_NAME`
or `DEVICE_USER` is a configuration error and the tool exits with status 2.
CI therefore never hangs waiting for input.

If both `DEVICE_PASS` and `DEVICE_SSH_KEY` are set, the key is used and a
warning is logged.

## What it does

1. Reads `/netconf-state/schemas` (RFC 6022) with a subtree-filtered `<get>`.
2. Keeps **only the newest revision** of each module when a device advertises
   several. Revision dates are compared as dates, not strings.
3. Calls `<get-schema>` for each module and writes `<module>@<revision>.yang`
   (or `<module>.yang` when the device reports no revision).
4. Parses every fetched module with pyang's own parser and fetches **included
   submodules** that the schema list omitted. This repeats until nothing new
   turns up.
5. Records the device's advertised features from the `<hello>` capabilities in
   `features.json`.
6. Writes `device.json` with the device name and release.

```text
temp/yang_modules/<DEVICE_NAME>/
├── ietf-interfaces@2018-02-20.yang
├── ...
├── features.json
└── device.json
```

### `features.json`

Each module capability of the form
`<namespace>?module=<name>&revision=<rev>&features=<f1,f2>` becomes one entry:

```json
{
  "format": "yang2sdk-features-v1",
  "source": "netconf-hello",
  "modules": {
    "ietf-netconf": ["candidate", "confirmed-commit", "rollback-on-error", "validate", "writable-running"]
  }
}
```

A module that advertises **no** `features=` parameter is left out, not
recorded as an empty list. pyang treats a listed module as a whitelist, so an
empty entry would disable every feature of that module. A bare `features=`
(present but empty) does mean "no features" and is kept as `[]`. See
[Feature sets](feature-sets.md) for how the compiler uses this file.

### `device.json`

```json
{
  "format": 1,
  "device": "srl",
  "release": "25.10.1"
}
```

The compiler reads it to name the package when you compile for the same
device name (see [Package naming](compiling.md#package-naming)).

## Exit status

| Status | Meaning |
| --- | --- |
| `0` | every advertised module was saved |
| `1` | at least one module or submodule could not be fetched, or the session failed |
| `2` | configuration error (missing variable, bad port, ambiguous credentials) |

## Logging

The downloader logs to stderr at INFO. Set `YANG_DOWNLOADER_DEBUG=1` for DEBUG,
or `YANG_DOWNLOADER_LOG_FILE=<path>` to also write a rotating log file (5 MB ×
3). Importing the module never creates a file.

## Without a device

You do not need the downloader to use yang2sdk. Any directory of `.yang` files
works. Pass it with `--yang-dir`:

```bash
yang2sdk --protocol netconf --device mydev --yang-dir ./models --roots ietf-interfaces
```

Without a `features.json`, pyang compiles with every feature enabled. Without
a `device.json`, the package is named `<device>_0_0_0` unless you pass
`--release`.
