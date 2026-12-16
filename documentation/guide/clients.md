# Clients

Every generated package exports one client class:

=== "NETCONF"

    ```python
    from srl_25_10_1 import NetconfClient
    ```

=== "RESTCONF"

    ```python
    from notconf_ietf_0_0_0 import RestconfClient
    ```

The two constructors share their core keyword arguments (`loopback_ip`,
`management_ip`, `port`, `username`, `password`, `verify`, `timeout`,
`log_bodies`). Each one ignores the other's protocol-only extras
(`auto_commit` on RESTCONF, `scheme` on NETCONF), so the same call can build
either client.

## Constructing a client

=== "NETCONF"

    ```python
    client = NetconfClient(
        management_ip="192.0.2.10",
        port=830,  # default
        username="admin",
        password="...",  # or key_filename=..., see below
        verify=True,  # verify the SSH host key (default)
        timeout=60,  # seconds (default)
        auto_commit=False,  # default; see NETCONF transactions
    )
    ```

    The session opens in the constructor. Capabilities are discovered at that
    point and exposed as plain `bool` attributes:

    | Attribute | Set when the device advertises |
    | --- | --- |
    | `has_candidate` | `:candidate:1.0` |
    | `has_writable_running` | `:writable-running:1.0` |
    | `has_validate` | `:validate:1.0` **or** `:validate:1.1` |
    | `has_validate_1_1` | `:validate:1.1` (needed for `test-only`) |
    | `has_nmda` | `:nmda:1.0` (RFC 8526) |
    | `has_confirmed_commit` | `:confirmed-commit:1.1` |
    | `has_rollback_on_error` | `:rollback-on-error:1.0` |

    Each flag is matched on the **exact base capability URI**, never on a module
    name. SR Linux, for example, ships the `ietf-netconf-nmda` module without
    advertising `:nmda:1.0`, and `has_nmda` is correctly `False` there.

    `client.default_target` is `"candidate"` when the device has it, otherwise
    `"running"`. `client.server_capabilities` holds the raw list.

    NETCONF connects to `loopback_ip` if given, otherwise `management_ip`. It
    does not fail over between them.

=== "RESTCONF"

    ```python
    client = RestconfClient(
        loopback_ip="198.51.100.1",  # tried first
        management_ip="192.0.2.10",  # tried if the first is unreachable
        port=443,  # default
        username="admin",
        password="...",
        verify=True,  # verify TLS certificates (default)
        scheme="https",  # default; "http" for simulators only
        timeout=(10, 2400),  # (connect, read) seconds (default)
    )
    ```

    No request is sent until you call a method. Base URLs are
    `<scheme>://<ip>:<port>/restconf`. Each request tries the URLs in order and
    moves on only after a **connection error or timeout**. An HTTP error from
    the first URL is raised at once. If every URL fails, an `ExceptionGroup`
    with each underlying error is raised.

    Sockets use TCP keepalive (60 s idle, 60 s interval, 6 probes), and the
    session sends `Content-Type: application/yang-data+json`.

### Closing

Both clients are context managers and have an idempotent `close()`:

```python
with NetconfClient(...) as client:
    ...
# session closed here
```

For NETCONF, the `with` block also **locks** the default target on entry. On
exit it discards the candidate if an exception escaped, then unlocks and
closes. See [NETCONF transactions](netconf-transactions.md).

## Credentials

Credentials come from arguments or from the environment at runtime. **Nothing
is baked into the generated code.** Credentials are resolved **by source**,
never field by field:

| You pass | NETCONF uses | RESTCONF uses |
| --- | --- | --- |
| `password=` | that password; environment keys are ignored | that password |
| `key_filename=` | that key (with `passphrase=` if given); `DEVICE_PASS` is ignored | not applicable |
| both | **`ValueError`**: ambiguous | the password |
| neither | `DEVICE_SSH_KEY` (+ `DEVICE_SSH_KEY_PASSPHRASE`) if set, else `DEVICE_PASS`; with both set the key wins and a warning is logged | `DEVICE_PASS` |

