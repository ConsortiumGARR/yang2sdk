# Navigators

A navigator is a **path builder**: attribute access walks the YANG tree, and
calling a list with its keys picks one entry. Building a navigator sends
nothing over the network. Only the verbs (`retrieve`, `update`, `replace`,
`create`, `delete`) and RPC calls talk to the device.

## The two roots

| Root | Contains |
| --- | --- |
| `client.data` | one property per top-level container or list of every compiled module |
| `client.operations` | one property per top-level `rpc` (see [RPCs and actions](rpcs.md)) |

Top-level properties are named `<python module>_<node>`, which keeps nodes
with the same name in two modules apart:

```python
client.data.ietf_system_system  # /ietf-system:system
client.data.ietf_interfaces_interfaces  # /ietf-interfaces:interfaces
client.data.srl_nokia_system_system  # /srl_nokia-system:system
client.data.srl_nokia_interfaces_interface  # /srl_nokia-interfaces:interface (a list)
```

Below the top level, properties use the node's snake_case name:
`system.clock`, `system.dns_resolver`, `interface("ethernet-1/1").subinterface`.

## Lists and keys

A list property returns a *list navigator*. Call it with the key values, in
the order of the YANG `key` statement, to address one entry:

```python
itfs = client.data.srl_nokia_interfaces_interface  # InterfaceItem_1ListNode
eth = itfs("ethernet-1/1")  # InterfaceItem_1Node
```

The generated `__call__` names every key parameter, so passing the wrong
number of keys is a `TypeError` from Python, not a malformed request. A key
named after a Python keyword gets a trailing underscore (`if_`).

## Verbs

=== "NETCONF"

    | Navigator | `retrieve` | `update` | `replace` | `create` | `delete` |
    | --- | :-: | :-: | :-: | :-: | :-: |
    | container | ✓ | ✓ | ✓ | | ✓ |
    | list (collection) | ✓ | ✓ | ✓ | ✓ | |
    | list entry (keyed) | ✓ | ✓ | ✓ | | ✓ |

=== "RESTCONF"

    | Navigator | `retrieve` | `update` | `replace` | `create` | `delete` |
    | --- | :-: | :-: | :-: | :-: | :-: |
    | container | ✓ | ✓ | ✓ | | ✓ |
    | list (collection) | ✓ | | ✓ | ✓ | ✓ |
    | list entry (keyed) | ✓ | ✓ | ✓ | | ✓ |

The differences follow the protocols:

- **NETCONF has no collection `delete`.** Deleting a list entry needs its keys,
  so delete through the keyed entry.
- **RESTCONF has no collection `update`.** `create()` adds entries with POST,
  and the entry's `update()` merges into one. A collection-wide PATCH would
  add nothing the two do not already cover.

Code that must run on both transports should check for the method rather than
assume it is there.

## `retrieve()`

```python
node.retrieve(*, content="all", with_defaults="report-all", depth=2, fields=None)
```

| Argument | Meaning |
| --- | --- |
| `depth` | how many levels below the target to return: an integer `1..65535` or `"unbounded"`. **Defaults to 2.** Anything else is a `ValueError` raised before the request. |
| `content` | `"config"`, `"nonconfig"` or `"all"`: configuration only, state only, or both |
| `with_defaults` | RFC 6243 mode, e.g. `"report-all"`, `"trim"`, `"explicit"` |
| `fields` | names of children to select, as Python field names or YANG names |
| `source` | NETCONF only: datastore name, see below |

The return value is a model instance: the container's model, a list entry's
model, or a `list` of entry models for a collection. NETCONF returns `None`
when the device has no data for the node.

A `content="nonconfig"` read carries no configuration except list keys, so
`mandatory` configuration leaves are `None` in its models, whatever their type
hint says.

=== "NETCONF"

    - With no `source`, a `content="config"` read targets `running`. Any
      other read targets operational state (`<get>`, or `<get-data>` on
      `ds:operational` with NMDA).
    - **NMDA devices** receive `<get-data>` with `max-depth` and
      `config-filter`. The server enforces the depth.
    - **Legacy devices** have no depth parameter (RFC 6241), so the navigator
      builds a **subtree filter that stops at `depth`**. If that filter would
      collapse to an empty selection, which in RFC 6241 means "the whole
      subtree", no request is sent at all. You get an empty skeleton of the
      model plus a warning:

        ```text
        depth=2 on system-state would select the whole subtree; returning a skeleton without reading the device.
        ```

    - The reply is pruned again on the client to `depth` and `content`
      before validation.

=== "RESTCONF"

    - The request is `GET <path>?content=…&depth=…&with-defaults=…[&fields=a;b]`
      (RFC 8040 §4.8).
    - The body is unwrapped by walking the requested URI path. This handles
      servers that nest the answer under an ancestor's name, and never lands on
      a same-named node elsewhere in the tree.
    - When the reply was truncated exactly at `depth`, empty containers at that
      boundary are dropped before validation, since they are truncation
      artefacts rather than data. Empty `{}` received where a list is expected
      is treated as `[]`.

