# Installation

yang2sdk needs **Python 3.12 or newer**. It is published on PyPI as
[`yang2sdk`](https://pypi.org/project/yang2sdk/).

## What you need, and when

The package has two layers. The **generator** is the default install. The
**lab tools** talk to a device, so their dependencies live in an optional
extra, and installing the generator alone stays lightweight.

| You want to… | Install | Pulls in |
| --- | --- | --- |
| compile `.yang` files you already have | `yang2sdk` | `pyang`, `jinja2`, `pydantic`, `pydantic-xml`, `requests` |
| download modules from a device (`yang-downloader`) or validate a client against one (`sdk-verify`) | `yang2sdk[lab]` | adds `ncclient`, `lxml`, `python-dotenv` |

=== "uv (tool)"

    ```bash
    uv tool install 'yang2sdk[lab]'
    yang2sdk --version
    ```

=== "uv (project dependency)"

    ```bash
    uv add --dev 'yang2sdk[lab]'
    uv run yang2sdk --version
    ```

=== "pip"

    ```bash
    python -m pip install 'yang2sdk[lab]'
    yang2sdk --version
    ```

Three console scripts are installed:

| Command | Purpose | Needs `[lab]` |
| --- | --- | --- |
| `yang2sdk` | pick root modules and compile an SDK | no |
| `yang-downloader` | fetch every YANG module a device advertises over NETCONF | yes |
| `sdk-verify` | exercise a generated client against a lab device | yes |

`yang-downloader` and `sdk-verify` fail with an explicit message if the lab
extra is missing:

```text
ImportError: yang-downloader needs the lab extra: pip install 'yang2sdk[lab]' (or `uv sync --extra lab` for development)
```

## From a source checkout

```bash
git clone https://github.com/ConsortiumGARR/yang2sdk.git
cd yang2sdk
uv sync --locked --extra lab        # add --group dev for ruff/ty/pyrefly/pytest
uv run yang2sdk --help
```

When run from a checkout (or any working directory), the tools default to a
`temp/` workspace under the current directory:

```text
temp/
├── yang_modules/<device>/       # yang-downloader output (+ features.json, device.json)
├── netconf_clients/<device>/    # yang2sdk --protocol netconf output
├── restconf_clients/<device>/   # yang2sdk --protocol restconf output
├── verify/                      # sdk-verify snapshots and reports
└── model_gaps/<device>/         # --check-model-gaps work directory
```

Every writer creates its own directory on demand. `temp/` holds only
reproducible output: delete it and run the download and compile again to get
it back.

## What a generated client needs

A generated package declares only what its transport uses. It does **not**
depend on yang2sdk:

| Transport | Runtime dependencies of the generated package |
| --- | --- |
| RESTCONF | `pydantic>=2.12.5`, `requests>=2.32.5` |
| NETCONF | `pydantic>=2.12.5`, `pydantic-xml>=2.21.0`, `lxml>=4.9.0`, `ncclient>=0.7.0` |

See [The generated package](../guide/generated-package.md) for how to install
one into your own project.

## Configuration through `.env`

The lab tools read their target from environment variables, and load a `.env`
file from the current directory if one exists (`python-dotenv`). Never commit
it.

```bash title=".env"
DEVICE_IP=192.0.2.10          # lab address only
DEVICE_NAME=srl               # names the package and the temp/ subdirectory
DEVICE_VERSION=25.10.1        # OS release; becomes part of the package name
NETCONF_PORT=830              # optional, defaults to 830
RESTCONF_PORT=443             # sdk-verify only, defaults to 443
DEVICE_USER=admin
DEVICE_PASS=...               # or DEVICE_SSH_KEY / DEVICE_SSH_KEY_PASSPHRASE (NETCONF)
```

The generated clients read the same `DEVICE_USER` / `DEVICE_PASS` /
`DEVICE_SSH_KEY` names, but only when the caller passes no credentials. See
[Clients](../guide/clients.md#credentials).