The username is `username=` or `DEVICE_USER`, and it is always required. With
no usable credential, the constructor raises `ValueError` **before** opening
any connection, so no client can attempt an unauthenticated session.

`DEVICE_USERNAME` and `DEVICE_PASSWORD` are **not** read.

### SSH keys and certificates (NETCONF)

```python
client = NetconfClient(
    management_ip="192.0.2.10", username="admin", key_filename="~/.ssh/id_ed25519"
)
```

- `key_filename` takes one path or a list of paths. `~` is expanded, and a
  missing file is a `ValueError` at construction.
- An OpenSSH **user certificate** works when passed as
  `<private-key>-cert.pub`. The adjacent private key must exist, and paramiko
  loads both.
- An explicit key **disables ncclient's SSH-agent and `~/.ssh` fallbacks**, so
  a wrong key fails instead of logging you in as another identity.
- For an encrypted key, pass `passphrase=`. ncclient has a single password
  slot, so the passphrase goes there, and ncclient will also try it as a
  password if key authentication fails. A warning says so. Use an unencrypted
  key if that is unacceptable.
- `passphrase` without a key is a `ValueError`.

The username must consist of XML `Char` characters (RFC 6241 §2.2, RFC 6242
§3). Anything else is rejected before connecting.

## TLS and host keys

`verify=True` is the default for both clients:

- RESTCONF verifies the server's TLS certificate.
- NETCONF verifies the SSH host key against your known hosts.

`verify=False` is an explicit opt-out for lab gear with self-signed
certificates or random host keys, and it always logs a warning. On RESTCONF it
also stops `requests` from reading proxy and CA settings from the environment.
`scheme="http"` logs a warning of its own.

The NETCONF argument `hostkey_verify` is still accepted as a deprecated alias
(with a `DeprecationWarning`). When both are given, `verify` wins.

## Logging

Both clients log through the standard `logging` module under their package
name, with a `NullHandler` attached, so nothing is printed unless you
configure logging.

=== "NETCONF"

    At **INFO**, every RPC and every reply is logged with its XML body,
    redacted and capped at 64 KiB, plus the reply's duration and size. Leaves
    whose names look sensitive (`password`, `secret`, `passphrase`, `token`,
    `community`, `psk`, `md5`, `username`, …) are masked. Bodies are only
    serialised when INFO is enabled. `log_bodies=True` is a deprecated no-op.

=== "RESTCONF"

    At **INFO**, the method, URL and status code are logged. Bodies are logged
    at DEBUG **only** with `log_bodies=True`, which also warns at
    construction. Bodies are redacted the same way and truncated.

An HTTP error raised by the RESTCONF client carries the status and the
RFC 8040 `error-tag`, never the response body. A NETCONF `<rpc-error>` is
re-raised as `RuntimeError` with tag, type, severity and message. The RFC 6241
`error-tag` is also available as the exception's `rpc_error_tag` attribute.

## Low-level NETCONF methods

The navigators are built on these client methods, which you can also call
directly:

| Method | Purpose |
| --- | --- |
| `retrieve(source=None, filter_xml=None, content="all", with_defaults=None, depth="unbounded")` | `<get-data>` (NMDA) or `<get>`/`<get-config>` (legacy). Returns the `<data>` element. |
| `edit(config_xml, target=None, default_operation="merge", test_option=None, commit=None)` | `<edit-data>` (NMDA) or `<edit-config>` (legacy). Returns `bool`. |
| `validate(source=None)` | `<validate>`; returns `False` with a warning if `:validate` is not advertised |
| `commit()` / `discard_changes()` | no-ops returning `True` without `:candidate` |
| `lock(target=None)` / `unlock(target=None)` | re-entrant within the session |
| `rpc(rpc_xml)` | dispatch any RPC element; returns the reply root |
| `plan(diff)` / `reconcile(diff)` | see [NETCONF transactions](netconf-transactions.md) |

On a device without NMDA, `retrieve()` refuses a **finite depth without a
filter**, because RFC 6241 has no depth parameter and the read would return
the whole datastore. The navigators always supply a filter.