!!! warning "Keep depth bounded"
    A deep or unbounded read of a large subtree can push a device to 100% CPU.
    The default of 2 is deliberate. Raise it for the node you actually need,
    never for the datastore root.

### Reading every compiled root (NETCONF)

`client.data.retrieve()` reads all compiled top-level nodes in **one** RPC,
using a filter that names only compiled roots. Data from modules you did not
compile therefore never reaches the strict models:

```python
everything = client.data.retrieve(content="config")  # depth="unbounded" by default
system_only = client.data.retrieve(fields=["ietf-system:system/hostname"])
```

Its defaults are `content="config"` and `depth="unbounded"`. Use it on lab
devices or small configurations only.

## Writing

Every write accepts the data as a **model instance**, a **dict** (keyed by
YANG names or Python field names), a **string** (JSON; on NETCONF also XML
starting with `<`), or **keyword arguments** (`node.update(host_name="leaf1")`,
where underscores become hyphens). The input is validated against the node's
model first. An unknown key or a constraint violation raises a pydantic
`ValidationError` before anything is sent.

Only **configuration** fields that are actually **set** are sent: state
(`config false`) leaves and unset fields are stripped from the body.

=== "NETCONF"

    | Call | Sends |
    | --- | --- |
    | `node.update(data, target=None, operation="merge")` | `<edit-config>`/`<edit-data>` with `nc:operation="merge"` on the node, wrapped in its ancestors (and their keys) |
    | `node.replace(data, target=None, allow_partial=False)` | the same with `operation="replace"` |
    | `node.delete(target=None)` | `operation="delete"` on the node (with its keys) |
    | `lst.update([...])` / `lst.create([...])` / `lst.replace([...])` | one edit holding every entry with `merge` / `create` / `replace` |

    `target` defaults to the client's `default_target` (`candidate` when
    available). Every write returns `True` on `<ok/>`. With
    `auto_commit=False` (the default), a write to `candidate` is **not**
    visible in `running` until you call `validate()` and `commit()`. See
    [NETCONF transactions](netconf-transactions.md).

=== "RESTCONF"

    | Call | Sends |
    | --- | --- |
    | `node.update(data)` | `PATCH <path>` with `{"<module>:<node>": {...}}` (merge, RFC 8040 §4.6.1) |
    | `node.replace(data, allow_partial=False)` | `PUT <path>` (RFC 8040 §4.5) |
    | `node.delete()` | `DELETE <path>` |
    | `item.update(...)` / `item.replace(...)` | the body is a one-element array: `{"<module>:<list>": [{...}]}` |
    | `lst.create([models])` | one `POST` per entry, to the **parent** resource (RFC 8040 §4.4.1) |
    | `lst.replace([models])` | `PUT` of the whole list |
    | `lst.delete()` | `DELETE` of the whole list |

    RESTCONF writes take effect immediately. There is no candidate datastore.
    Writes return the decoded JSON response (usually `{}`). An HTTP error
    raises `requests.HTTPError` with the status and RFC 8040 `error-tag`.

### `replace()` refuses partial models

A replace body *is* the whole resource (RFC 8040 §4.5, RFC 6241 §8.2.1). Every
configuration field you leave unset is **deleted** on the device. yang2sdk
therefore refuses a model with unset configuration fields:

```text
ValueError: replace() on Name would DELETE 1 field(s) that are not set, because a PUT body must represent the complete resource (RFC 8040 Sec 4.5): domain_name. Use update() to merge, retrieve the node at full depth first, or pass allow_partial=True if deleting them is what you intend.
```

A retrieve → modify → replace round trip at sufficient depth passes, because
every field the device returned counts as set. Pass `allow_partial=True` when
the deletion is intended.

### The datastore root is read-only (RESTCONF)

`client.data.delete()`, and PATCH/PUT on the root, raise `RuntimeError`.
RFC 8040 defines no write on `/restconf/data` itself. Write a top-level node
instead. The NETCONF `Data` root has no write methods at all.

## Paths and identifiers

=== "NETCONF"

    Every data navigator can render its RFC 7950 §9.13 instance-identifier:

    ```python
    >>> client.data.srl_nokia_system_system.name.instance_identifier()
    '/srl_nokia-system:system/srl_nokia-system-name:name'
    >>> client.data.srl_nokia_interfaces_interface("ethernet-1/1").instance_identifier()
    "/srl_nokia-interfaces:interface[name='ethernet-1/1']"
    ```

    A node is module-qualified when its module differs from its parent's
    (here `name` is augmented in by `srl_nokia-system-name`). These strings are
    the keys of `model_dump_instances()`; see
    [NETCONF transactions](netconf-transactions.md#instance-maps-diff-plan-apply).
    A list collection or an RPC navigator has no instance-identifier and
    raises `ValueError`.

=== "RESTCONF"

    URIs follow RFC 8040 §3.5.3. The top-level node is `<module>:<name>`, and a
    child is qualified only when it comes from a different module (an
    augmentation). Key values are percent-encoded and comma-separated:

    ```text
    /data/srl_nokia-system:system/srl_nokia-system-name:name
    /data/ietf-interfaces:interfaces/interface=eth0%2F1
    ```
