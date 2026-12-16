# Safety model

yang2sdk talks to network devices, so its defaults lean towards refusing
rather than guessing. This page lists every guard and where it applies.

## Device load

| Guard | Where |
| --- | --- |
| Navigator reads default to `depth=2`; depth is validated (`1..65535` or `"unbounded"`) before any request | both clients |
| A legacy NETCONF read with a finite depth always carries a subtree filter that stops at that depth; a read that would select a whole subtree is not sent | NETCONF navigators |
| `client.retrieve()` with a finite depth and no filter is refused on legacy NETCONF | NETCONF client |
| `sdk-verify` reads every node at bounded depth and never the datastore root | `sdk-verify` |

!!! danger "Never read the root of a production device"
    An unbounded read of `/restconf/data` or of a whole NETCONF datastore can
    drive a device to 100% CPU and trigger a watchdog reboot. Keep reads
    targeted and bounded.

## Writes

| Guard | Where |
| --- | --- |
| `auto_commit=False`: edits stay in the candidate until you `commit()` | NETCONF |
| `with client:` discards the candidate when the block raises | NETCONF |
| `replace()` refuses a model with unset configuration fields unless `allow_partial=True` | both |
| `client.data` (the RESTCONF datastore root) refuses DELETE, PATCH and PUT | RESTCONF |
| `rollback-on-error` is added only for edits to `running` on devices that support it | NETCONF |
| `plan()` never applies to `running` and never commits | NETCONF |
| `crud` needs `--write` plus a second acknowledgement whenever writes cannot be discarded, writes a snapshot first, holds the lock, and proves restoration by digest | `sdk-verify` |
| `rpc` tier serialises every RPC input without sending; only `--rpc-allowlist` entries are dispatched | `sdk-verify` |

## Authentication and transport

| Guard | Where |
| --- | --- |
| `verify=True` by default: TLS certificates (RESTCONF), SSH host keys (NETCONF) | both clients |
| `verify=False` and `scheme="http"` are explicit opt-outs that always log a warning | both clients |
| No credential → `ValueError` before any connection | both clients, lab tools |
| Explicit password and key together → `ValueError` | NETCONF client, downloader |
| An explicit SSH key disables agent and `~/.ssh` fallbacks | NETCONF client, downloader |
| Usernames must be XML `Char` strings | NETCONF client, downloader |
| `yang-downloader` connects without host-key verification and says so: lab only | downloader |

## Secrets and logs

- Generated packages contain **no** credentials, addresses or CA bundles.
  Credentials are read at runtime from arguments or `DEVICE_*` variables.
- Logged bodies are redacted by key name (`password`, `secret`,
  `passphrase`, `token`, `community`, `psk`, `md5`, `username`, …) and
  truncated.
- RESTCONF bodies are logged only at DEBUG with `log_bodies=True`. NETCONF
  bodies only at INFO.
- RESTCONF exceptions carry the status and error-tag, never the body.

## Build-time guarantees

- YANG errors pyang would report → nothing is written.
- Patterns Python cannot compile → nothing is written.
- An output directory holding a different package → nothing is written.
- Every generated `.py` file is compiled before success is reported.
