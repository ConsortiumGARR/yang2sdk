# yang2sdk

**yang2sdk generates a typed, installable Python SDK for a network device from
the YANG modules that device actually runs.**

You point it at a directory of `.yang` files (usually pulled straight off the
box with `get-schema`), choose the root modules, and pick a transport. Out comes
a self-contained Python package with:

- **Pydantic v2 models** for every container, list, RPC input/output and
  notification, strict enough to reject a node the YANG does not define;
- **navigators** that turn the data tree into attribute access:
  `client.data.srl_nokia_system_system.name.retrieve()`;
- **a client** for RESTCONF (`requests`, JSON) or NETCONF (`ncclient`, XML),
  with secure defaults, credentials taken from the environment, and NETCONF
  candidate/validate/commit handling.

```mermaid
flowchart LR
    D[(Lab device)] -- "NETCONF get-schema" --> Y["yang-downloader<br/>.yang + features.json + device.json"]
    Y --> P["yang2sdk<br/>root picker"]
    P --> C["yang2sdk --protocol netconf | restconf<br/>pyang → IR → Jinja"]
    C --> K["&lt;device&gt;_&lt;release&gt;/<br/>installable package"]
    K -. "LAB ONLY" .-> V["sdk-verify<br/>read · rpc · crud"]
    K --> A["your automation<br/>uv add …"]
```

## What a generated client looks like

The snippets below use a client compiled from the `ietf-system` and
`ietf-interfaces` modules of the [notconf](labs/notconf.md) `notconf-ietf`
simulator. Both were run against that simulator.

=== "NETCONF"

    ```python
    from notconf_ietf_0_0_0 import NetconfClient

    with NetconfClient(
        management_ip="127.0.0.1",
        port=1830,  # docker run -p 1830:830 (see Quickstart)
        username="admin",
        password="admin",
        verify=False,  # simulator host key is random: lab-only opt-out
    ) as client:
        system = client.data.ietf_system_system
        # <edit-config> with operation="merge" to the candidate
        system.update({"hostname": "docs-demo", "location": "lab"})
        client.validate(source="candidate")
        client.commit()
        print(
            system.retrieve(content="config", depth=3).model_dump(
                content="config", exclude_none=True
            )
        )
        # {'hostname': 'docs-demo', 'location': 'lab'}
    ```

=== "RESTCONF"

    ```python
    from notconf_ietf_0_0_0 import RestconfClient
    from notconf_ietf_0_0_0.data_models.ietf_system import System

    with RestconfClient(
        management_ip="127.0.0.1",
        port=1080,  # docker run -p 1080:80
        scheme="http",  # notconf serves plain HTTP: simulator only
        username="admin",
        password="admin",
    ) as client:
        system = client.data.ietf_system_system
        system.update(System(location="rack-7"))  # PATCH /restconf/data/ietf-system:system
        print(system.retrieve(content="config", depth=3))  # GET ...?content=config&depth=3
    ```

For a large commercial tree, see [SR Linux](labs/sr-linux.md). Its two roots
(`srl_nokia-system`, `srl_nokia-interfaces`) compile to a 95-module NETCONF
client.

Both clients expose the same tree and the same verbs, with a few gaps that
follow from the protocols themselves (see [Navigators](guide/navigators.md)). A
dict written with YANG node names validates on either transport.

## Why generate from the device

A vendor's published YANG tree and what a given OS release implements are not
the same thing: deviations, `if-feature`, and augmentations differ. yang2sdk
compiles the modules downloaded from the device. It also compiles with the
feature set the device advertises in its NETCONF `<hello>` and pulls in every
module that augments your roots. The strict models then match the replies the
device really sends.

!!! warning "Lab equipment only"
    `yang-downloader` and `sdk-verify` talk to a real device and are meant
    for lab gear. Never run them against production. See
    [Safety model](reference/safety.md).

## Where to go next

<div class="grid cards" markdown>

- **[Installation](getting-started/installation.md)**: install the tool and its lab extra.
- **[Quickstart](getting-started/quickstart.md)**: from a notconf simulator to a working client in five commands.
- **[User guide](guide/downloading.md)**: every step of the pipeline in detail.
- **[CLI reference](reference/cli.md)**: every flag of every command.

</div>
