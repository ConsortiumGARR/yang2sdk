# Models

Every YANG container, list entry, grouping, RPC input/output and notification
becomes a Pydantic v2 class in `data_models/<module>.py`. RESTCONF models are
plain `pydantic.BaseModel` subclasses. NETCONF models are `pydantic-xml`
models that also know their XML tag and namespace.

## Strict by design

All data models share this configuration:

```python
ConfigDict(
    extra="forbid", validate_assignment=True, defer_build=True, populate_by_name=True
)
```

- **`extra="forbid"`**: a node the YANG does not define is a validation error,
  never silently dropped. This catches a model that does not match the device
  (a missing augment, a disabled feature) at the first read.
- **`validate_assignment=True`**: `model.host_name = "bad name!"` fails at
  assignment time, not on the wire.
- **`populate_by_name=True`**: input may use Python field names or YANG names.

```python
>>> from srl_25_10_1.data_models.srl_nokia_system import Name
>>> Name.model_validate({"host-name": "leaf1", "domain-name": "lab.example"})
Name(nc_operation=None, domain_name='lab.example', host_name='leaf1')
>>> Name(host_name="bad name!")
ValidationError: 1 validation error for Name ...
>>> Name.model_validate({"hostname": "x"})
ValidationError: 1 validation error for Name
hostname
  Extra inputs are not permitted [type=extra_forbidden, input_value='x', input_type=str]
```

NETCONF models accept the YANG wire name as well (`"host-name"`), so the
**same dict** validates on both transports.

!!! info "XML attributes are tolerated, elements are not"
    NETCONF models drop XML **attributes** they do not bind before parsing.
    RFC 7952 says an attribute can never carry a leaf value, and some devices
    stamp their own metadata attributes on every node. Unknown **elements**
    are still rejected. Set `ignore_unbound_attributes = False` on a subclass
    to make attributes strict too.

## Naming

| YANG | Python |
| --- | --- |
| container `dns-resolver` | class `DnsResolver`, field `dns_resolver` |
| list `interface` | entry class `InterfaceItem`, field `interface` |
| notification `link-down` | class `LinkDownNotification` |
| rpc `set-current-datetime` | envelope `SetCurrentDatetime`, plus `SetCurrentDatetimeInput` / `SetCurrentDatetimeOutput` |
| enumeration on leaf `oper-status` (> 3 values) | `class OperStatusEnum(str, Enum)` |

**Collisions.** When two nodes in a module would get the same class name,
their parents' names are prepended one level at a time until the names differ
(`AclTop…`). When a model is registered under a name that is already taken,
an identical model reuses the existing class. A model that differs, if only
in its YANG name's case, gets a numeric suffix (`System_1`,
`InterfaceItem_1`). The navigator class always follows its model:
`System_1` → `System_1Node`.

**Reserved names.** A field gets a trailing `_` when its name would be:

- a Python keyword (`class_`, `import_`);
- an attribute of `BaseModel` / `BaseXmlModel` (`schema_`, `json_`, `copy_`, …);
- a builtin the generated code uses bare in a class body (`property_`, `str_`,
  `int_`, `bool_`, `list_`);
- a method of the NETCONF base model (`model_dump_instances_`, …).

Only the Python attribute changes. The wire name stays exactly the YANG name.

## Types

The full table is in [Type mapping](../reference/type-mapping.md). In brief:

- integers get `ge`/`le` bounds from the YANG `range`, or from the type's
  natural range;
- 64-bit integers and `decimal64` are serialised as **JSON strings** by
  RESTCONF models (RFC 7951 §6.1);
- `string` keeps `length` bounds and every `pattern` as a validator;
- an `enumeration` with up to three values becomes a `Literal[...]`; with more
  it becomes a `str`-based `Enum`. Identical enumerations in one module share one class;
- `identityref`, `bits`, `binary`, `anydata` and `anyxml` are `str`;
- `leafref` takes the type of its target leaf.

## Optionality, defaults and constraints

- A **configuration** leaf is required when it is a list key, or when it is
  `mandatory true` with no `when`/`must`. Everything else, including every
  `config false` leaf and every container, is `| None = None`.
- `default` statements become field defaults with the right type (`False`,
  `10`, `Enum.MEMBER`, …).
- `min-elements` / `max-elements` become `min_length` / `max_length` on list
  fields.
- `when` and `must` are **not** evaluated. Their XPath goes into the field
  description, so you can read it in your IDE. A node under `when`/`must` is
  never treated as mandatory.

## `choice` / `case`

The cases of a choice are flattened into the parent model, and every case
member becomes optional. Each field records which case it belongs to in its
metadata (`choice_mapping`).

- **RESTCONF** models enforce exclusivity: setting fields from two cases of
  one choice raises
  `ValueError: YANG Schema Violation: choice '<name>' cases are mutually exclusive`.
- **NETCONF** models record the mapping but do **not** check it at
  validation time. The device rejects a mixed payload instead.

## Config vs. state: `model_dump(content=...)`

Every field carries `json_schema_extra["is_config"]`. Both model families
extend `model_dump()` with a `content` argument:

```python
model.model_dump(content="all")  # default: everything
model.model_dump(content="config")  # configuration leaves only
model.model_dump(content="nonconfig")  # state leaves only, plus their containers
```

The pruning is recursive and bottom-up. A container that holds no matching
descendant is dropped, while one that still holds a match is kept, so the
hierarchy survives. Fields that belong to RPCs or notifications have no
config/state flag and are kept.

`model_dump()` defaults to `mode="json"` and `by_alias=True`. On RESTCONF the
keys are therefore the wire names (`"host-name"`, `"ietf-system:system"`), and
64-bit values are strings. NETCONF models have no aliases, so their dumps use
Python field names. NETCONF also overrides `model_dump_json()` to honour
`content`.

`--config-only` at compile time is the static version of the same thing: `config
false` nodes are never generated at all.

## NETCONF-only helpers

| Method | Purpose |
| --- | --- |
| `Model.from_xml(xml, module_namespaces=None)` / `from_xml_tree(element, ...)` | parse a reply. Only the model classes the payload actually reaches are built, which keeps the first read fast on large trees |
| `model.to_xml_payload()` | XML for an edit: set fields only, `config false` subtrees stripped, unused namespace declarations pruned |
| `model.nc_operation` | the `nc:operation` attribute the navigators set (`merge`, `replace`, `create`, `delete`) |
| `model.model_dump_instances(path)` / `Model.model_validate_instances(path, map)` | flatten to and from `{instance-identifier: value}`; see [NETCONF transactions](netconf-transactions.md#instance-maps-diff-plan-reconcile) |

```python
>>> Name(host_name="leaf1", domain_name="lab.example").to_xml_payload()
b'<system-name:name xmlns:system-name="urn:nokia.com:srlinux:chassis:system-name"><system-name:domain-name>lab.example</system-name:domain-name><system-name:host-name>leaf1</system-name:host-name></system-name:name>'
```

A node added by an `augment` is serialised in the **augmenting module's**
namespace, as RFC 7950 §7.17 requires. The `name` container above sits under
`/system` but belongs to `srl_nokia-system-name`.

## Aggregate models

`data_models/__init__.py` defines two aggregate models, `Data` and
`Operations`. Each has one optional field per compiled top-level node or RPC.
`client.data.retrieve()` (NETCONF) parses its reply into `Data`.
