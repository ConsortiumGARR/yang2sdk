# Standards

The IETF documents the generated code implements, and where each one applies.

| RFC | Title | Used for |
| --- | --- | --- |
| [7950](https://www.rfc-editor.org/rfc/rfc7950) | YANG 1.1 | the input language: augment namespaces (§7.17), actions (§7.15), instance-identifiers (§9.13), identityref (§9.10), patterns (§9.4.5), deviations (§7.20.3) |
| [7951](https://www.rfc-editor.org/rfc/rfc7951) | JSON encoding of YANG data | RESTCONF bodies: module-qualified member names (§4), 64-bit integers and decimal64 as strings (§6.1), `empty` as `[null]` (§6.9), identityref `module:identity` (§6.8), instance-identifier encoding (§6.11) |
| [6241](https://www.rfc-editor.org/rfc/rfc6241) | NETCONF | `<get>`, `<get-config>`, `<edit-config>` with `nc:operation`, `test-option` and `error-option` (§7.2), `<lock>` (§7.5), `<commit>`, `<discard-changes>`, `<validate>` (§8.3, §8.6), subtree filtering (§6) |
| [6242](https://www.rfc-editor.org/rfc/rfc6242) | NETCONF over SSH | port 830, username handling (§3) |
| [6022](https://www.rfc-editor.org/rfc/rfc6022) | NETCONF monitoring | `netconf-state/schemas` and `<get-schema>` in `yang-downloader` |
| [6243](https://www.rfc-editor.org/rfc/rfc6243) | With-defaults | the `with_defaults` retrieve parameter |
| [8040](https://www.rfc-editor.org/rfc/rfc8040) | RESTCONF | resource URIs (§3.5.3), RPC input/output (§3.6), POST/PUT/PATCH/DELETE (§4.4–§4.7), `content`, `depth`, `fields`, `with-defaults` (§4.8), error-tags (§7) |
| [8342](https://www.rfc-editor.org/rfc/rfc8342) | NMDA | datastore model behind `content` and `config-filter` |
| [8526](https://www.rfc-editor.org/rfc/rfc8526) | NETCONF NMDA extensions | `<get-data>` with `max-depth` / `config-filter`, `<edit-data>` |
| [8527](https://www.rfc-editor.org/rfc/rfc8527) | RESTCONF NMDA extensions | `/restconf/ds/` datastore resources (referenced, not generated) |
| [7952](https://www.rfc-editor.org/rfc/rfc7952) | YANG metadata | why unknown XML attributes are tolerated |
| [8341](https://www.rfc-editor.org/rfc/rfc8341) | NACM | `access-denied` treated as a device decision by `sdk-verify` |
| [4252](https://www.rfc-editor.org/rfc/rfc4252) §7 | SSH `publickey` authentication | NETCONF SSH keys. OpenSSH certificates follow the IETF draft `draft-ietf-sshm-cert` (not an RFC). |

## Where the protocols differ on purpose

| Topic | NETCONF | RESTCONF |
| --- | --- | --- |
| Depth | server-side `max-depth` with NMDA; otherwise a depth-limited subtree filter built on the client | `?depth=` (server-side) |
| Collection merge | `ListNode.update()` (`operation="merge"`) | none; use `create()` and the entry's `update()` |
| Collection delete | none; delete the keyed entry | `ListNode.delete()` (`DELETE` on the list) |
| Write staging | candidate + validate + commit | none; writes are live |
| `empty` leaf | empty element | `[null]` |
| 64-bit integers | XML text | JSON string |
