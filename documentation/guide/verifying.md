# Verifying a client: `sdk-verify`

Offline tests can show that a generated client produces the right wire
format. They cannot show that a particular device accepts it. `sdk-verify`
answers that question: it walks the client's own navigator tree, calls the
client's own methods against a **lab** device, and records one row per node
and method.

!!! danger "Lab devices only"
    `sdk-verify` reads a device's whole tree, and with `crud` it writes to it.
    Never point it at production.

```bash
sdk-verify --device srl --protocol netconf --tiers read,rpc
```

It loads `.env` from the current directory and connects to `DEVICE_IP` on
`NETCONF_PORT` (default 830) or `RESTCONF_PORT` (default 443). The client is
imported from `--client-dir`, by default `temp/<protocol>_clients/<device>`.
The directory may be the container, the project, or the package itself, and
must hold exactly one package.

## Tiers

| Tier | Safe | What it does |
| --- | --- | --- |
| `read` | ✓ | Recursively visits every container reachable from `client.data` and calls `retrieve(content="config", depth=--depth)`. Each list collection is retrieved as a whole. Each payload is validated against the generated models. |
| `rpc` | ✓ | For every RPC and action, builds the `…Input` model and serialises it to the wire format **without sending it**. RPCs named in `--rpc-allowlist` are actually dispatched. (`rpc-live` is an alias.) |
| `crud` | ✗ writes | Per selected container: `retrieve` → `update` with the same values → read back, then proves the whole configuration was restored. |

The default is `--tiers read,rpc`.

### Results

Each row is `pass`, `fail` or `skip`, and every skip carries its reason. A
**device rejection is a skip, not a failure**: HTTP 400/404/405, and NETCONF
`invalid-value` / `access-denied`, mean the device declined, not that the
client is wrong. A parse or validation error on data the device returned **is**
a failure.

```text
[netconf] walking data tree (depth=2)
[netconf] round-tripping rpc schemas

[netconf] 12 pass, 0 fail, 12 skip
  report: temp/verify/report.json

[OK] 12 endpoint check(s) passed
```

Exit status is `1` when any check fails, **and also when nothing was checked
at all**, since a run of only skips proves nothing. `--json-out FILE` writes
every row:

```json
{"node": "/interfaces/interface", "kind": "list", "method": "retrieve",
 "status": "pass", "detail": "0 item(s); keys=['name']", "seconds": 0.12}
```

`--debug` streams one line per row to stderr, with timing, the request shape,
a redacted preview of the parsed model, and a full traceback for each failure.

## The `crud` tier

`crud` writes to the device and always needs `--write`. When the writes cannot
be undone by discarding a candidate, it also needs a second acknowledgement:

| Situation | Also required |
| --- | --- |
| NETCONF, device has `:candidate` | nothing more. Edits go to the candidate, which is discarded afterwards. |
| NETCONF, no `:candidate` | `--allow-running-writes`. Edits land in `running`. |
| RESTCONF | `--allow-restconf-writes`. Every PATCH is live immediately. |

Without them, every `crud` row is a skip. With them, the tier:

1. writes a **snapshot** of the configuration to
   `temp/verify/<device>-<protocol>-snapshot.json` (or `--snapshot FILE`), and
   refuses to write anything if the snapshot fails;
2. on NETCONF, takes the **lock** on the write target, and aborts if `<lock>`
   is refused;
3. for each container (or those matching `--containers /system,interfaces`),
   reads it, merges the same values back with `update()`, and reads again;
4. on a NETCONF candidate, runs `<validate>` (a device without `:validate`
   gives a skip, never a pass) and then **discards** the candidate. Nothing is
   committed;
5. reads the whole configuration again and compares its digest with the
   snapshot. Anything other than a match is reported loudly as
   `RESTORE NOT PROVEN`, together with the snapshot path.

`crud` never creates or deletes list entries. No generic value generator can
satisfy arbitrary `must`/`when`/`leafref`/`mandatory` constraints, so
`sdk-verify` does not claim that coverage.

## Options

| Option | Default | |
| --- | --- | --- |
| `--device` | `$DEVICE_NAME` | selects `temp/<protocol>_clients/<device>` |
| `--protocol` | `restconf` | `restconf`, `netconf` or `both` (RESTCONF first) |
| `--client-dir` | | explicit client location |
| `--tiers` | `read,rpc` | any of `read`, `rpc`, `crud` |
| `--depth` | `2` | depth of every read |
| `--max-depth` | `12` | recursion cap for the tree walk |
| `--username` / `--password` | `$DEVICE_USER` / `$DEVICE_PASS` | |
| `--ssh-key` / `--ssh-key-passphrase` | `$DEVICE_SSH_KEY` / … | NETCONF only |
| `--rpc-allowlist` | empty | RPC names to dispatch for real |
| `--write`, `--allow-running-writes`, `--allow-restconf-writes` | off | see above |
| `--containers` | all | substring filter for `crud` |
| `--snapshot` | `temp/verify/<device>-<protocol>-snapshot.json` | |
| `--verify-tls` / `--no-verify-tls` | verify | TLS certificates and SSH host keys |
| `--restconf-scheme` | `https` | `http` for simulators only |
| `--json-out` | | with `both`, writes `<stem>_restconf.json` and `<stem>_netconf.json` |
| `--debug` | off | per-row stderr stream (may include device config: lab only) |

With `--protocol both`, if `--password` and `--ssh-key` are both given,
RESTCONF uses the password and NETCONF uses the key, with a warning.
