# Generated client API

A condensed reference of everything a generated package exposes. Names in
`<angle brackets>` depend on your YANG.

## Package

```python
from <pkg> import NetconfClient      # NETCONF package
from <pkg> import RestconfClient     # RESTCONF package
from <pkg>.data_models.<module> import <Model>, <Model>Input, <Model>Output
from <pkg>.data_models import Data, Operations          # aggregate models
```

## `NetconfClient`

```python
NetconfClient(
    loopback_ip=None,
    management_ip=None,
    port=830,
    username=None,
    password=None,
    verify=True,
    timeout=60,
    auto_commit=False,
    log_bodies=False,
    key_filename=None,
    passphrase=None,
    **ncclient_kwargs,
)
```

| Member | Kind | Notes |
| --- | --- | --- |
| `data`, `operations` | navigator roots | |
| `has_candidate`, `has_writable_running`, `has_validate`, `has_validate_1_1`, `has_nmda`, `has_confirmed_commit`, `has_rollback_on_error` | `bool` | exact capability URI match |
| `server_capabilities` | `list[str]` | raw `<hello>` capabilities |
| `default_target` | `str` | `"candidate"` or `"running"` |
| `module_namespaces` / `namespace_modules` | `dict` | compile-time map overlaid with the device's |
| `retrieve(source, filter_xml, content, with_defaults, depth)` | → `lxml` element | |
| `edit(config_xml, target, default_operation, test_option, commit)` | → `bool` | |
| `validate(source)`, `commit()`, `discard_changes()` | → `bool` | |
| `lock(target)`, `unlock(target)` | → `bool` | re-entrant per session |
| `rpc(rpc_xml)` | → reply element | |
| `diff_instances(running, intended)` | static → `InstanceDiff` | |
| `plan(diff, target=None)` | → `PlanResult(xml, ok, errors, validated)` | dry run |
| `apply(diff, target=None, commit=True)` | → `bool` | sends the diff and commits it |
| `close()`, `with …:` | | context manager locks, discards on error, unlocks |

Module-level helpers in `<pkg>.session_manager`: `diff_instances`,
`build_config`, `validate_depth`, `instance_identifier_to_xml`,
`instance_identifier_to_json`, `split_instance_path`, `parse_instance_path`,
and the `MODULE_NAMESPACES` map. `USER_ORDERED_LISTS` and
`USER_ORDERED_LEAF_LISTS` name the `ordered-by user` nodes, and
`PRESENCE_CONTAINERS` the containers whose existence is configuration.

## `RestconfClient`

```python
RestconfClient(
    loopback_ip=None,
    management_ip=None,
    port=443,
    username=None,
    password=None,
    verify=True,
    scheme="https",
    log_bodies=False,
    timeout=(10, 2400),
    **ignored,
)
```

| Member | Notes |
| --- | --- |
| `data`, `operations` | navigator roots (`/data`, `/operations`) |
| `urls` | base URLs in failover order |
| `close()`, `with …:` | closes the HTTP session |

## Navigators

=== "NETCONF"

    | Class | Methods |
    | --- | --- |
    | `<Name>Node` (container) | `retrieve(*, source, content, with_defaults, depth=2, fields)`, `update(data, *, target, operation="merge", **kw)`, `replace(data, *, target, allow_partial=False, **kw)`, `delete(*, target)`, `instance_identifier()`, child properties |
    | `<Name>ListNode` | `__call__(<keys>)`, `retrieve(...)` → `list`, `update(list, *, target)`, `create(list, *, target)`, `replace(list, *, target)` |
    | `<Name>ItemNode`-style entry (`<Name>Item…Node`) | same as container |
    | `<Rpc>Node` | `__call__(input_data=None, **kw)` |
    | `Data` (root) | `retrieve(*, fields, source, content="config", with_defaults, depth="unbounded")`, top-level properties |

=== "RESTCONF"

    | Class | Methods |
    | --- | --- |
    | `<Name>Node` (container) | `retrieve(*, content, with_defaults, depth=2, fields)`, `update(data, **kw)`, `replace(data, *, allow_partial=False, **kw)`, `delete()`, child properties |
    | `<Name>ListNode` | `__call__(<keys>)`, `retrieve(...)` → `list`, `create(list[Model])`, `replace(list[Model])`, `delete()` |
    | `<Name>Item…Node` (entry) | same as container |
    | `<Rpc>Node` | `__call__(input_data=None, **kw)` |
    | `Data` (root) | top-level properties; every write raises `RuntimeError` |

## Models

=== "NETCONF (`NetconfBaseModel`)"

    `model_validate`, `model_dump(content=…)`, `model_dump_json(content=…)`,
    `from_xml(xml, module_namespaces=None)`, `from_xml_tree(...)`, `to_xml()`,
    `to_xml_payload()`, `model_dump_instances(path, …)`,
    `model_dump_instances_json(path, …)`, `model_validate_instances(path, map)`,
    `model_validate_instances_json(path, json)`, attribute `nc_operation`.

=== "RESTCONF (`YangBaseModel`)"

    `model_validate`, `model_validate_json`, `model_dump(content=…)` (defaults
    `mode="json"`, `by_alias=True`).

Per-field metadata in `Model.model_fields[name].json_schema_extra`:

| Key | Meaning |
| --- | --- |
| `is_config` | `False` for `config false` nodes |
| `is_key` | list key leaf |
| `choice_mapping` | `{choice: case}` for fields inside a choice |
| `tag`, `ns` | NETCONF only: YANG name and namespace URI |
| `is_identityref`, `is_instance_identifier` | NETCONF only: value needs prefix handling |
