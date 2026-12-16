# The generated package

A compile produces one **self-contained Python project** inside
`--output-dir`. The output does not depend on yang2sdk at runtime, contains
no credentials or addresses, and installs with any PEP 517 front end.

## Layout

```text
temp/netconf_clients/notconf-ietf/            # --output-dir: a container for ONE project
└── notconf_ietf_0_0_0/                        # the project  (uv add <this>)
    ├── pyproject.toml
    ├── README.md
    ├── MANIFEST.yang-revisions.json
    └── src/notconf_ietf_0_0_0/                # the package  (import notconf_ietf_0_0_0)
        ├── __init__.py                        # exports NetconfClient / RestconfClient
        ├── session_manager.py                 # transport only
        ├── py.typed                           # PEP 561 marker
        ├── data_models/
        │   ├── __init__.py                    # aggregate Data / Operations models
        │   ├── _base.py                       # shared base classes and helpers
        │   └── ietf_system.py ...             # one module per compiled YANG module
        └── data_navigators/
            ├── __init__.py                    # Data / Operations roots
            ├── _base.py
            └── ietf_system.py ...
```

Each YANG module becomes one Python module, with `-` replaced by `_`
(`ietf-system` → `ietf_system`). A navigator module is written only for YANG
modules that declare containers, lists or RPCs.

The `src/` layout is deliberate. It makes the wheel contain
`notconf_ietf_0_0_0/…` rather than bare `data_models/` packages, which would
collide in `site-packages` with every other generated client.

## `pyproject.toml`

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "srl_25_10_1"
version = "25.10.1"
description = "Generated NETCONF SDK for srl 25.10.1."
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.12.5",
    "pydantic-xml>=2.21.0",
    "lxml>=4.9.0",
    "ncclient>=0.7.0",
]

[tool.hatch.build.targets.wheel]
packages = ["src/srl_25_10_1"]
```

A RESTCONF package depends on `pydantic` and `requests` only.

## `MANIFEST.yang-revisions.json`

This file records where the package came from: every compiled module with its
revision and namespace, the deviations applied, the effective feature set, and
where that set came from (`device`, `manual`, `device+manual` or `none`).

```json
{
  "package_name": "notconf_ietf_0_0_0",
  "package_version": "0.0.0",
  "device": "notconf-ietf",
  "device_version": "0.0.0",
  "protocol": "netconf",
  "generator_version": "2026.12.15",
  "modules": [
    {"name": "ietf-interfaces", "revision": "2018-02-20",
     "namespace": "urn:ietf:params:xml:ns:yang:ietf-interfaces"},
    ...
  ],
  "deviations": [],
  "features": ["ietf-netconf:candidate", "ietf-netconf:validate", ...],
  "features_source": "device",
  "created_utc": ""
}
```

The generated `README.md` presents the same information as Markdown tables,
plus install and usage lines.

## Installing it

From your automation project:

```bash
uv add path/to/temp/netconf_clients/srl/srl_25_10_1            # copy into the venv
uv add --editable path/to/temp/netconf_clients/srl/srl_25_10_1 # follow recompiles
```

Point at the **project** directory (the one with `pyproject.toml`), not at the
container or at `src/`. `pip install <project dir>`, `uv build` and publishing
to a package index work the same way.

!!! tip "One package per device and release"
    The package name has no transport in it, so the NETCONF and RESTCONF
    clients for the same device and release are **both** called
    `srl_25_10_1`. Install one of them per environment, or compile the second
    with a different `--device`.

## Recompiling

Recompiling into the same `--output-dir` with the **same** package name
replaces `data_models/` and `data_navigators/` completely. A module that
disappeared from your roots therefore cannot linger in the wheel. A
**different** package name in the same container is refused (see
[When the compiler refuses](compiling.md#when-the-compiler-refuses)).

## Scaling to many devices

Each device and release gets its own package, so automation that spans several
platforms can depend on all of them at once and put a thin adapter layer on
top:

```text
automation/
├── hal/                       # your vendor-neutral interfaces
├── hal/adapters/srl_25_10_1/  # implementation on the generated client
└── pyproject.toml             # depends on srl_25_10_1, ...
```

yang2sdk itself stays vendor-agnostic. A device quirk belongs in your adapter,
not in the generator.
