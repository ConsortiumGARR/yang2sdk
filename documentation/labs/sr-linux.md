# Nokia SR Linux lab

[Nokia SR Linux](https://learn.srlinux.dev/) is available as a free container
image. It ships a full commercial YANG tree, with hundreds of modules, a deep
augment closure, and `identityref` leaves throughout. That makes it the
reference target for exercising yang2sdk on a real vendor model. yang2sdk's own
CI deploys it with [containerlab](https://containerlab.dev/) and runs the
whole pipeline against it.

## Topology

The repository has a single-node lab in `tests/srl/`:

```yaml title="tests/srl/srl.clab.yml"
name: yang2sdk-srl
topology:
  nodes:
    srl1:
      kind: nokia_srlinux
      image: ghcr.io/nokia/srlinux:25.10.1
      type: ixr-d2l
      ports:
        - 127.0.0.1:1830:830
      startup-config: srl-startup.cli
```

containerlab already enables the NETCONF server on port 830. The startup
config adds only a least-privilege authorization role, because SR Linux
disables every NETCONF operation until a role allows it:

```text title="tests/srl/srl-startup.cli"
set / system aaa authorization role yang2sdk-test services [ netconf ]
set / system aaa authorization role yang2sdk-test netconf allowed-operations [ get get-config get-data get-schema edit-config edit-data commit discard-changes lock unlock validate close-session ]
```

SR Linux needs about 2 vCPU and 4 GB of RAM. Its datapath requires a CPU with
SSSE3.

## End to end

```bash
# 1. deploy (containerlab needs root for the privileged node)
sudo -E containerlab deploy -t tests/srl/srl.clab.yml

# 2. wait until the node completes a NETCONF <hello> (can take minutes)
uv run python -m tests.srl.lab

# 3. download its modules and feature set
set -a; source tests/srl/.env.srl.example; set +a
uv run yang-downloader            # -> temp/yang_modules/srl/ (~400 modules + features.json)

# 4. compile the two roots the CI job uses
uv run yang2sdk --protocol netconf \
  --roots srl_nokia-system,srl_nokia-interfaces \
  --device srl --release 25.10.1 \
  --yang-dir temp/yang_modules/srl \
  --output-dir temp/netconf_clients/srl
# -> temp/netconf_clients/srl/srl_25_10_1/

# 5. validate the whole client, including a proven-restore CRUD pass
uv run sdk-verify --device srl --protocol netconf \
  --tiers read,rpc,crud --write --allow-running-writes --no-verify-tls \
  --json-out temp/verify/srl-netconf-report.json

# 6. tear down
sudo -E containerlab destroy -t tests/srl/srl.clab.yml
```

`tests/srl/.env.srl.example` holds containerlab's published defaults
(`DEVICE_NAME=srl`, `DEVICE_IP=127.0.0.1`, `NETCONF_PORT=1830`, user `admin`).
These are documented lab credentials, not secrets.

## What the compile produces

The two roots expand into a 95-module client, because 93 SR Linux modules
augment `/system` or `/interface`. The device feature set enables 287 features.
Top-level navigators:

```python
from srl_25_10_1 import NetconfClient

client.data.srl_nokia_system_system  # System_1Node
client.data.srl_nokia_interfaces_interface  # InterfaceItem_1ListNode
client.data.srl_nokia_acl_acl  # pulled in by augment
client.data.srl_nokia_qos_qos  # pulled in by augment
```

Addressing nodes, with no device contact needed:

```python
>>> sysnav = client.data.srl_nokia_system_system
>>> sysnav.name.instance_identifier()
'/srl_nokia-system:system/srl_nokia-system-name:name'
>>> client.data.srl_nokia_interfaces_interface("ethernet-1/1").instance_identifier()
"/srl_nokia-interfaces:interface[name='ethernet-1/1']"
```

Reading and changing the host name. This shows the API shape only. The
write path the repository's tests prove on SR Linux is a keyed interface
subtree (`tests/test_srl_netconf.py::test_throwaway_interface_crud`):

```python
with NetconfClient(
    management_ip="127.0.0.1",
    port=1830,
    username="admin",
    password="NokiaSrl1!",
    verify=False,
) as client:  # lab container
    name = client.data.srl_nokia_system_system.name
    print(name.retrieve(content="config", depth="unbounded"))
    name.update({"host-name": "leaf1"})
    client.validate(source="candidate")
    client.commit()
```

## Device behaviour worth knowing

These are properties of SR Linux 25.10.1 as observed by yang2sdk's tests. They
are not generator behaviour, and the generic code path does not work around
them.

- **No NMDA.** The node ships the `ietf-netconf-nmda` module but does **not**
  advertise the `:nmda:1.0` capability. Since the client matches exact
  capability URIs, `has_nmda` is `False`. The client then uses legacy
  `<get>`/`<get-config>`/`<edit-config>` and enforces depth with subtree
  filters. Matching on the module name instead would send every read to a
  `<get-data>` the device rejects.
- **Finite-depth reads can come back empty.** RFC 6241 §6.2.5 makes the sibling
  nodes of a subtree filter a union. SR Linux returns nothing for a container
  when any node named in the filter is unset. Since `depth` is enforced here by
  naming the wanted children, a finite-depth read of a configured node can return
  `None` or `[]`. Pass `depth="unbounded"` on a narrow navigator: it sends that
  node alone, which the device answers in full.
- **Augmented namespaces.** Nodes such as `/system/name`, `/system/aaa` and
  `/system/ssh-server` are defined by augmenting modules and travel in those
  modules' namespaces. The generated models declare exactly that.
- **`identityref` round-trips.** yang2sdk writes identityref values in the
  RFC 7951 `module:identity` form, or bare when the identity is in the leaf's
  own module. That is also the form SR Linux returns. On write, the device
  accepts the bare form for a new entry but rejects the prefixed form and the
  RFC 7950 element form inside an existing entry. In the test suite, merging
  the device's own retrieved `/system` configuration back verbatim was rejected.
  It was accepted only after its 19 identityref leaves were removed (see
  `tests/test_srl_netconf.py::test_hostname_mutate_restore`). Handle
  whole-subtree round-trips in your adapter.

## CI

`.github/workflows/ci-srl.yaml` runs the steps above on a standard GitHub
runner. Deploy, readiness, download and compile are **blocking**: a lab that
fails to come up turns the run red. The pytest suite and the `sdk-verify` pass
report regressions without blocking a merge. Image tag, digest and
containerlab version are pinned in `tests/srl/PINNED.md`.
