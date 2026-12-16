# RPCs and actions

Every YANG `rpc` becomes a property of `client.operations`. Every YANG 1.1
`action` becomes a property of the data navigator it is defined under. Both
are **callable**:

```python
client.operations.ietf_system_set_current_datetime(
    {"current-datetime": "2026-12-16T10:00:00Z"}
)
```

## Arguments

An RPC with an `input` statement accepts the input as:

- a `…Input` model instance,
- a dict (YANG or Python names),
- a JSON string (or, on NETCONF, an XML string starting with `<`),
- keyword arguments (underscores become hyphens):
  `set_current_datetime(current_datetime="2026-12-16T10:00:00Z")`.

The input is validated against the generated `…Input` model before anything is
sent. An RPC without input is called with no arguments.

## Return value

An RPC with an `output` statement returns the parsed `…Output` model
(`None` on NETCONF if the reply has no data). Without `output`, it returns
`None`.

## What goes on the wire

=== "NETCONF"

    The input model's children are placed directly under an element named
    after the RPC, in the module's namespace (RFC 7950 §7.14.2):

    ```xml
    <set-current-datetime xmlns="urn:ietf:params:xml:ns:yang:ietf-system">
      <current-datetime>2026-12-16T10:00:00Z</current-datetime>
    </set-current-datetime>
    ```

    An **action** is wrapped in `<action xmlns="urn:ietf:params:xml:ns:yang:1">`
    together with its ancestors and their keys (RFC 7950 §7.15.2). The output
    is read from the children of `<rpc-reply>`.

=== "RESTCONF"

    `POST /restconf/operations/<module>:<rpc>` with the input under the
    module-qualified `input` member (RFC 8040 §3.6.1):

    ```json
    {"ietf-system:input": {"current-datetime": "2026-12-16T10:00:00Z"}}
    ```

    With no input, or an input with nothing set, the request has no body. The
    output is read from `output` or `<module>:output`.

## Dry-running RPCs

Many RPCs are disruptive (`system-restart`, `factory-reset`, …). To check that
every RPC input of a client serialises correctly **without sending any of
them**, use the `rpc` tier of [`sdk-verify`](verifying.md). Only RPCs you name
in `--rpc-allowlist` are actually dispatched.

## Notifications

`notification` statements generate models (`…Notification`) but no
navigator. yang2sdk does not manage subscriptions. Use the models to validate
notification payloads you receive by other means.
