# Quickstart

This walkthrough goes from nothing to a working, installed NETCONF client in
five steps. It uses the free [notconf](https://github.com/notconf/notconf)
simulator. Every command and every output below comes from a real run against
the `notconf-ietf` image.

!!! note "Prerequisites"
    Docker, `uv`, and yang2sdk with the lab extra
    ([Installation](installation.md)).

## 1. Start a simulator

```bash
docker run -d --rm --name notconf-ietf \
  -p 1830:830 -p 1080:80 \
  ghcr.io/notconf/notconf-ietf:latest
```

notconf serves NETCONF on 830 and RESTCONF (plain HTTP) on 80 inside the
container. Its built-in account is `admin` / `admin`.

## 2. Download the device's YANG modules

```bash
DEVICE_IP=127.0.0.1 NETCONF_PORT=1830 \
DEVICE_NAME=notconf-ietf DEVICE_VERSION="" \
DEVICE_USER=admin DEVICE_PASS=admin \
yang-downloader
```

```text
[*] Found 136 schemas on node. Advertised features for 2 module(s). Commencing extraction...
[*] 68 module(s) advertise multiple revisions; keeping only the newest, which is the one the device encodes data with (RFC 6022 Sec 3.1.2).
[+] Saved: temp/yang_modules/notconf-ietf/ietf-system@2014-08-06.yang
...
[*] Extraction finished: 68 saved, 0 failed
```

Besides the `.yang` files, the downloader writes two small JSON files that
later steps read automatically:

- `features.json`: the per-module feature list the device advertised in its
  `<hello>`;
- `device.json`: the device name and release, so the compiler can name the
  package without being told again.

## 3. Pick the roots and compile

Ask which modules are worth compiling:

```bash
yang2sdk --protocol netconf --device notconf-ietf --list-roots
```

The picker lists modules that declare top-level data nodes or RPCs. Every
other module is reached through those roots. Then compile two of them:

```bash
yang2sdk --protocol netconf --device notconf-ietf --release "" \
  --roots ietf-system,ietf-interfaces
```

```text
augment closure: 2 root(s) -> 4 module(s) (+2 pulled in by augment)
Generated NETCONF SDK in: temp/netconf_clients/notconf-ietf/notconf_ietf_0_0_0
```

The two modules that augment your roots (here `ietf-ip` and
`ietf-network-instance`, both augmenting `ietf-interfaces`) are pulled in
automatically. Without them the strict
models would reject the device's real replies.

!!! tip "Interactive mode"
    Leave out `--roots` at a terminal and `yang2sdk` shows the candidates
    and asks. Press ++enter++ to accept all suggestions, or type numbers
    (`1,3-5`) or a filter word. See [Choosing roots](../guide/choosing-roots.md).

## 4. Install the client into your project

The output is a normal Python project with its own `pyproject.toml`:

```bash
uv init --bare my-automation && cd my-automation
uv add ../temp/netconf_clients/notconf-ietf/notconf_ietf_0_0_0
```

## 5. Use it

```python title="demo.py"
from notconf_ietf_0_0_0 import NetconfClient

# The simulator generates a random host key, so verification is disabled
# explicitly. Never do this against real equipment.
with NetconfClient(
    management_ip="127.0.0.1",
    port=1830,
    username="admin",
    password="admin",
    verify=False,
) as client:
    print(
        "candidate:",
        client.has_candidate,
        "nmda:",
        client.has_nmda,
        "validate:",
        client.has_validate,
        "default target:",
        client.default_target,
    )

    system = client.data.ietf_system_system
    print(system.instance_identifier())

    ok = system.update({"hostname": "docs-demo", "location": "lab"})
    print(
        "edit ok:",
        ok,
        "validate:",
        client.validate(source="candidate"),
        "commit:",
        client.commit(),
    )

    after = system.retrieve(content="config", depth=3)
    print("after:", after.model_dump(content="config", exclude_none=True))
    print(sorted(n for n in dir(client.operations) if not n.startswith("_")))
```

```text
candidate: True nmda: False validate: True default target: candidate
/ietf-system:system
edit ok: True validate: True commit: True
after: {'hostname': 'docs-demo', 'location': 'lab'}
['ietf_system_set_current_datetime', 'ietf_system_system_restart', 'ietf_system_system_shutdown', 'instance_identifier']
```

What happened:

1. `with NetconfClient(...)` connected, discovered capabilities, and took a
   `<lock>` on the default target (`candidate`).
2. `update()` validated the dict against the generated `System` model, then
   sent an `<edit-config>` with `operation="merge"` to the candidate.
3. `validate()` and `commit()` were explicit, because the client never
   commits on its own (`auto_commit=False`).
4. Leaving the block released the lock and closed the session. Had an
   exception escaped, the candidate would have been discarded first.

## Optional: validate the whole client

`sdk-verify` walks every navigator at bounded depth and serialises every RPC
input without sending it:

```bash
DEVICE_IP=127.0.0.1 NETCONF_PORT=1830 DEVICE_USER=admin DEVICE_PASS=admin \
sdk-verify --device notconf-ietf --protocol netconf --tiers read,rpc --no-verify-tls
```

```text
[netconf] walking data tree (depth=2)
[netconf] round-tripping rpc schemas

[netconf] 12 pass, 0 fail, 12 skip

[OK] 12 endpoint check(s) passed
```

## Clean up

```bash
docker stop notconf-ietf
```

Next: read [Compiling](../guide/compiling.md) for every option of the
compiler, or [Navigators](../guide/navigators.md) for the full client surface.
