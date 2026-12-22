# NETCONF transactions

The generated NETCONF client never commits on its own. Every change follows
the sequence RFC 6241 recommends: edit the candidate, validate it, then
commit.

## The safe sequence

```python
with NetconfClient(
    management_ip="192.0.2.10", username="admin", password="..."
) as client:  # locks the default target
    client.data.ietf_system_system.update({"location": "rack-7"})  # -> candidate
    if client.has_validate:
        assert client.validate(source="candidate")
    client.commit()
# on exception: discard-changes, then unlock, then close
```

What the context manager does:

| Phase | Action |
| --- | --- |
| enter | `lock(default_target)`. A refused lock is logged and the block continues unlocked. |
| exit after an exception | `discard_changes()`, then `unlock()`, then `close()` |
| exit after success | `unlock()`, then `close()`. Uncommitted candidate changes are **not** committed. |

Locks are tracked per session and are re-entrant. A `lock()` on a datastore
this session already holds returns `True` without sending a second `<lock>`,
which the server would otherwise deny (RFC 6241 §7.5).

## Write targets

- `client.default_target` is `candidate` when the device advertises
  `:candidate`, otherwise `running`.
- Every navigator write accepts `target="running"` or `target="candidate"`.
- On devices with **NMDA** (`:nmda:1.0`), writes use `<edit-data>` on
  `ds:<target>` (RFC 8526), and reads use `<get-data>`.

## `auto_commit`

`NetconfClient(..., auto_commit=True)` commits the candidate after **every**
successful edit. A multi-step change then can never be reviewed, validated or
rolled back as a unit, so the option is off by default and logs a warning when
enabled. `edit(..., commit=False)` overrides it for a single call.

## `rollback-on-error`

When you write to **`running`** and the device advertises
`:rollback-on-error`, the client adds
`<error-option>rollback-on-error</error-option>`. A failing edit then leaves
`running` exactly as it was. The option is never added on `candidate`, where
`discard_changes()` is the right tool, and never with `<edit-data>`, which
already behaves that way.

## Instance maps, diff, plan, apply

For declarative workflows, NETCONF models can be flattened into a map of
**instance-identifier → value**. Two maps can be diffed. The client can dry-run
the diff on the device and then apply it as one surgical `<edit-config>`.

### Flatten and rebuild

```python
>>> path = client.data.srl_nokia_system_system.name.instance_identifier()
>>> Name(host_name="leaf1", domain_name="lab.example").model_dump_instances(path)
{'/srl_nokia-system:system/srl_nokia-system-name:name/domain-name': 'lab.example',
 '/srl_nokia-system:system/srl_nokia-system-name:name/host-name': 'leaf1'}
>>> Name.model_validate_instances(path, {path + "/host-name": "leaf2"})
Name(nc_operation=None, domain_name=None, host_name='leaf2')
```

`model_dump_instances(path, content="all", exclude_none=True,
exclude_unset=True, exclude_defaults=False)` emits one entry per populated
leaf or leaf-list entry. List entries carry one key predicate per key, in
`key` order (`interface[name='ethernet-1/1']`). `model_validate_instances`
is the inverse: it fills key leaves from the predicates and runs full model
validation. `…_json` variants exist for both.

### Diff

```python
>>> from srl_25_10_1.session_manager import diff_instances
>>> d = diff_instances(running_map, intended_map)      # also NetconfClient.diff_instances
>>> d.changed
{'/srl_nokia-system:system/srl_nokia-system-name:name/host-name': ('leaf1', 'leaf2')}
>>> d.removed
{'/srl_nokia-system:system/srl_nokia-system-name:name/domain-name':
   Removal(path='…/domain-name', kind='leaf', leaves={…})}
```

The result has three parts. `"+"` / `.added` holds new paths with values.
`"~"` / `.changed` holds paths whose value changed, as `(old, new)`; a
leaf-list is one entry carrying its old and new values. `"-"` /
`.removed` holds removals, collapsed to the **highest wholly-removed node**:
when every leaf of a container or list entry is gone, you get one removal of
`kind="container"` or `"list-entry"` instead of one per leaf. Key leaves are
never removed on their own.

`print(d)` shows all of it, one line per leaf. A removed container or list
entry lists every leaf it deletes:

```text
+ /demo:top/port[name='2']/mode: x
~ /demo:top/port[name='1']/mode: x → y
- /demo:top/port[name='1']/och  (container)
    - power: 0.00
```

Values are printed as they are, passwords included.

!!! warning "The diff covers everything in the two maps"
    Whatever is in the running map and not in the intended one is a removal,
    including nodes the device created by itself. If you manage only part of
    the configuration, restrict **both** maps to that part first.

    Restricted maps make removals dangerous. The diff cannot see what you left
    out, so when the last mapped leaf of a container goes, it removes the
    **whole container**, unmapped nodes included, up to the top-level node.
    Always read `d.removed` before applying. To delete a single leaf, build the
    removal yourself: `InstanceDiff({}, {}, {path: Removal(path, "leaf")})`.

Order is a change only for `ordered-by user` nodes (RFC 7950 §7.7.7). A
reordered list appears as `~ <list path> (order)`, and the edit moves its
entries with `yang:insert`. Everywhere else the device picks the order and the
diff ignores it. The order is the maps' iteration order, so save maps with
`model_dump_instances_json(path, sort_keys=False)` if they hold such lists.

### Plan (dry run) and apply

```python
result = client.plan(d)  # never applies to running, never commits
print(result.xml)  # the <config> that would be sent
print(result.ok, result.validated, result.errors)

if result.ok:
    client.apply(d)  # edit -> validate -> commit on candidate
```

The `<config>` built for the diff above:

```xml
<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
  <system xmlns="urn:nokia.com:srlinux:general:system">
    <name xmlns="urn:nokia.com:srlinux:chassis:system-name">
      <host-name>leaf2</host-name>
      <domain-name xmlns:nc="urn:ietf:params:xml:ns:netconf:base:1.0" nc:operation="remove"/>
    </name>
  </system>
</config>
```

`result.xml` is exactly what `apply()` sends. If the device rejects the edit,
`result.ok` is `False` and `result.errors` holds its reasons. A denied lock or a
transport error raises, because then nothing was checked.

`plan()` picks the strongest check the device supports:

| Device offers | What `plan()` does | `validated` |
| --- | --- | --- |
| NMDA | stage on candidate, `<validate>`, discard (raises `RuntimeError` if there is no `:candidate`) | `"datastore"` (or `"edit"` without `:validate`) |
| `:validate:1.1` | `<edit-config>` with `test-only`; nothing is written. Falls back to candidate staging if the device rejects `test-only`. | `"syntax"` |
| `:candidate` only | stage on a locked candidate, `<validate>` if available, then discard | `"datastore"` / `"edit"` |
| neither | builds the message only and warns that it was **not** validated | `"none"`, `ok=None` |

`apply(diff, target=None, commit=True)` runs the same edit for real. On
the candidate it locks, edits, validates (if available) and commits. On any
failure it discards the candidate. Without a candidate it locks `running`,
writes it directly and unlocks; if the lock is denied it raises and sends
nothing. `commit=True` is the default here, because
`plan()` is expected to have run first.

!!! note "Candidate scope"
    Staging and discarding act on the **whole** candidate. Inside a `with
    client:` block, anything this session staged earlier is discarded by
    `plan()` and committed by `apply()` together with the diff.

## Low-level edits

You can also send XML yourself:

```python
client.edit(
    "<config xmlns='urn:ietf:params:xml:ns:netconf:base:1.0'>…</config>",
    target="candidate",
    default_operation="merge",
)
client.edit(config, test_option="test-only")  # needs :validate:1.1; not with NMDA
```

`edit()` declares every module prefix that appears in identityref values, from
both the compile-time module map and the device's `<hello>`. A value such as
`ietf-system:radius` therefore always has its prefix bound (RFC 7950 §9.10.3).
