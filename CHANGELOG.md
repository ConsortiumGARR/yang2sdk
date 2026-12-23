# Changelog

All notable changes to `yang2sdk` are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning is CalVer
on the release date (`YYYY.M.D`), and breaking changes are allowed and
documented — a date-versioned scheme carries no compatibility promise.

## [Unreleased]

## [2026.12.23] - 2026-12-23

### Added

- **Documentation site.** A Zensical site under `documentation/`, written from
  the source code and verified against the notconf-ietf simulator and the
  SR Linux 25.10.1 tree, covers the pipeline, the generated client API, the
  NETCONF transaction helpers, the lab setups and a CLI reference. It is
  published to GitHub Pages (https://consortiumgarr.github.io/yang2sdk/) by
  `.github/workflows/docs.yaml`, and the package metadata now carries the URL
  as `Documentation`. Zensical is pinned in a new `docs` dependency group, so
  it is never installed with the package.
- **`print(diff)` is readable.** `InstanceDiff` prints one `+`, `~` or `-` line
  per leaf; a node that is removed whole lists the leaves the diff knew of.

### Changed

- **NETCONF diffs follow `ordered-by`.** Leaf-lists used to be compared as
  sequences whatever the model said, so a server returning a system-ordered one
  in its own order was a change that never went away; lists in another order
  were never a change at all. Order now counts only with `ordered-by user`
  (RFC 7950 §7.7.7): a reordered list is a `~` keyed by the list, and the edit
  places entries with `yang:insert` (§7.7.9, §7.8.6). A leaf-list edit no longer
  removes and re-adds the values it keeps. The order is the maps' iteration
  order: maps saved with `model_dump_instances_json()` need `sort_keys=False`.

- **Breaking: NETCONF `reconcile()` is now `apply()`.** It never read the device
  back or converged it; it applies a diff. There is no alias: rename the call
  when you regenerate a client.
- **NETCONF `apply()` locks `running` on a device without `:candidate`**
  (RFC 6241 §7.5, §8.5.1). It used to write unlocked; a denied lock now raises
  before anything is sent.
  Exercised on a lab Groove G30 (lock, dry run, add and remove one leaf); the
  candidate path (edit, validate, commit) on a lab GX G42.
- **NETCONF `plan()` returns a rejection instead of raising it.** The result has
  `ok=False`, the device's reasons in `errors` (always empty before) and the
  XML, which used to be lost. A denied lock or a transport error still raises.

### Fixed

- **NETCONF finite-depth `content="config"` reads asked for state.** On a device
  without NMDA the depth filter listed `config false` nodes in a `<get-config>`,
  which returns configuration only (RFC 6241 §7.1). SR Linux rejected the whole
  read with `unknown-element`. A node with no configuration below it now returns
  `None` without a request. Pinned by
  `::test_netconf_config_depth_filter_names_no_state`.
- **NETCONF finite-depth reads failed on lists with a `mandatory` leaf.** At the
  depth boundary the client asked for the keys alone, then rejected the entries
  for the missing leaf (`Field required`, SR Linux `/system/aaa` and
  `/system/snmp`). Boundary entries now carry their mandatory leaves too. Pinned
  by `::test_netconf_boundary_entries_carry_their_required_leaves`.
  Known limit: SR Linux 25.10.1 returns nothing when any node named in a filter
  is unset, against RFC 6241 §6.2.5, so a finite-depth read there can come back
  empty. Use `depth="unbounded"` on a narrow navigator.
- **NETCONF diffs could remove a container nobody asked to remove.** When the
  last mapped leaf of a container went, the whole container was removed, up to
  the top-level node: with a map of `/demo:top/location` alone, dropping that
  leaf sent `operation="remove"` on `/demo:top`. Only list entries and `presence`
  containers are now removed as nodes (RFC 7950 §7.5.1, §7.8.2); the leaves of
  any other container are removed one by one, which leaves the same
  configuration when the maps are complete. Pinned by
  `::test_a_removal_never_reaches_what_the_maps_do_not_cover` and
  `::test_presence_containers_and_list_entries_are_removed_whole`.
- **NETCONF `PlanResult.xml` was not always what was sent.** It was rendered
  before identityref and instance-identifier values got their wire form and
  prefixes. Pinned by `tests/test_matrix.py::test_plan_xml_is_what_apply_sends`.
- **NETCONF `apply()` (was `reconcile()`) sent every list key twice.** `model_dump_instances()`
  emits the key leaf beside its predicate, and `build_config()` rendered both,
  so a new list entry went out as `<port><name>1</name><name>1</name>…`,
  which is not a valid instance of a leaf. The key is now sent once, from the
  predicate; a predicate and a key leaf that disagree raise `ValueError`.
  Pinned by `tests/test_matrix.py::test_build_config_sends_each_list_key_once`.
- **NETCONF `diff_instances()` asked to remove the key of an entry it kept.**
  An intended map may omit the key leaves, but the running map always has them,
  so they were classified as removals and sent as `operation="remove"` on the
  key. They are no longer removals; a hand-built `Removal` of a key leaf raises
  `ValueError`. Pinned by
  `::test_diff_instances_never_removes_the_key_of_a_kept_entry`.
- **NETCONF diffs failed on a `/` inside a key or leaf-list value.** Paths were
  split on every `/`, so removing the last list entry keyed `ethernet-1/1`, or
  adding `10.0.0.0/8` to a leaf-list, raised before anything was sent. All
  paths now go through the one quote-aware parser. A leaf-list inside a removed
  node is listed in that `Removal.leaves` instead of as a separate `~`. Pinned
  by `::test_diff_and_edit_accept_a_slash_inside_a_predicate`.
- **`content="nonconfig"` reads failed next to a `mandatory` config leaf.** A
  state-only reply does not carry that leaf (RFC 8040 §4.8.1, RFC 8526 §3.1.1),
  but both clients required it (`Field required`, SR Linux `/system`). In these
  reads it is now `None`; every other check, and every other read, is as strict
  as before. Pinned by
  `::test_netconf_nonconfig_read_tolerates_absent_mandatory_config` and
  `::test_restconf_nonconfig_read_tolerates_absent_mandatory_config`.
- **NETCONF `content="nonconfig"` lost list keys and leaked configuration.**
  Reading a list or one of its entries directly dropped the keys (SR Linux
  `/interface`), and `client.data.retrieve()` returned configuration too on a
  device without NMDA.

## [2026.12.15] - 2026-12-15

### Added

- **`yang-downloader` asks for what `.env` does not provide.** At a terminal it
  prompts for the device IP, name, release, NETCONF port (default 830, RFC 6242
  §3), username and password (`getpass`, never echoed); `.env` values are not
  asked again. Without a terminal a missing IP/name/user is still an exit-2
  error, so CI never blocks on a read. `NETCONF_PORT` is no longer required (it
  defaults to 830) and is rejected if it is not an integer.
- **`yang2sdk --release`.** The package used to be `<device>_0_0_0` unless you
  knew to pass `--device-version` (kept as an alias). The downloader now writes
  `<yang-dir>/device.json` with the device name and release, and the compiler
  uses it when the device matches (precedence: `--release` > `device.json` >
  `$DEVICE_VERSION` scoped to `$DEVICE_NAME`). With none of those at a terminal,
  `yang2sdk` asks for the device name and release; an empty answer means
  `0.0.0`. Pinned by `tests/test_cli_prompts.py`.

### Changed

- **NETCONF replies are logged at INFO.** The generated client's INFO lines now
  carry the redacted request and reply XML (`NETCONF request <op>: <xml>`,
  `NETCONF reply <op> (<T>s, <N> bytes): <xml>`, 64 KB cap) instead of a
  bodiless summary pair, so an operator at the default level sees what the
  device answered. DEBUG is left to ncclient's own transport-buffer logs.

- **NETCONF `plan()` / `reconcile()` no longer read the whole node to check
  the candidate.** Each call fetched candidate and running in full and
  compared them. When the call takes the candidate lock itself, the lock is the
  proof (RFC 6241 §7.5: a candidate holding uncommitted changes cannot be
  locked), so nothing is read; one `<discard-changes>` is sent after the lock
  for servers that grant it anyway — pending changes left by another session
  are then dropped instead of refused. Under a lock the session already held
  (`with client:`, `lock()`) nothing is checked or discarded: edits the
  session staged earlier are its own, so `reconcile()` commits them with the
  diff and `plan()` discards them with the staged plan (both used to refuse).

### Fixed

- **NETCONF `instance-identifier` leaves are now held in one form and sent in
  the XML one.** They were plain strings: written as given and read back with
  the device's prefixes. The JSON form (RFC 7951 §6.11:
  `/ne:ne/shelf[shelf-id='1']`, only the leftmost node qualified) went into the
  XML payload unchanged, where RFC 7950 §9.13.2 requires every node and key
  qualified (`/ne:ne/ne:shelf[ne:shelf-id='1']`) with declared prefixes; a
  Groove G30 refused a `services/CRS` `<src-tp>` with `bad-element`. As for
  identityrefs, the models now hold the RFC 7951 form whatever the transport:
  - **on read**, the XML form is rewritten using the reply's own prefixes, so a
    server choosing prefixes other than the module names round-trips;
  - **on assignment**, an XML-form value with module-name prefixes is
    canonicalized (`canonical_instance_identifier`), so a value copied from a
    device compares equal to the one read back;
  - **on write**, every edit (including the model-free `build_config` plan,
    where the values are often list keys), rpc input and subtree filter is
    rewritten to the XML form. The plan builder cannot tell such a value from a
    string, so the compile-time `INSTANCE_IDENTIFIER_NODES` lists the wire path
    of every instance-identifier leaf (typedefs, `uses`, `choice`, augments and
    rpc input/output resolved). Subtree filters now also get their prefixes
    bound, which identityref keys needed too;
  - `bind_module_prefixes` split each value at its first `:`, so
    `/ne:ne/...` yielded the prefix `/ne`: every QName of the value is now bound;
  - **list entries keyed by an instance-identifier** are found in the reply
    again (`key_text_matches`): the navigator's RFC 7951 key was compared
    lexically with the device's XML text, so a just-created cross-connect read
    back as `None` (`test_instance_identifier_keyed_entry_is_found_in_the_reply`).

  Behaviour change: a NETCONF read of an instance-identifier returns the
  RFC 7951 form instead of the device's text. A value that is not an absolute
  instance-identifier with a qualified leftmost node (positional predicates,
  an unknown prefix) is left unchanged. Pinned by
  `tests/test_matrix.py::test_instance_identifier_nodes_are_listed_by_their_wire_path`,
  `::test_instance_identifier_value_conversions`,
  `::test_instance_identifier_reads_and_assignments_hold_the_rfc7951_form`,
  `::test_instance_identifier_edit_rpc_and_filter_send_the_xml_form` (bytes
  after ncclient wraps the operation) and
  `::test_instance_identifier_prefixes_bind_and_survive_the_rpc_wrapper`.
- **NETCONF `plan()`/`reconcile()` failed with `lock-denied` inside
  `with NetconfClient(...)`.** `__enter__` locks the candidate and both methods
  locked it again; RFC 6241 §7.5 makes the server refuse a lock already held by
  any session, the requester included, so the client was denied by its own
  lock. `lock()` is now re-entrant per session (a held datastore is not
  re-locked), `unlock()` of a datastore the session does not hold is a no-op,
  and `plan()`/`reconcile()` release only a lock they acquired themselves.
  Pinned by `tests/test_netconf_locking.py`.
- The root picker looked for modules in `temp/yang_modules/` instead of
  `temp/yang_modules/$DEVICE_NAME` when `--device` was omitted, although the
  compiler itself already defaulted `--device` to `$DEVICE_NAME`.
- **`yang-downloader` saved modules without the submodules they `include`.**
  It fetched only the names listed in `netconf-state/schemas`, and a server
  need not list submodules there: `ghcr.io/notconf/notconf-cisco-xr:762`
  lists 0 of its 433, while `<get-schema>` (RFC 6022 §3.1) serves every one.
  Each module with an `include` was therefore saved uncompilable (pyang
  `MODULE_NOT_FOUND`), which is what turned the four nightly cisco-xr shards
  red from 2026-11-18. The downloader now follows the `include` closure
  (nested includes too, RFC 7950 §7.1.6), forwards a `revision-date` when the
  include names one, and counts an unfetchable submodule as a failure.
  Measured on that image: 433 submodules added, 0 failed. Pinned by
  `tests/test_matrix.py::test_downloader_fetches_included_submodules_the_schema_list_omits`.
  The nightly could go red on an unchanged commit only because every shard
  pulled a moving tag (the one `digest` in `matrix.json` was never read); all
  11 notconf images are now pulled by digest, `compose.yaml` names the same
  references, and the refresh procedure is in `tests/notconf/PINNED.md`.
- **`yang-downloader` fetched every undated module twice.** The schema list has
  one entry per format (yang, yin); dated modules were collapsed by name,
  undated ones were not, so each was requested and written twice and counted
  twice in "N saved".
- **Generated clients raised `PydanticDeprecatedSince211`.** The RESTCONF choice
  validator and both transports' `replace()` completeness guard read
  `model_fields` off the *instance*, deprecated in pydantic 2.11 and removed in
  V3, so every published client would break on a pydantic V3 upgrade (and a
  test run printed ~100 warnings). They read it off the class now, and the
  suite fails on any `PydanticDeprecationWarning` (`filterwarnings` in
  `pyproject.toml`), so a template cannot reintroduce one silently.
- **Dependencies with published advisories.** `uv.lock` moved `cryptography`
  48.0.0 → 51.0.1 (CVE-2026-69247, CVE-2026-69248, CVE-2026-69249,
  GHSA-537c-gmf6-5ccf), `urllib3` 2.7.0 → 2.8.1 (CVE-2026-97687,
  CVE-2026-97688, CVE-2026-97689), `certifi` 2026.5.20 → 2026.11.20
  (CVE-2026-144304) and `lxml` 6.1.3 → 6.2.1 (upstream security fixes for
  GHSA-59qx-3jjv-x996), plus every other lock entry to its latest release
  (`ncclient` 0.7.2, `paramiko` 5.1.0, `pydantic` 2.14.4, …). `pip-audit`
  over the lock now reports no known vulnerability. ncclient 0.7.2 adds an
  `auth_handler` parameter to `SSHSession._auth`; the key-passphrase-as-password
  fallback documented in the credential contract is unchanged, re-verified by
  `test_ncclient_tries_the_key_passphrase_as_a_password_after_key_failure`.
- **Gate tools bumped:** `ruff` 0.17.7, `pyrefly` 1.5.3, `ty` 1.4.0. ty 1.4.0
  renamed `unresolved-import` and reports the stub-less `from lxml import etree`
  as `missing-module-member`; the 34 suppressions were renamed accordingly.

## [2026.11.2] - 2026-11-02

### Added

- **NETCONF diff / plan / reconcile.** `NetconfClient.diff_instances(running_map, intended_map)`
  classifies two `model_dump_instances()` maps into `{+, ~, -}`. Leaf-lists are
  compared as ordered sequences (any difference — reorder, add, remove — is one
  `~` keyed by the leaf-list node); `-` is collapsed at diff time to the highest
  wholly-removed node and carries `Removal.kind` (`leaf`, `container`,
  `list-entry`), so `plan()` and `reconcile()` need only the diff. `plan()`
  builds one surgical `<config>`, returns it on `PlanResult.xml` and dry-runs it:
  `<test-option>test-only</test-option>` when `:validate:1.1` is advertised
  (RFC 6241 §7.2 permits `<test-option>` only with 1.1; §8.6.4.1 adds
  `test-only`), otherwise candidate staging + `<validate>` +
  `<discard-changes>` (locking first and refusing a candidate that already
  differs from running), otherwise message-only with `ok=None`. A plan never
  applies to running and never commits, even with `auto_commit=True`.
  `reconcile()` sends the same bytes and commits by default. `edit()` gained
  `test_option=` and a per-call `commit=` override. Pinned by
  `tests/test_matrix.py::test_diff_instances_classifies_and_collapses`,
  `::test_build_config_emits_one_surgical_edit`,
  `::test_plan_prefers_test_only_and_never_commits`,
  `::test_plan_falls_back_to_candidate_and_refuses_a_dirty_one` and
  `::test_reconcile_commits_even_when_auto_commit_is_false`.
- **`client.data.retrieve()` fetches all compiled config in one RPC.**
  `client.data.retrieve(content="config", depth="unbounded", fields=[...])`
  sends one multi-root subtree filter naming only compiled top-level nodes, so
  `Data.from_xml()` never sees a module this client was not compiled for.
  `fields` entries are `module:root[/child...]`, grouped by root; `fields=None`
  selects every compiled root with its whole subtree. `Data.model_dump_instances()`
  with no path flattens all roots to absolute instance-identifiers. Relative
  `node.retrieve(fields=[...])` now resolves a field by Python name or YANG name
  and raises on an unknown one instead of silently selecting nothing. Pinned by
  `tests/test_matrix.py::test_data_retrieve_sends_one_multi_root_filter` and
  `::test_node_retrieve_fields_accept_yang_and_python_names`.

- **NETCONF navigators can render their own instance-identifier.**
  `nav.instance_identifier()` returns the node as RFC 7950 §9.13 defines it,
  encoded with the module-name qualification of RFC 7951 §6.11: the leftmost
  node is always qualified, a later node only when its defining module differs
  from its parent's, and a list entry carries one predicate per key in key
  order. For example
  `client.data.ietf_interfaces_interfaces.interface("ge-0/0/0").ipv4.address("10.0.0.1").instance_identifier()`
  is `/ietf-interfaces:interfaces/interface[name='ge-0/0/0']/ietf-ip:ipv4/address[ip='10.0.0.1']`
  (the RFC 7951 §6.11 example shape, verified on a fresh compile of the IETF
  modules). Key values are rendered in their YANG lexical form — a boolean key
  is `true`/`false` (§9.7.2), an enumeration key is its YANG name — the
  generated enum's value, not its Python member name (§9.6.4) — and quoted
  with single quotes, or double quotes when the value contains a
  single quote; a value containing both cannot be represented, because
  §14's `quoted-string` has no escape mechanism, so it raises instead of
  emitting a string that parses as a different path. A datastore root, a list
  *collection* and an rpc/action node raise: none of them is an instance node
  (§9.13, §7.15). The module map comes from the compile-time
  `MODULE_NAMESPACES` (hoisted to module scope in `session_manager`), not from
  `client.module_namespaces`, because which module a compiled node belongs to
  is a schema fact while the client's map is overlaid with the peer's `<hello>`.
  NETCONF-only on purpose: RESTCONF addresses nodes by a resource URI
  (RFC 8040 §3.5.3), which is not an instance-identifier. Pinned by
  `tests/test_matrix.py::test_instance_identifier_names_each_node_by_its_defining_module`.
- **NETCONF models can flatten themselves to an instance-path map.**
  `model.model_dump_instances("/tid:system")` returns
  `{instance-identifier: value}` for every populated leaf and leaf-list entry
  under that model, and `model_dump_instances_json()` returns the same map as
  JSON (keys sorted by default). The path uses the same RFC 7950 §9.13 /
  RFC 7951 §6.11 encoding as `instance_identifier()`: module qualification at
  each module boundary, one predicate per list key in `key`-statement order
  (not field-declaration order), and `[.='value']` for a leaf-list entry. This
  is the comparison primitive for intent-vs-running: two models of the same
  subtree flatten to dictionaries that can be diffed key by key without
  field-order, list-order, or absent-optional-node noise. `content` matches
  `model_dump`'s `config`/`all`/`nonconfig` filter;
  `exclude_unset`/`exclude_none` (both default true) keep only the values
  actually present, and `exclude_defaults` (off by default, matching pydantic)
  drops a value equal to the YANG `default`, so an intent model and a
  with-defaults `report-all` read compare equal when neither side configured
  that leaf. A keyless list entry has no RFC 7950 §9.13
  instance-identifier, so it raises rather than collapsing entries under one
  path; `content="config"` excludes state-only keyless lists. Pinned by
  `tests/test_matrix.py::test_model_dump_instances_flattens_a_model_to_instance_paths`.
- **NETCONF models can be rebuilt from that instance-path map.**
  `Model.model_validate_instances(instance_path, mapping)` and
  `model_validate_instances_json()` invert the dump: they parse the same
  RFC 7950 §9.13 syntax (quoted values may contain `/`, `[` or `]`), resolve
  each segment to a field by YANG name and module (RFC 7951 §6.11), fill a
  list entry's key leaves from its predicates, and pass the assembled tree to
  `model_validate`, so constraints, choices and required fields still apply.
  The map is an intent fragment, not a complete datastore: a missing mandatory
  leaf fails validation, an empty container (including a presence container
  with no leaves) cannot be represented, and list/leaf-list order follows the
  map's iteration order — use `model_dump_instances_json(sort_keys=False)` when
  `ordered-by user` order must survive a JSON round-trip. Pinned by
  `tests/test_matrix.py::test_model_validate_instances_rebuilds_the_model_from_the_map`.

### Changed

- **A NETCONF module's namespace map is declared once per file instead of on
  every model class.** Every class used to carry an identical `nsmap=`, because
  the template believed pydantic-xml *replaces* a parent's map; it merges
  (`BaseXmlModel.__init_subclass__`: `dict(parent_nsmap, **nsmap)`, unchanged
  between the 2.21.0 floor and 2.22.0), so one intermediate `_ModuleBase` (and
  `_ModuleRpcBase` for RPC envelopes, which derive from `NetconfXmlModel`) now
  carries it for the whole file. Measured on the G30 client: 7.50 MB → 5.67 MB
  for `ne.py` alone, 1.9 MiB across `data_models/`, with `__xml_nsmap__`, the
  wire element QName and `to_xml()` bytes unchanged for all 1358 classes.
  `--check-model-gaps` no longer counts the new base classes as models. A module
  that imports `ietf-netconf` also stopped emitting `"nc"` twice in one literal.
  Pinned by
  `tests/test_matrix.py::test_netconf_declares_the_module_nsmap_once_and_models_inherit_it`.
  Writing this entry also exposed a date-dependent release rehearsal: on the day
  a release is cut, `test_the_real_changelog_becomes_releasable_once_the_version_is_promoted`
  derived that release's own version and `promote` refused the duplicate. It now
  freezes the clock and treats every documented version as taken.

### Fixed

- **`:validate:1.1`-only devices were reported as having no validation.**
  `has_validate` matched only `urn:...:validate:1.0` exactly, so a device that
  advertised 1.1 alone was treated as unvalidatable. It is now true for either
  version (1.1 extends 1.0), and the new `has_validate_1_1` gates
  `<test-option>test-only</test-option>`, which RFC 6241 §8.6.4.1 adds in 1.1
  and §7.2 permits only with 1.1.
- **The aggregate `Data` model could not be rebuilt from XML.** Its module
  aliases were imported only under `TYPE_CHECKING`, so the first
  `Data.from_xml()` raised `PydanticUndefinedAnnotation: name '_m_<module>' is
  not defined`. The aliases are now bound at runtime with
  `importlib.import_module` — not `from . import <name>`, which returns an
  existing package attribute (the `element` callable, for a YANG module named
  `element`) instead of the submodule — and the compiler's aggregate-annotation
  guard recognises that assignment as a module binding rather than an object.
- **The release pipeline no longer fails a good publish while PyPI's index
  catches up.** `verify-published` ran `uv pip install "yang2sdk==<version>"`
  once, seconds after `publish` returned, so a tag could go green on build and
  upload and then red with `no version of yang2sdk==<version>` — measured on
  `v2026.10.27` (run `40508021728`), where both artifacts were stored by
  12:59:52Z and the install resolved at 13:00:01Z. The step now retries (six
  attempts, 15 s apart) and passes `--refresh-package yang2sdk`, because
  `setup-uv` restores `~/.cache/uv` between runs and a cached simple-index page
  for this project can predate the upload, which would make an unrefreshed retry
  fail identically every time. The version now also reaches the shell through
  `env:` with an empty-output guard, so an unset `build.outputs.version` fails
  loudly instead of being installed as `yang2sdk==`. Replayed offline with
  stubbed `uv`/`sleep` (success after two failures, and a bounded six-attempt
  refusal) and once against real PyPI; pinned by
  `tests/test_release_script.py::test_the_install_waits_for_the_index_to_list_the_release`
  and `::test_a_stale_cache_cannot_make_every_attempt_idempotently_fail`.

## [2026.10.27] - 2026-10-27

### Changed

- **Finite-depth NETCONF reads no longer ask the device for a whole subtree.**
  Legacy NETCONF (no `:nmda:1.0`) has no server-side `depth`, so the generated
  client now builds an RFC 6241 subtree filter that stops at the requested
  level: leaves/leaf-lists at the boundary survive, keyed lists keep their keys
  (the addressability exception), and boundary containers and keyless lists are
  omitted because an empty element is a selection node and would fetch the
  whole subtree (RFC 6241 §6.2.1/§6.2.4). A filter that would collapse to the
  target itself is **not sent**: the caller gets a RESTCONF-shaped skeleton
  (empty container model, `[]` for a keyless list, path keys for a keyed list
  item) plus a warning, instead of a silent whole-subtree read. NMDA keeps
  `max-depth` (RFC 8526 §3.1.2) and RESTCONF keeps `?depth=` (RFC 8040 §4.8.2);
  both still prune the reply locally. `depth=1` is valid; only `bool`, zero,
  negative, non-numeric, `None`, and values above 65535 are rejected, before any
  transport work. `content="nonconfig"` now keeps the keys of a config list, so
  state entries remain addressable. A server that ignores the filter can still
  put extra bytes on the wire; the local pruner bounds the model but cannot undo
  the transfer. A non-boundary container whose only kept child is on the
  boundary is omitted rather than sent empty, so a full read pruned to the same
  depth may retain it as an empty shell; the limited read is a subset, never a
  superset. `sdk-verify` reports a skeleton as a skip, never as a validated
  read, so zero-wire coverage cannot look green. A direct
  `NetconfClient.retrieve(depth=N)` on legacy NETCONF with no subtree filter now
  raises instead of silently issuing a whole-datastore read; generated
  navigators always pass one, and `depth="unbounded"` remains the explicit
  escape hatch. Pinned by
  `tests/test_matrix.py` depth-filter, skeleton, pruner, validation, and
  key-preservation tests plus
  `tests/test_sdk_verify_debug.py::test_skeleton_reads_are_skips_not_coverage`.

- **A generated client is now emitted once, as one installable project, instead
  of twice.** The tree is `<output-dir>/<device>_<os-version>/` (the project:
  `pyproject.toml`, `README.md`, `MANIFEST.yang-revisions.json`) with the
  importable package at `<project>/src/<device>_<os-version>/`. Before, the same
  modules were written flat at `--output-dir` (so the lab harness could
  `import temp.<proto>_clients.<device>`) and copied again into
  `<output-dir>/<device>_<os-version>/` (so pip could install it): two trees
  that could drift, an sdist that needed a hand-written exclude to ship one,
  and a generated README whose install line `uv add path/to/<package_name>`
  named a directory with no `pyproject.toml` — measured, `uv build` refused it
  with "does not appear to be a Python project". Consumers that imported the
  flat copy (`sdk-verify`, the lab fixtures, `--check-model-gaps`) now resolve
  the package through `yang2sdk.layout`, which accepts the container, the
  project or the package itself. Two consequences are deliberate:
  `--output-dir` is a **container for exactly one** client, so a compile that
  finds a different package (or a pre-`src/` flat copy) already there is
  refused with a message naming it rather than deleted — and a recompile drops
  a previous run's `data_models/`/`data_navigators/` module files, so an orphan
  model cannot ship in the wheel. The generated README's install line is now
  true as written.

### Fixed

- **A NETCONF read no longer builds the whole YANG model graph before it can
  parse the reply.** `NetconfXmlModel.from_xml`/`from_xml_tree` called
  `rebuild_model_and_dependencies`, which walks and builds *every* model class
  reachable from the target, and `prune_xml_tree_to_depth`/`prune_xml_to_content`
  called it again once per recursion level. Measured on the G30 tree: 1355 model
  classes / ~30k fields, 34s cold, while the device's reply arrived in 0.1s.
  Both paths are now payload-driven: pydantic-xml asserts that a field's model
  has a serializer before it walks a parent's fields
  (`ModelDeserializer.deserialize` / `ModelSerializer.serialize` in
  `pydantic_xml/serializers/factories/model.py`) even when the element/value is
  absent, so a model's *direct* children are still built — but nothing deeper
  is built unless the payload actually carries that element. Same reply, same
  tree: 10 classes / ~4s, and the full graph is only built by a full-tree read
  that carries it. `to_xml`
  gets the same treatment, driven by the instance's populated fields instead of
  the class graph. The pruning helpers are now pure metadata walks and never
  trigger a schema build. `rebuild_model_and_dependencies` is unchanged and
  still available as the explicit whole-graph build (`--check-model-gaps` uses
  it). Pinned by
  `tests/test_matrix.py::test_from_xml_builds_only_the_models_the_payload_instantiates`
  (an absent grandchild must stay unbuilt) and
  `::test_payload_driven_build_matches_the_whole_graph_build` (the lazy path
  produces an identical `model_dump`).

- **An invalid XML-Schema `pattern` now explains itself, and a pattern Python
  cannot compile fails generation instead of the caller's first assignment.**
  `yang2sdk --protocol netconf --device g30` refused the entire client with
  libxml2's `syntax error in pattern … line 6` and nothing else: G30's
  `coriant-rpc@2021-01-20.yang:533` ships a negative lookahead, which XML Schema
  regular expressions do not have (RFC 7950 §9.4.5), so pyang rejects the model
  even though Python's `re` accepts the expression. The refusal now states the
  cause and names the escape hatch, and `--ignore-error PATTERN_ERROR` keeps the
  constraint rather than dropping it — the IR reads the `pattern` statement
  itself, not pyang's aborted type spec. The same walk now compiles every
  pattern before anything is written: `\p{IsBasicLatin}` / `\i` / `\c` are valid
  XML Schema and invalid Python, and previously produced a client that
  generated, installed and imported cleanly and then raised `re.error` on the
  first value assigned to the leaf — in the consumer's project, from generated
  code. Such a model is refused up front, naming the module:leaf and pointing at
  a deviation module (RFC 7950 §7.20.3). Pinned by four tests: the refusal
  cites the RFC and the flag, the opt-out keeps the emitted pattern (and it
  compiles), both protocols refuse an untranslatable pattern, and the suggested
  `deviate replace` actually generates the client.

- **A NETCONF read dump now takes `content=` and no longer serialises the whole
  YANG schema.** `NetconfBaseModel` had no content-aware dump, unlike the
  RESTCONF base, so `model_dump(content="config")` raised
  `TypeError: unexpected keyword argument` on every generated NETCONF model and
  `model_dump_json(indent=4)` emitted the complete schema: every node the device
  did not return as `null`, plus every YANG `default` materialised into a value
  that was never on the wire. Measured on the G30 `ne` model, a reply carrying
  two leaves dumped 16 `null`s out of 23 fields. Both `model_dump` and
  `model_dump_json` now prune by the same `is_config` rule the RESTCONF base and
  the NETCONF XML layer already use (RFC 8040 §4.5.2 / RFC 8526 §3.1.2), and a
  content-scoped dump omits the `nc:operation` attribute (RFC 6241 §7.2), which
  is metadata rather than resource contents. `content="all"` is unchanged — the
  plain pydantic dump, byte-identical to before on a generated sample — and
  `exclude_unset`/`exclude_none` still apply on top. Like the RESTCONF base,
  `model_dump` now defaults to `mode="json"` and `by_alias=True`, so an
  unqualified `model_dump()` yields JSON-encodable values (enum members as their
  values) instead of Python objects.
  `sdk-verify`'s `_dump_config` no longer needs a NETCONF `TypeError` fallback
  for this. Pinned by
  `tests/test_matrix.py::test_netconf_model_dump_takes_content_and_prunes_like_restconf`.

## [2026.10.22] - 2026-10-22

### Fixed

- **Generated `data_models/__init__.py` no longer annotates fields with a bare
  module stem.** The aggregate imports each module under `TYPE_CHECKING` and
  annotates top-level fields as `<module>.<Class>`, but pydantic evaluates
  those annotations when it creates `Data` / `Operations`. A stem that also
  names something at runtime — a builtin (`license@2015-08-25.yang` resolved to
  the builtin `_Printer`) or one of the template's own imports (`element` in
  NETCONF, `Field` in RESTCONF) — produced an `AttributeError` that pydantic
  does not defer, so the package parsed and still could not be imported.
  `_validate_generated`'s `compile()` check cannot see that. Every module is
  now imported as a uniquified `_m_<stem>` alias: undefined at runtime, so the
  annotation defers exactly as an ordinary cross-module reference does, and
  still the real module to a type checker. Field names, navigator attributes
  and per-module file names are unchanged. `_validate_generated` additionally
  AST-checks the aggregate for the old shape, so generation fails instead of
  shipping a broken package — without importing generated code, since the
  NETCONF client needs `lxml`/`ncclient`, which are not base dependencies.
  Pinned by `test_module_names_colliding_with_runtime_names_still_import` (all
  three names, both protocols) plus the alias and guard unit tests.

- **`release.yaml`'s post-publish version check compared against a literal.**
  Run 39585230260 on `v2026.10.21` published correctly and then failed its own
  check with `expected version {{ needs.build.outputs.version }}`: the `case`
  pattern was written inline, one `$` short of an expression, so GitHub
  substituted nothing and bash matched the version string against that text.
  The expression now arrives through the step's `env:`, and an empty `EXPECTED`
  fails loudly — `*""*` matches every string, which had turned an unresolved
  `needs` output into a vacuous pass. Two tests pin it: every workflow string
  is scanned for a GitHub context missing its `$` (named contexts only, so
  docker's `--format '{{.Names}}'` stays legal), and the version check must
  compare against `env` rather than an inline expression.

## [2026.10.21] - 2026-10-21

### Added

- **SSH public-key and certificate authentication for NETCONF.** Generated
  `NetconfClient` accepts `key_filename` (one path or a sequence) and
  `passphrase` as alternatives to `password`; the environment names are
  `DEVICE_SSH_KEY` / `DEVICE_SSH_KEY_PASSPHRASE`. An OpenSSH user certificate is
  passed with the conventional `<private-key>-cert.pub` name — paramiko strips
  the suffix to load the key and attaches the certificate, so either member of
  the pair works; the adjacent private key must exist. With a key configured,
  the account password is never placed in ncclient's single SSH `password`
  slot: that slot carries the key passphrase (or nothing for an unencrypted
  key), because paramiko rejects an unencrypted key when a password is
  supplied. ncclient may still try an encrypted key's passphrase as a password
  if public-key authentication fails; the client logs a warning naming that
  dependency behaviour, and an unencrypted key avoids it. `yang-downloader`
  reads the same names, and `sdk-verify` adds
  `--ssh-key` / `--ssh-key-passphrase` for `--protocol netconf`. The credential
  contract still fails closed: a username plus a password **or** a key is
  required before any transport work, and an explicit key disables ncclient's
  agent and `~/.ssh` fallbacks, so a nonexistent or unauthorized key raises
  instead of silently authenticating as another identity. The *method* is RFC
  4252 §7 `publickey`; the OpenSSH certificate encoding itself is an IETF
  Internet-Draft (`draft-ietf-sshm-cert`), not an RFC.

### Fixed

- **Credentials resolve by source, not field by field.** An explicit
  `password` was silently ignored whenever `DEVICE_SSH_KEY` was exported, so a
  caller asking for password auth got key-only auth; an explicit key could also
  inherit an unrelated `DEVICE_SSH_KEY_PASSPHRASE` and become unusable. An
  explicit password now suppresses the environment key pair, an explicit key
  suppresses `DEVICE_PASS` and only takes an explicit passphrase, both explicit
  values are rejected as ambiguous by the generated client and
  `yang-downloader`, and when neither is explicit a set environment key wins
  over `DEVICE_PASS` with a logged warning. `sdk-verify` mirrors the rules but
  warns and uses the key for NETCONF when both are explicit, so `--protocol
  both` can pair a RESTCONF password with a NETCONF key.
- **Encrypted-key documentation no longer claims "key only" authentication.**
  The account password is not placed in ncclient's password slot, but ncclient
  does try an encrypted key's passphrase as a password when public-key auth
  fails (`SSHSession._auth`). The templates, `AGENTS.md`, `SECURITY.md`,
  `docs/usage.md`, and the README now say exactly that, warn when a passphrase
  is supplied, and pin the dependency behaviour in a test.
- **The SSH auth tests are hermetic and parse real key material.**
  Credential tests now clear every environment name before asserting, so a
  developer's `.env` cannot make the suite pass or fail differently from CI.
  New tests generate an unencrypted key, an encrypted key, and a CA-signed
  OpenSSH certificate with `ssh-keygen` and load them through
  `paramiko.PKey.from_path`.
- **The README no longer says CRUD is not automated in CI.** CRUD runs in the
  non-blocking SR Linux job; it is not part of the notconf simulator matrix.
- **NETCONF usernames are validated against XML's `Char` production.** RFC 6242
  §3 forwards the SSH username to NETCONF unchanged and RFC 6241 §2.2 defines
  it as XML text, but the generated client and `yang-downloader` accepted any
  Python string and relied on the server to drop an unrepresentable name. Both
  now fail closed before connecting.
- **`yang-downloader` now exits non-zero when extraction fails.** `download_all()`
  returned a failure count, but `main()` ignored it, so an authentication error
  or a total `get-schema` failure printed `CRITICAL SYSTEM ERROR` and still
  exited 0 — a CI or script step saw success.
- **`sdk-verify` reports a failed connection without a traceback.** An
  unauthorized key now prints one actionable `sdk-verify: netconf connection
  failed: ...` line instead of an ncclient stack trace.

## [2026.10.16.1] - 2026-10-16

### Removed (breaking)

- **`yang2netconf` and `yang2restconf` are gone; `yang2sdk --protocol` replaces
  both.** They were the same program with a hardcoded transport, so a third
  transport would have meant a third copy of twelve flags. Every flag except
  `--protocol` forwards verbatim to `cli.compiler.run_compiler`, which is how the
  two surfaces are kept from drifting. `--protocol netconf` is the literal
  replacement for `yang2netconf`; `--protocol restconf` for `yang2restconf`.
  `ci-srl.yaml` was updated in the same change, so the blocking lab job
  compiles through the new entry point.

### Added

- **Interactive root-module picker.** `run_compiler` needs *root* modules — the
  ones pyang is told about directly, because pyang expands an `augment` only
  when the augmenting module is also named (RFC 7950 §7.17) — and picking them
  was the last hand-fed step in the pipeline. Omit `--roots` and the modules
  that actually declare top-level data **or** operations are proposed (38 of 357
  on an SR Linux tree, including both roots `ci-srl` compiles). `ietf-netconf*`
  transport RPCs are excluded, since compiling them is how a G30 tree ended up
  with 18 of 19 top-level navigators being protocol plumbing; an
  `ietf-netconf*` module that also carries data stays a candidate, because that
  data is the device's. `--list-roots` prints and exits. With no TTY (CI) and no
  `--roots`, it exits 2 with the candidates on stderr rather than blocking on a
  read that will never come. Cost is the same as the step it replaces: 16.7s for
  38 numbered rows, against 15.3s for `pyang -f tree`'s 18,604 lines to read by
  hand. **No `--yes`** — it meant "compile everything suggested", which on SRL
  compiles three competing interface models with nothing in the output saying
  which one the device populates.
- **`yang2sdk --version`.** Reads `importlib.metadata`, so it cannot report a
  version the installed package does not carry. This is what the release
  workflow asserts after installing the published wheel from PyPI.
- **`## Trust protocol` in `AGENTS.md`.** Agents operate at Trust 0: every
  assertion is a claim requiring proof from source or demonstration. Stated as a
  principle rather than a procedure, because procedures get satisfied on paper.

- **`yang2sdk --version`.** Reads the installed distribution's metadata via
  `importlib.metadata`, so it reports what is actually installed rather than a
  string compiled into the source. Every release after `2026.10.16` is checked
  with it against the artifact pulled from PyPI, which is what makes a console
  script missing from the wheel a release-time failure instead of a user's.
- **`scripts/changelog.py` and `scripts/release.py`.** The release procedure was
  five hand-run steps with a hand-typed tag and a hand-typed version, and it
  failed on its first use: `v2026.10.16.1` was pushed one commit before the bump
  landed and the build died on `tag ... implies 2026.10.16.1 but pyproject.toml
  says 2026.10.16`. Both numbers are now derived from a single source of truth —
  the version from the date plus what PyPI already holds, the tag from the
  version — and every way the release can go wrong is checked before anything is
  pushed. The version derivation reports each candidate it skipped and *why*, so
  a collision with a movable tag is distinguishable from one with a permanent
  PyPI filename.
- **A changelog gate, enforced twice.** `CHANGELOG.md` must carry a non-empty
  `## [<version>]` section whose date matches the CalVer version, and
  `## [Unreleased]` must be empty. `release.py` applies it before tagging and
  `release.yaml` re-applies it in the build job, so a tag pushed around the
  script is still refused. Subheadings do not count as entries: `### Added` alone
  is a promise, not a release note.
- **`verify-published` and `github-release` jobs.** The first installs the
  published wheel *from PyPI* — no `checkout` step, so it cannot be satisfied by
  the source tree — checks `yang2sdk --version`, generates a client from a
  one-container module and imports it. The second creates the GitHub Release from
  the same changelog section, so the page and the repository cannot drift.
- **Dependabot**, weekly and grouped, for `uv` and `github-actions`.

### Changed

- **A compile that pyang rejects now refuses to generate.** pyang prints
  errors, calls the emitter anyway, and only exits non-zero afterwards, so the
  same run wrote a complete client *and* reported failure — misleading in both
  directions. Measured: a `confirmation` statement produced models byte-identical
  to a clean compile with exit 1. Both emitters now check before writing, so a
  refused compile leaves no directory behind and announces nothing. The check
  mirrors pyang's own filtering (`--ignore-errors`, per-tag `--ignore-error`, and
  `implicit_errors=False`, which keeps errors from imported-but-unnamed modules
  out of the failure set) and distinguishes warnings from errors by `err_level` —
  without that, SR Linux's 43 warnings looked like 43 failures.
  `--ignore-error` remains the documented escape hatch.
- **NETCONF honours `content=` client-side.** `content="nonconfig"` is not
  expressible over legacy NETCONF: RFC 6241 §7.7 defines `<get>` as state *and*
  running configuration, with no state-only read, so a legacy nonconfig read
  arrives with config mixed in. `prune_xml_to_content` now applies the rule
  RESTCONF already used, so the two transports agree;
  `test_netconf_and_restconf_content_pruning_agree` compiles one module for both
  and compares which paths survive, so they cannot drift. Two corrections found
  by demonstration: testing `is_config` on complex nodes deleted a state-only
  container whole (YANG inherits `config true` onto containers per RFC 7950
  §7.21.6, even when every child is `config false`), and treating a *missing*
  `is_config` as state deleted every RPC input, so every RPC reached the device
  with an empty payload.

- **Releasing is two commands and a review.** `--bump` writes the notes, derives
  the version, re-locks and commits on a branch; after the merge, the bare
  invocation derives the tag and pushes it. The split is forced: the ruleset
  requires a pull request for `main`, and the bump is the commit the tag will
  name, so it is the step that deserves the review. `release.py` previously did
  both in one run, which could never succeed on this repository.
- **`scripts/` is a source root for `ty` and `pyrefly`** (`[tool.ty.environment]`,
  `[tool.pyrefly] search-path`, and `sys.path` in `tests/conftest.py`). `ty` used
  to need no section because it respected `.gitignore`, which covered `temp/`;
  that stopped being true once release tooling imported a sibling module. The
  wheel still ships `src/yang2sdk` only.
- `AGENTS.md` and `docs/dev.md` state the release contract — when it is enforced,
  by what, and which failures motivated each guard.

### Fixed

- **The generated sdist shipped the package twice.** The emitter writes the
  client flat (so the lab harness can import it) and namespaced (so pip installs
  it). The wheel carried only the namespaced copy, but hatchling puts the whole
  project tree in an sdist — measured 25 entries with two `data_models/`, two
  `data_navigators/`, two `__init__.py`. Two identical-looking trees in one
  artifact is also a trap for anyone hand-editing before publishing.
- **A RESTCONF model comment claiming an emptied container is "harmless in
  PATCH/PUT bodies" was false.** A presence container with a defaulted leaf
  validates to `{"feat": {"enabled": false}}`, which a PUT sends as a real value
  while an omitted container means deletion (RFC 8040 §4.5).

- **`--dry-run` on the tag phase pushed the tag.** The flag was honoured only in
  the bump phase, so the rehearsal of the one irreversible step performed it. It
  survived discovery only because the test fixture records `run()` argv instead
  of executing it.
- **`--bump --dry-run` could never pass.** It checked `uv.lock` against a version
  that only `bump()` creates, so every rehearsal refused — precisely when a
  rehearsal is wanted. It now checks what the current commit must satisfy.
- **`--notes` flattened every release** and `--promote` emitted each entry twice.
- **`uv pip install --no-project` is not a real flag.** It was written into
  `release.yaml`'s `verify-published` job and rejects on uv 0.11.7, so the job
  would have failed on its first step of every release. Deleted rather than
  worked around; uv's `pip` interface does not discover a project anyway.
- **Both post-publish jobs read `steps.version`, which does not exist outside
  `build`.** They would have installed `yang2sdk==` with no constraint and
  asserted the CLI reports an empty string.
- The offline suite wrote to the repository: the `no_writes` fixture stubbed
  `run()` but not `bump()`, which edits `pyproject.toml`, re-locks and commits.
- **Every `ci-pr` run failed at `uv run ruff check .` — on `main`, and therefore
  on every branch and every dependabot PR.** `scripts/changelog.py` was added
  carrying a `#!/usr/bin/env python3` shebang at mode 644, which is ruff's
  `EXE001`. It was invisible locally: the same ruff binary, on the same file at
  the same mode, reports the violation inside a container and reports nothing on
  the developer host, with `os.access(path, X_OK)` false and `stat` reporting
  644 in both. Found by reproducing CI in a container and bisecting the workflow
  runs — `575f798` passes, `bdd3978` fails, and that is the commit that added
  the file. Fixed with `chmod +x`, and the offline suite now asserts the
  invariant from the git index, which is what a checkout reproduces.
- **The offline CI job ran a single test file.** `pytest tests/test_matrix.py`
  meant every test added outside it never ran in CI — 46 of them, covering the
  release gates themselves. It now runs the whole offline suite.
- **`promote()` discarded every `###` heading, which is why this section was 170
  flat bullets with no categories.** `Section.notes()` strips headings on
  purpose: it answers "does this section document anything", and a heading does
  not document anything. That is right for the emptiness check and wrong for the
  text written out. The check keeps `notes()`; the output takes the body
  verbatim. The categories below were restored from the pre-promotion text, and
  the entries are byte-identical.

### Verified

- 136 offline tests, `ruff` / `ruff format` / `ty` / `pyrefly` clean.
- `content="nonconfig"` proven **live** on SR Linux 25.10.1 — the only device in
  reach that can run it. notconf answers 404 for `?content=nonconfig` on `/data`
  and 500 on `/ds`, while `?content=config` returns 200, so it is specifically
  that value; and NETCONF's `<get>` works but the image holds no entries carrying
  both a config and a state leaf. On the live node raw `<get>` for
  `/system/acl` returns `acl-filter`, `policers` and `egress-mac-filtering`
  (config) together with `datapath-programming` (state), and the prune separates
  them. Passed in 4.85s. `tests/test_srl_netconf.py`, non-blocking in `ci-srl`.
- The new `yang2sdk` CLI compiles the SR Linux client to a **byte-identical**
  output — 210 files, zero differing hashes — versus `yang2netconf` on the same
  modules.
- The wheel built from the extracted sdist is unaffected by the exclusion:
  extract, build, contents correct, then `uv add <sdist>` in a clean project
  imports it.

- 46 new tests for the two gates (`tests/test_changelog.py`,
  `tests/test_release_script.py`), several with negative controls that sabotage
  the gate and assert it goes red. The whole flow was rehearsed against a scratch
  bare remote with this repository untouched: dry run, bump on a branch, the tag
  phase refusing off `main`, merge, and a pushed tag confirmed by
  `git ls-remote --tags origin 'v…^{}'` to name exactly `main`'s HEAD.
- `verify-published`'s logic was exercised against a locally built wheel —
  `yang2sdk --version`, generate, `from verify_1_0_0 import RestconfClient`,
  `compileall` — because the published `2026.10.16` predates the CLI merge and
  has no `yang2sdk` binary to check.

### Known limitations

- NMDA (RFC 8526) paths still have no live coverage; the `has_nmda` branch is
  covered offline only.
- Golden snapshots remain run-local and gitignored, and there is still no
  tracked YANG corpus (`git ls-files '*.yang'` returns 0).

- **No release has yet run through the new workflow.** `verify-published` and
  `github-release` are unexecuted until the next tag; their logic is proven
  locally, their execution is not.
## [2026.10.16] - 2026-10-16

First release. Everything below accumulated since inception and was previously
recorded only under `[Unreleased]`. Breaking changes are allowed and will be
documented.

Known limitations, recorded honestly rather than deferred (see `AGENTS.md` for
the full statements):

- **NMDA (RFC 8526) datastore paths have no live device coverage.** Every
  simulator image and SR Linux advertise the legacy RFC 6241 datastores; SR
  Linux ships the `ietf-netconf-nmda` *module* without advertising `:nmda:1.0`.
  The `has_nmda` routing branch is covered offline only.
- **Golden snapshots are run-local and gitignored**, so no regression corpus
  exists yet. There is no tracked YANG corpus either (`git ls-files '*.yang'`
  returns 0), which is why template/IR changes are still verified by generating
  a sample and inspecting it.
- **`closure.py` matches `uses`/module references inside comments and strings.**
  Deliberately pinned (`test_uses_regex_accepts_quoted_unquoted_and_refined`);
  over-inclusive, never under-inclusive — measured 0 mis-keyed module names
  across the 583 vendor YANG files on hand.

### Changed

- **`temp/` is now an untracked workspace created on demand.** The five
  committed `.gitkeep` scaffolds are removed and `.gitignore` collapses to a
  single `temp/` rule. Every writer creates its own output dir
  (`plugin/src/core.py` emitter, `model_gaps` work dir, verify
  snapshots/reports); the YANG search dir (`--yang-dir`) is an *input* and
  fails fast with "run `yang-downloader` first" instead of masking a missed
  download with an empty dir. `yang-downloader` no longer configures a DEBUG
  `FileHandler` into `temp/yang_downloader.log` at import time (which grew to
  118MB as a side effect of `--help`/test imports): logging is lazy, INFO to
  stderr by default, opt-in rotating file via `YANG_DOWNLOADER_LOG_FILE`.
  Default paths are unchanged, so CI/docs/tests keep working; the `pyang -f
  tree` redirect snippets gain a `mkdir -p temp/yang_tree` (shell `>` never
  creates parents).
  Pinned by `test_missing_yang_dir_fails_fast_with_actionable_error`,
  `test_output_dir_is_created_on_demand`, and
  `test_importing_downloader_creates_no_files`.

### Added

- **`sdk-verify`: full-SDK validation against a lab device.** The old `tester`
  script issued one to four `GET`s: it was RESTCONF-only, read only the
  top-level `Data` properties at `depth=2`, never touched a write method, and
  never touched `client.operations`, so every RPC and every nested node in a real
  client was untested. It also had two vacuous passes (an empty list reported
  `[OK] Parsed 0 model(s)`, and a client with no data properties reported
  `[OK] every navigator validated`).
  `sdk-verify` walks the generated navigator tree and calls the client's own
  methods, recording one row per `(node, method)`:
  - `read` — recursive walk of the entire data tree, bounded depth, automatic.
  - `rpc` — builds every RPC `Input` and serialises it (`model_dump(by_alias=)`,
    `to_xml_payload()`) **without sending**, so envelope bugs surface across the
    whole RPC surface instead of at call time on a device. `--rpc-allowlist`
    dispatches named RPCs, echoing each first.
  - `crud` — `retrieve → update → read back` per container with an idempotent
    merge, a pre-write snapshot, a held NETCONF lock, and a final whole-tree
    digest that reports `RESTORE NOT PROVEN` loudly. Gated behind `--write` plus
    a second acknowledgement: `--allow-running-writes` (no `:candidate`, so
    edits land in running) or `--allow-restconf-writes` (RESTCONF writes are
    always live — there is no candidate and no `<discard-changes>`).
  Device rejections (HTTP 400/404/405, NETCONF `invalid-value`/`access-denied`)
  are recorded as skips citing the RFC section, not as client failures. Every
  skip carries its reason, and a node covering nothing is never a pass.
  `create`/`delete` are deliberately not automated: no generic synthesiser can
  satisfy arbitrary `must`/`when`/leafref/mandatory constraints, so claiming
  full CRUD coverage would be false.
  `tester` is removed; `sdk-verify` replaces it.

- **`sdk-verify --debug` streams every endpoint row live.** One stderr line
  per `(node, method)` as it runs (pass, skip, and fail) with timing,
  request shape (`source`/`content`/`depth`, list keys, RPC input keys), a
  truncated parsed-model preview, and a full traceback on failure. Per-tier
  summaries close each tier, and `--help` text now describes usage instead of
  design rationale. Default output and `--json-out` verdicts are unchanged.
  Pinned by `tests/test_sdk_verify_debug.py`.

- **Generated NETCONF clients log every request and response.** `_handle_rpc`
  is the single choke point, so one INFO summary pair per RPC (operation,
  datastore, outcome, size, duration) is always emitted, and DEBUG adds the
  redacted raw request/reply XML (64 KB cap with truncation marker) -- reads
  included, which the old per-method lines never covered. Serialization is
  skipped entirely unless DEBUG is enabled, so production pays nothing by
  default. Secrets are redacted by construction: the new `_redact_xml` shares
  the sensitive-key list and replaces matching leaf values (dropping nested
  subtrees), which also fixes the old `log_bodies` lines logging
  password/passphrase leaves in cleartext (the dict-only `_redact` merely
  truncated XML bytes). `log_bodies` stays accepted as a deprecated alias.
  Pinned by `tests/test_netconf_logging.py`.

### Fixed

- **`$DEVICE_VERSION` leaked one lab device's OS version onto every generated
  client.** `$DEVICE_NAME` and `$DEVICE_VERSION` are one pair describing one
  device (`.env.example` puts them beside `DEVICE_IP`/`DEVICE_USER`/`DEVICE_PASS`),
  but the `--device-version` fallback was unconditional: any compile in a
  `.env`-loaded shell stamped that single device's version onto whatever device
  was requested. The value lands in the package name, the package version and
  the generated README — all publishable metadata. Measured on a
  notconf-cisco-nx 10.4-4 image: package `notconf_cisco_nx_10_4_4_4_8_0`,
  version `4.8.0`, README "version `4.8.0`", for a device that is 10.4-4. The
  fallback is now scoped to the device `$DEVICE_NAME` actually names; an
  explicit `--device-version` still always wins, and an explicit `""` still
  means "no version" rather than "fall back". Models and navigators never saw
  the value, so this is provenance, not model correctness.
  Pinned by `test_matrix.py::test_device_version_env_fallback_is_scoped_to_its_own_device`.
- **Generated package name double-encoded the version.**
  `core.py` builds the name as `_sanitize_pkg(f"{device}_{device_version}")`,
  and `tests/conftest.py` passed the *slug* — which already contains the tag —
  as `--device`, so notconf-cisco-nx 10.4-4 came out as
  `notconf_cisco_nx_10_4_4_0_0_0` rather than `notconf_cisco_nx_10_4_4`. That
  also made the installable copy (`out/<package_name>/`, what `uv add`
  installs) disagree with the directory the suite imports, and the README
  advertise an import name that is not the installed distribution.
  `_compile_all` now takes the matrix entry and derives the slug, `--device`
  and `--device-version` from it. Regenerated cisco-nx 10.4-4 metadata:
  `name = "notconf_cisco_nx_10_4_4"`, `version = "10.4.4"`.
  Pinned by `test_matrix.py::test_compile_all_names_the_installable_package_from_the_matrix_slug`
  (compiles for real) and `::test_generated_package_name_matches_the_matrix_slug`
  (naming scheme across all 11 tags).
- **Golden snapshots wrote invalid JSON for payloads over 20000 characters.**
  `test_sdk_generate.py` truncated `json.dumps(...)` at 20000 characters
  mid-token, then read it back with `json.loads`, so the next local run raised
  `JSONDecodeError ... (char 20000)`. The cap existed to bound file size, but
  the assertion only ever consumes *top-level key names*, so a truncated dump
  held a strict subset of them and could not have compared equal even when it
  parsed. What is stored is now the sorted key list — bounded by the model's
  field count, so no cap is needed. On the one image affected (cisco-nx 10.4-4,
  225 keys) the stored file is 4073 bytes of valid JSON and byte-identical
  across runs. Note this was invisible to CI twice over: the directory is
  gitignored *and* `pytest.mark.integration`, so no run could ever compare
  against a golden.

- **`retrieve(depth=N)` on a RESTCONF client returned data its own strict model
  rejected.** RFC 8040 §4.8.2 makes `depth` a server-side ceiling: a compliant
  server returns nodes up to the requested depth, and containers sitting
  exactly on that boundary come back *empty* (children truncated). The payload
  the client prunes starts below the URI target node, so those boundary
  containers sit at recursion level `depth + 1` — but the pruner targeted
  `min(requested, observed)`, one level too shallow. A real G30 made it
  concrete: a `depth=2` read of `ne:ne/system/networking/interface` came back
  with `ethernet: {}` on every entry, and the strict model failed on the
  mandatory `eth-resource-ref` behind the empty container; the same read of
  `routing-protocol` failed on `ospf.router-id`. The off-by-one went the other
  way too: a complete tree read with a deep request had its legitimately empty
  deepest containers *deleted* instead of kept.
  *Fix:* the pruner now removes empty containers only at level `depth + 1`, and
  only when the response actually reaches that level (`observed == depth + 1`,
  the truncation signature); a shallower tree was not truncated, and a server
  that returns deeper than asked ignored `depth` — in both cases nothing is
  deleted. This also removes the dead `_prune_at_max_depth` duplicate. Found by
  running `sdk-verify` against the lab G30;
  `tests/test_matrix.py::test_read_pruning_is_bounded_by_the_requested_depth`
  is the tripwire, with the G30's exact truncated-list shape.

- **`sdk-verify` ignored the `.env` the README points at.** A fresh
  `uv sync --locked --extra lab && uv run sdk-verify --device <d>` died with
  `credentials missing` even though the repo `.env` — the file the workflow
  configures — sat in the working directory: `yang-downloader` calls
  `load_dotenv()`, `sdk-verify` read `os.environ` raw. Both lab tools now load
  it; exported variables still win (`load_dotenv` never overrides).

- **`sdk-verify --protocol both` validated the RESTCONF client twice.** Both
  generated clients are packages named after the device
  (`temp/restconf_clients/g30`, `temp/netconf_clients/g30`), so the second
  `importlib.import_module(client_dir.name)` returned the first protocol's
  module from `sys.modules`, and the run reported `exposes no netconf client
  class`. Clients are now imported under a per-protocol module name.

- **`sdk-verify --json-out` with `--protocol both` wrote one report over the
  other.** With more than one protocol, the report is now written per protocol
  (`<stem>_<protocol><suffix>`), and each path is printed.

- **A NACM `access-denied` on a *write* was a red `FAIL`.** The device's
  refusal policy is per-node: the lab G30's NACM denies `edit-config` to the
  test user under `/ne/system` (security, ssh, console, ipsec) while allowing
  the rest, so the crud tier reported nine failures that are policy answers,
  not client defects. The update and read-back paths now classify device
  rejections like the read path does (skip, with the RFC 8341 NACM citation).

- **A YANG node named after a Python builtin could produce an unimportable
  client.** `container property` generated `@property def property(...)`, and
  because the class body had bound the name `property` to the property object,
  every *later* decorator in that body resolved to it:
  `TypeError: 'property' object is not callable` at import. A leaf named `str`,
  `int` or `bool` failed the same way one line later
  (`FieldInfo | None`), because `models.py.jinja` emits no
  `from __future__ import annotations` and the annotation is evaluated eagerly; a
  leaf-list named `list` broke NETCONF only, whose annotations are a bare
  `list[...]`. The emitter's `_validate_generated` cannot catch this — the output
  is valid Python, so it parsed and shipped.
  *Fix:* `_to_field_name` now also escapes the builtins the emitter writes bare
  inside a class body (`_generated_code_builtins`). Deliberately not all of
  `builtins`: measured across the 1470 vendor YANG files in `temp/yang_modules/`,
  `id`/`type`/`input`/`filter` appear three to four orders of magnitude more
  often than `property`, and escaping them would rename ordinary leaves for no
  benefit.
  `tests/test_matrix.py::test_builtin_named_nodes_do_not_break_the_generated_import`
  is the tripwire for widening the emitter's vocabulary.

- **RESTCONF lists hid their keys, making list items unaddressable.** `is_key`
  was emitted only on the NETCONF branch, and the RESTCONF list `__call__` was
  the shared positional `ListNode.__call__(*keys)`. A RESTCONF client therefore
  told a caller nothing about which fields keyed a list — and keys are a YANG
  `key` statement, not part of an instance payload, so they cannot be recovered
  by inspecting device data. Arity was unchecked too: the wrong number of keys
  built a wrong URL and failed only at the device.
  *Fix:* RESTCONF models now carry `is_key`, and RESTCONF list navigators emit a
  named `__call__(self, id, kind)` mirroring NETCONF. Both surfaces are now
  symmetrical.

- **Dead code after `return` shadowed the NETCONF XML parsers.** The NETCONF
  `data_models/_base.py.jinja` template ended with three stacked
  `from_xml`/`from_xml_tree` definitions; the middle one had
  `return super().from_xml_tree(...)` followed by `return super().from_xml(source, ...)`,
  and the last definition silently won. That last one did not call
  `_drop_unbound_attributes`, so the undeclared-attribute stripping the G30
  workaround depends on was bypassed for any payload parsed through
  `from_xml_tree`. Removed the unreachable code.

- **NETCONF `<edit-config>` never requested `rollback-on-error`.** The capability
  was discovered (`has_rollback_on_error`) and then ignored, so a failure part
  way through an edit on a device without `:candidate` could leave partial config
  in `running`. The option is now emitted — as the
  `<error-option>rollback-on-error</error-option>` **element** (RFC 6241 §7.2) —
  only when `target == "running"` and the capability is advertised. Three
  deliberate restrictions: not on `candidate`, where `<discard-changes>` is the
  right primitive and §8.5.1 warns this option can revert another session's
  staged work; not on the NMDA `<edit-data>` branch, whose error behaviour already
  corresponds to rollback-on-error (RFC 8526 §3.1.2); and §8.5.1 makes a held lock
  a precondition, so `sdk-verify` refuses to write running without one.

- **A generated client could not authenticate with the `.env` the project tells
  you to copy, and the two protocols failed differently when it had none.**
  *Symptom:* `cp .env.example .env` gives you `DEVICE_USER` / `DEVICE_PASS`.
  `yang-downloader` and `sdk-verify` read those names; a generated client read
  `DEVICE_USERNAME` / `DEVICE_PASSWORD`, so the documented setup left every
  client unauthenticated. With no credentials at all the two protocols also
  failed in two different, both-opaque ways: RESTCONF did
  `raise UserWarning(...)`, and a `Warning` subclass used as an exception is
  invisible to `except ValueError`, while NETCONF raised nothing at all and
  handed `None` straight to `manager.connect()`.
  *Root cause:* the templates were the only place in the project that ever used
  the long form, and RESTCONF was the only one of the two that attempted a
  check. The failure was invisible because the credentials path had no test.
  *Fix:* both templates now resolve `username` / `password` from the constructor
  args, else `DEVICE_USER` / `DEVICE_PASS` — the names `.env.example`,
  `cli/downloader.py`, `cli/sdk_verify.py` and the lab matrix in
  `tests/conftest.py` have always used — and raise `ValueError` when a value is
  missing, before any transport work. One `.env` now serves every consumer.
  *Removed:* `DEVICE_USERNAME` / `DEVICE_PASSWORD` are **retired, not aliased**.
  A two-name alias was tried first and was strictly worse: the two templates
  resolved the pairs in *opposite* order, so a host exporting both names
  authenticated as two different identities depending on which transport was
  used. One name makes that hazard unrepresentable.
  *Tests:* `test_both_protocols_fail_closed_without_credentials` (args beat env,
  env fallback works, both protocols fail closed) and
  `test_retired_long_form_credential_names_are_ignored` (the long form is inert,
  and the current names win when both are exported). Both `monkeypatch.delenv`
  all four names — `tests/conftest.py` loads an untracked local `.env` into
  `os.environ`, so a test that did not clear them passed on a developer machine
  and failed in CI.

The RPC/action path had **no test coverage at all** — the only rpc-related
test asserted the degenerate rpc-*free* case. Verifying it against the primary
RFC text (`rfc-editor.org`, not the `RFCs/*.md` summaries) exposed seven
independent defects. Each is listed with the symptom, the root cause, the
normative citation, the fix, and the offline test that now pins it.

- **RESTCONF RPC/action request bodies were not module-qualified.**
  *Symptom:* `ops.my_rpc({...})` sent `{"input": {...}}`; every strict server
  rejects it, and the client read its own node back as unknown data.
  *Root cause:* the RPC envelope's `input` field was emitted without an
  alias, so `model_dump(by_alias=True)` produced a bare `input` key. The
  data-write path already carried the correct `_envelope_name` mechanism; the
  RPC branch simply never used it.
  *Fix:* `restconf/data_models/models.py.jinja` now emits
  `input: X | None = Field(default=None, alias="<module>:input")` and the
  navigator dumps with `exclude_none=True`, sending **no body at all** when
  there is nothing to send. The URI (`POST .../operations/<module>:<rpc>`) and
  the reply unwrapping (`<module>:output`) were already correct and are
  unchanged.
  *Normative:* RFC 8040 §3.6, §3.6.1, §3.6.2; RFC 7951 §4. The member name is
  the fixed `input`/`output` qualified by the defining module — the rpc
  identifier appears **only** in the request URI. `RFCs/8040.md` did not
  document the operation body at all, which is why this survived; it now does.
  *Tests:* `test_restconf_rpc_request_body_is_module_qualified`,
  `test_restconf_rpc_without_input_sends_no_body`,
  `test_restconf_rpc_output_is_unwrapped_from_the_module`,
  `test_restconf_action_uri_and_body`.

- **Every NETCONF RPC/action input parameter was silently deleted from the
  write payload.** *Symptom:* the device received an RPC with no parameters
  (`<reboot xmlns="..."/>`) regardless of what the caller passed.
  *Root cause:* pyang's `_keywords_with_no_explicit_config` is
  `['action','rpc','notification']`, so for a node inside an rpc/action
  `i_config` **exists but is `None`** — "config-ness is not defined here".
  `_build_field` read it with a `True` default, which silently yields `None`,
  and `_strip_nonconfig_tree` tested `extra.get("is_config", True)` for
  truth. `None` is falsy, so the node was classified `config false` and
  removed from the serialized payload.
  *Fix:* normalise the undefined case to `True` in the IR (an rpc input is
  writable data), and harden `_strip_nonconfig_tree` and the RESTCONF
  `_prune_content` so that only an **explicit** `False` means state data.
  *Tests:* `test_netconf_rpc_input_is_not_stripped_and_output_parses` (asserts
  `is_config is True` on every rpc-input field *and* that the parameter
  survives serialization).

- **NETCONF RPC `Input`/`Output` models had the root tag `"None"`.**
  *Symptom:* `ParsingError: root element not found (actual: output, expected:
  {urn:...}None)` for every reply.
  *Root cause:* `_build_rpc` resolved `input`/`output` with
  `search_one()`, which returns the **un-expanded** substatement whose `.arg`
  is `None`. pyang copies the node into `i_children` during the expand phase
  and sets `arg` to the keyword there; the model was built from the wrong
  node.
  *Fix:* new `IRBuilder._expanded_io()` prefers pyang's expanded copy from
  `i_children` and only falls back to `search_one`. This also matters for
  nested YANG 1.1 `action`s, whose `input` has no `i_children` at all on the
  un-expanded statement.
  *Tests:* `test_netconf_rpc_input_is_not_stripped_and_output_parses` asserts
  `__xml_tag__ == "input"` / `"output"`.

- **YANG 1.1 `action` statements never produced their models.** *Symptom:*
  invoking any action raised `ImportError: cannot import name 'ResetInput'`
  before a single byte was sent, on **both** protocols.
  *Root cause:* `IRBuilder.build()` only called `_build_rpc` for `rpc`
  statements that were direct children of the module, while
  `_build_nav_nodes` happily emitted a navigator for every nested `action`
  that imported `<Action>`, `<Action>Input` and `<Action>Output`.
  *Fix:* a new `_build_actions()` pass walks the tree and builds the
  Input/Output envelope models for every `action`. Actions are deliberately
  **not** added to `root_rpc_props`: RFC 8040 §3.6 keeps them out of
  `{+restconf}/operations` because they are invoked through the data tree.
  *Tests:* `test_restconf_action_uri_and_body`,
  `test_netconf_action_encodes_the_datastore_hierarchy`.

- **NETCONF action replies could not be parsed.** *Root cause:* the generated
  code wrapped the `<rpc-reply>` children in an **unqualified** `output`
  element (`etree.Element("output", nsmap=...)` declares a default namespace
  but does *not* put the element in it), while the model's root element is
  namespaced (`{ns}output`).
  *Fix:* build the wrapper as `etree.Element("{" + ns + "}output")`.
  *Normative:* RFC 7950 §7.15.2 — output parameters are encoded as child
  elements of `<rpc-reply>` with no wrapper; the wrapper exists only to
  satisfy pydantic-xml's root-element check, so it must be namespaced.
  *Tests:* `test_netconf_rpc_input_is_not_stripped_and_output_parses`.

- **NETCONF rejected dicts keyed by the YANG wire name, RESTCONF accepted
  them** (protocol-parity break). *Symptom:* the identical dict
  `{"delay-seconds": 5}` worked on RESTCONF and raised `extra_forbidden` on
  NETCONF, so every NETCONF `update(data=dict)`, `create([dict])` and
  `rpc(dict)` call was affected for any hyphenated leaf.
  *Root cause:* pydantic-xml binds an element to a field by its `tag`, not by
  the Python attribute name, so the NETCONF models carry no `alias`; RESTCONF
  models carry `Field(alias=...)` and do accept the wire name.
  *Fix:* a `mode="before"` model validator on `NetconfBaseModel` maps the
  recorded `tag` back to the field name (and `operation` → `nc_operation`).
  `extra="forbid"` still rejects genuinely unknown nodes.
  *Tests:* `test_netconf_models_accept_yang_wire_names_in_dicts`.

- **An rpc-only module generated an unimportable client.** *Symptom:*
  `IndentationError: expected an indented block after class definition` — a
  module with RPCs but no top-level data nodes emitted an empty `Data` class
  body.
  *Root cause:* the aggregate `Data` navigator had no `pass` fallback (the
  existing regression test only covered the rpc-*free* direction, where the
  `Operations` class was the one at risk). RESTCONF was saved by an incidental
  docstring; NETCONF was not.
  *Fix:* `pass` fallback in both protocols' `data_navigators/__init__.py.jinja`.
  *Tests:* `test_rpc_only_module_compiles_on_both_protocols`.

- **RESTCONF URIs were not module-qualified for cross-module nodes.**
  *Symptom:* an augmented container was addressed at a path segment that does
  not exist on the device.
  *Root cause:* RFC 8040 §3.5.3 requires a module prefix when a node comes from
  a module other than its parent, but every nested navigator used the bare
  YANG name. Only the top-level `Data` properties were qualified.
  *Fix:* `IRNavProperty.path_segment` is computed in the IR from the defining
  and parent module names, and the RESTCONF template uses it — one rule in one
  place rather than a name convention duplicated in the template.
  *Tests:* `test_restconf_uri_qualifies_cross_module_path_segments` (asserts
  top-level qualified, same-module nested bare, augmented nested qualified).

- **`type empty` was modelled as `bool`.** *Symptom:* RESTCONF put
  `true`/`false` on the wire for a leaf that carries no value, and NETCONF
  serialized `<flag>false</flag>`, which a conformant server rejects.
  *Root cause:* the IR mapped `empty` to `bool` in the same branch as
  `boolean`.
  *Fix:* a dedicated `Empty` alias per protocol — RESTCONF
  `list[None]` serialized to `[null]` (RFC 7951 §6.9), NETCONF a `str` that
  renders as an empty element (RFC 7950 §9.11). Both accept `None`/`True` on
  input for ergonomics.
  *Tests:* `test_type_empty_is_not_a_boolean`.

- **A YANG `description` could produce an unimportable client.** *Symptom:* the
  generator printed "Generated SDK in: …" and shipped a file Python could not
  import.
  *Root cause:* two independent gaps. `_escape_docstring` replaced a triple
  quote with an **identical** triple quote (the replacement was a raw string
  equal to the search text), so the escaping was a no-op; and nothing ever
  compiled the output, so the defect was invisible until a consumer imported
  the package.
  *Fix:* split escaping by context — `_docstring()` escapes backslashes and
  quote runs for `"""…"""` interpolation, `_clean_text()` leaves the text
  unescaped for the Pydantic `description=` field, which is emitted through
  `repr()` and was being double-escaped. Plus a new `core._validate_generated()`
  gate that compiles every emitted `.py` and fails the build with the offending
  file and line, so no future escaping bug can ship.
  *Tests:* `test_hostile_yang_description_still_yields_importable_python`,
  `test_generator_refuses_to_ship_unparseable_python`.

- **Disjoint YANG ranges silently lost a bound.** *Symptom:* `range "1..5|7"`
  generated `ge=1` with no `le`, so the model accepted values the device
  rejects.
  *Root cause:* only `parts[0]` and `parts[-1]` were inspected, and a bare
  single value in either position has no `..` to split on. `0|3..5` lost `ge=0`
  the same way.
  *Fix:* `_get_range_constraints` now scans every alternative and takes the
  smallest lower and largest upper bound, per RFC 7950 §9.2.2.
  *Tests:* `test_disjoint_yang_ranges_keep_both_bounds`.

- **`replace()` silently deleted configuration.** *Symptom:*
  `nav.replace({"description": "x"})` issued a PUT (or
  `nc:operation="replace"`) whose body contained only that one field, wiping
  every other leaf on the node.
  *Root cause:* write payloads are dumped with `exclude_unset=True`, and a
  replace was then sent as-is. A PUT body must represent the *complete*
  resource, so absence means deletion — the two combine into silent data loss.
  *Fix:* `_require_complete_for_replace()` refuses and names the fields that
  would be deleted, pointing at `update()` or a full-depth retrieve. Pass
  `allow_partial=True` to accept it deliberately. A retrieve→modify→replace
  round-trip is unaffected because every returned field is set, and a
  depth-truncated read now fails loudly instead of truncating the device.
  *Normative:* RFC 8040 §4.5; RFC 6241 §8.2.1.
  *Tests:* `test_replace_refuses_to_silently_delete_unset_fields` (both
  protocols, including that nothing is sent when the guard trips).

- **RESTCONF read pruning ignored the requested depth.** *Symptom:* the depth a
  caller asked for had no effect; pruning depended only on the shape of the
  response, and a legitimately empty container at the deepest returned level
  was deleted from the caller's data.
  *Root cause:* the pruner was passed `_get_max_depth(payload)` — the observed
  depth — instead of the requested one.
  *Fix:* prune at `min(requested, observed)`, and prune nothing at all for
  `depth="unbounded"` (the RFC 8040 §4.8.2 default), which now genuinely means
  unbounded.
  *Tests:* `test_read_pruning_is_bounded_by_the_requested_depth`.

- **`_redact` missed `passphrase`, and the raised `HTTPError` carried the whole
  response body.** *Symptom:* NTP/TACACS/RADIUS authenticator passphrases
  reached the log in cleartext under `log_bodies=True`, and every HTTP error
  surfaced the full device payload inside the exception message that callers
  log.
  *Root cause:* `"password" in "passphrase"` is False, and so is
  `"passwd" in "passphrase"`; and the hygiene rule was applied to the log line
  but not to the exception.
  *Fix:* widened `_SENSITIVE_KEYS` (adding `passphrase`, `psk`, `pre-shared`,
  `credential`, `md5`, `username`, …) in both templates, and the raised error
  now carries the status plus the YANG `error-tag` (RFC 8040 §7) with the body
  kept behind the `log_bodies` opt-in.
  *Tests:* `test_logging_redacts_passphrase_and_never_leaks_the_error_body`.

- **The NETCONF client never released its session.** *Symptom:* every
  `NetconfClient()` opened an SSH transport and a NETCONF session that only
  garbage collection closed, so a sweep across many devices leaks sessions
  until the device refuses new ones.
  *Root cause:* no `close()` and no `__del__`; the context manager unlocked but
  never closed, and its unguarded `unlock()` could mask the original exception.
  *Fix:* `close()` calling `close_session()`, idempotent and safe to call from
  `__del__`; the context manager closes on the way out and guards every cleanup
  step so a failure there can never hide the real error; a `_mc` accessor turns
  use-after-close into an explicit `RuntimeError`.
  *Tests:* `test_netconf_releases_its_session`.

- **`auto_commit` defaulted to True, and there was no `validate()`.**
  *Symptom:* every edit committed the candidate immediately, so a multi-step
  change could not be reviewed, validated or rolled back — and the safe
  validate-then-commit sequence described in `AGENTS.md` could not be
  expressed at all, because the client had no `<validate>`.
  *Root cause:* `auto_commit: bool = True`; `<validate>`/`<validate-source>`
  were never implemented.
  *Fix:* `auto_commit` is now opt-in and warns when enabled; added
  `has_validate()` and `validate()` implementing RFC 6241 §8.3.5.1 `<validate>`
  and §8.3.5.2 `<validate-source>`, refusing cleanly when the capability is
  absent. **Behaviour change:** code that relied on the implicit commit must
  now call `commit()`.
  *Tests:* `test_netconf_auto_commit_is_opt_in`,
  `test_netconf_exposes_the_validate_workflow`.

- **Codegen was not byte-reproducible.** *Symptom:* `diff -r` between two
  compiles of the same YANG was never clean, so no generated output could ever
  be committed as a golden fixture.
  *Root cause:* a wall-clock `created_utc` was written into `README.md` and
  `MANIFEST.yang-revisions.json`.
  *Fix:* the stamp is now opt-in via `SOURCE_DATE_EPOCH` and omitted
  otherwise, so the default build is byte-identical run to run.
  *Tests:* `test_generated_output_is_byte_reproducible`.

The following five were found only by running the generated SDKs against the
real lab targets (SR Linux 25.10.1, Groove G30) rather than the simulator, and
none of them were reachable from the existing suite.

- **NMDA was detected by a substring match, which broke 100% of reads on SR
  Linux.** *Symptom:* every datastore read failed with
  `unknown-element` / `Error [InvalidArgument]: Unknown element`.
  *Root cause:* `has_nmda = any("ietf-netconf-nmda" in cap ...)`. SR Linux
  advertises `.../yang:ietf-netconf-nmda?module=ietf-netconf-nmda&...` as a
  **module** capability but does **not** advertise
  `urn:ietf:params:netconf:capability:nmda:1.0`. The substring matched, so the
  client routed every read to a `<get-data>` the device does not implement.
  Any device that ships the module without implementing NMDA is affected, and
  the simulator matrix cannot see it because notconf does advertise the real
  capability.
  *Fix:* `_has_capability()` compares the capability base URI (before `?`)
  exactly, and is now used for `:candidate`, `:writable-running`, `:nmda` and
  `:validate`. `has_confirmed_commit` and `has_rollback_on_error` were added
  while there. The resolved path is logged at INFO so a wrong route is visible
  in a log, not only in a stack trace.
  *Normative:* RFC 8526 §3.1.1; RFC 6241 §8.1.
  *Tests:* `test_nmda_is_detected_from_the_capability_uri_not_a_module_name`
  (uses SR Linux's real capability list as the negative case).

- **A YANG leaf named after a Pydantic attribute was unreachable.**
  *Symptom:* `ietf-netconf-monitoring`'s `schema` leaf produced a field pydantic
  warned "shadows an attribute in parent", which resolved to the inherited
  `BaseModel.schema()` **method** — reading it raised
  `TypeError: object of type 'method' has no len()` on a live device.
  *Root cause:* `_to_field_name` guarded Python keywords but not
  `BaseModel` / `BaseXmlModel` attribute names. `json`, `dict`, `copy`,
  `construct` and `validate` are affected identically, and they are ordinary
  YANG leaf names.
  *Fix:* the reserved set is computed from the real classes at import (so it
  cannot drift with the pinned Pydantic version) and a colliding field is
  suffixed with `_`. The wire name is untouched — NETCONF keeps
  `element(tag="schema")` and RESTCONF `Field(alias="schema")` — and the
  NETCONF wire-name validator maps the tag back, so dict input keeps working.
  *Tests:* `test_fields_never_shadow_a_pydantic_attribute`.

- **The NETCONF error path destroyed the device's error message.** *Symptom:*
  any RPC the device rejected surfaced
  `AttributeError: 'RPCError' object has no attribute '_tag'` instead of the
  reason.
  *Root cause:* ncclient 0.7 exposes `RPCError.tag`/`type`/`severity` as
  properties over `_tag`/`_type`/`_severity`, which are only populated when
  ncclient parsed structured `<rpc-error>` elements. It also raises `RPCError`
  with a **plain-string** errlist for a libyang `InvalidArgument`, and then
  `_tag` does not exist — so the handler crashed while formatting. A real SRL
  rejection ("Must match the pattern …") was reduced to an `AttributeError`.
  *Fix:* `_rpcerror_attr()` / `_rpcerror_text()` read whatever is available and
  never raise; the message falls back to `errlist` and then to the raw
  `<rpc-error>` XML. Transport-level `OSError`/`ValueError` are re-raised
  unchanged rather than being swallowed.
  *Tests:* covered by the live SR Linux write round-trip; a mocked case is
  worth adding.

- **`<validate-source>` does not exist in RFC 6241.** *Symptom:* the
  `validate()` added for the safe transaction sequence answered
  `unknown-element` on every device.
  *Root cause:* the implementation invented a `<validate-source>` RPC. RFC 6241
  §8.6.4.1 defines `<validate>` with an **optional `<source>` wrapper**:
  `<validate><source><candidate/></source></validate>`. The `:validate:1.1`
  capability instead extends `<edit-config>` to validate an inline `<config>`
  (§8.6.5.1).
  *Fix:* corrected to the RFC encoding.
  *Tests:* `test_netconf_exposes_the_validate_workflow` (asserts the exact
  element shape and that `validate-source` never appears).

- **An undeclared XML attribute on a data node made every G30 read fail.**
  *Symptom:* `ValidationError: @cli-name: Extra inputs are not permitted` on
  every subtree read.
  *Root cause:* the G30 emits `cli-name="…"` on every data element with no YANG
  declaration anywhere (it is declared as an *extension* in
  `coriant-cli-extensions` but never used). pydantic-xml reports unbound
  attributes through the same `extra="forbid"` hook as unknown elements —
  prefixing their location with `@` — so an undeclared attribute was
  indistinguishable from an unmodelled data node.
  *Fix:* unknown **attributes** are dropped before parsing, because RFC 7952
  §4.1 states an attribute "MUST NOT be used to represent a YANG leaf value" —
  they carry metadata, so dropping one cannot lose data. Unknown **elements**
  stay fatal, which is the model-gap safety net `--check-model-gaps` exists for.
  Gated by `NetconfXmlModel.ignore_unbound_attributes` (a `ClassVar`, default
  `True`) so a strict adapter can set it `False`. This is a property of YANG
  XML encoding, not a vendor quirk baked into the generic path: the only
  attribute a generated model ever binds is `nc:operation`, and the helper says
  so.
  *Normative:* RFC 7952 §4.1.
  *Tests:* the live G30 read suite; a mocked case is worth adding.

### Added

- Offline regression coverage for the RPC/action path, which previously had
  none. `tests/test_matrix.py` now compiles a module with an `rpc` that has
  input+output, an `rpc` with no input, and a nested YANG 1.1 `action`, then
  asserts the exact wire shape on both transports against a recording
  stand-in client — no device and no network required.

### Added

- Integration coverage for CRUD through the generated SDKs
  (`tests/test_sdk_generate.py`): `test_restconf_sdk_crud_roundtrip` and
  `test_netconf_sdk_crud_roundtrip` drive create → retrieve → update
  (merge) → replace → delete of a throwaway ietf-interfaces entry with
  read-back assertions (RESTCONF read-backs fall back to the RFC 8527
  running datastore because the lab backend hides `/data` writes; NETCONF
  read-backs also assert identityref values come back in RFC 7951 §6.8
  module-name form), plus per-protocol
  `test_*_all_config_nodes_retrieve_update` idempotent same-data merges of
  every top-level config node (a throwaway entry is seeded when a fresh
  image ships no config). Hard assertions — the previous
  best-effort/xfail RESTCONF write test is gone.

### Fixed

- RESTCONF write shapes corrected to strict RFC 8040 + RFC 7951 (primary
  sources, not tests): item PUT/PATCH single-element arrays per §4.5 jukebox
  album example + RFC 7951 §5.4, create POST to parent per §4.4.1 + App. B.2.1
  (exactly one instance). Removed false deviation claims citing non-existent
  §4.6.2, §5.2-object, and §6.3-list; rousette `tests/restconf-plain-patch.cpp`
  (204) confirms the array form. Whole-list `replace` now PUTs the list
  resource itself (prior parent-target list-keyed body was malformed, hence
  LY_EVALID). Regression tests in `tests/test_matrix.py`
  (`test_restconf_write_bodies_are_module_qualified`,
  `test_no_nonexistent_rfc_sections_cited`, `test_rfc8040_jukebox_array_shape`).
- RESTCONF write envelopes: nested list/container nodes now send
  module-qualified top-level body members (RFC 7951 §4) via a navigator
  `_envelope_name` (write key) separate from the response key; response
  matching keeps the simple name. Regression test in `tests/test_matrix.py`
  (`test_restconf_write_bodies_are_module_qualified`).
- RESTCONF `create` sends one POST per new entry; the lab backend rejects
  multi-entry create bodies ("MUST contain exactly one instance",
  RFC 8040 §4.4.1).
- RESTCONF models accept Python field names on input
  (`populate_by_name=True`), matching the NETCONF models; previously
  `Model(some_leaf=...)` / `model_validate({"some_leaf": ...})` failed with
  "field required" because only wire aliases were accepted. This was the
  actual cause of the long-suspected "RESTCONF write rejected (LY_EVALID)"
  xfail — the failure was client-side validation, not a server rejection.
- State (`config false`) leaves, leaf-lists, and lists are now optional on
  generated models; previously a mandatory state leaf (e.g. ietf-interfaces
  `if-index`/`oper-status`) made read-back of freshly created running
  entries fail validation.
- NETCONF identityref support: values stay RFC 7951 §6.8 module-name
  strings; the write path binds the prefix from the server's advertised
  capabilities (RFC 7950 §9.10.3) and the read path normalizes server
  prefixes back to the module name. Previously `create`/`replace` of
  ietf-interfaces failed with "unable to map prefix to YANG schema".
  Regression test in `tests/test_matrix.py`
  (`test_netconf_identityref_binding_and_normalization`).
- Generated RESTCONF models: `model_dump(content="config"|"nonconfig")`
  now prunes `config false`/`config true` nodes at every depth
  (RFC 8040 §4.5.2). Previously only top-level fields were excluded, so
  nested state (state leaves inside config containers/list items,
  state leaf-lists) leaked into config dumps — and therefore into
  PATCH/PUT bodies, which serialize with `content="config"`. The walk is
  bottom-up: mismatching leaves/leaf-lists always drop; mismatching
  containers/lists keep an ancestor shell only when a matchable
  descendant remains. Regression test in `tests/test_matrix.py`
  (`test_content_filter_prunes_nested_state`); validated live against the
  notconf simulator.
- Packaging: added `py.typed` so downstream type-checkers see the generated
  SDK types; added missing direct `lxml` dependency (previously only
  transitive via `ncclient`). Verified with `uv build` + clean-venv install
  + import test. Note: the hatch `packages = ["src/yang2sdk"]` config was
  accused of shipping a `src.yang2sdk` top-level package — disproven by
  inspecting the built wheel; config left as-is.
- Version is single-sourced: `pyproject.toml` is the authority,
  `yang2sdk.__version__` resolves it via `importlib.metadata` (stdlib-only,
  `"unknown"` fallback on uninstalled source checkouts). No `hatch-vcs`:
  repo tags are not semver and git-coupling every build is not worth it.
- NETCONF secure default: generated `NetconfClient(verify=True)` now verifies
  host keys (RFC 6242); `verify=False` is an explicit lab-only opt-out with a
  logged warning (was silent `False` default). Deprecated `hostkey_verify`
  alias kept with `DeprecationWarning`. Both clients share swappable core
  kwargs (`loopback_ip/management_ip/port/username/password/verify/log_bodies/
  timeout` + `**kwargs`) and unified `DEVICE_USER(NAME)`/`DEVICE_PASS(WORD)`
  env fallback. Regression test `test_netconf_template_keeps_hostkey_default`
  + `test_clients_swappable_signature`.
- Logging hygiene: generated RESTCONF/NETCONF clients log method/URL/status
  at INFO only; bodies go to DEBUG behind structured `log_bodies=False`
  opt-in with redaction + truncation (`_redact`), never credentials. Enabling
  `log_bodies=True` logs a warning. Contract tests
  `test_restconf_logging_hygiene_contract` + `test_logging_hygiene_generated_client`.
- Registry-ready packaging: generated clients now emit `pyproject.toml`
  (hatchling, protocol deps), `README.md` (device/OS/protocol/generator/
  module revisions), `MANIFEST.yang-revisions.json` (revisions, deviations,
  features, UTC), `py.typed`, plus namespaced installable copy
  `<out>/<package>/` (`import <package>`). Verified with `uv build` +
  clean install + import for both protocols. New CLI flags
  `--device-version/--package-version/--deviation-module/--feature`
  (pyang `--deviation-module` passthrough, recorded in MANIFEST).
  IR captures `revision`; `core.py` sanitizes `<device>_<os>` names and
  PEP440 versions. Tests `test_generated_package_is_registry_ready` +
  `test_package_manifest_records_deviations_and_features`.

### Changed

- Lab tooling quarantined behind the `lab` extra
  (`pip install yang2sdk[lab]`, dev: `uv sync --locked --extra lab`):
  `lxml`, `ncclient`, `python-dotenv` moved out of default dependencies.
  `yang2sdk.cli.compiler` (production path) no longer loads `.env`
  (`$DEVICE_NAME` fallback still works via plain environment).
  `downloader`/`sdk-verify` fail fast with a `[lab]` hint when the extra is
  missing and log a warning for their lab-only insecure defaults
  (`hostkey_verify=False`, `verify=False`).
- `gitingest` moved from runtime dependencies to the `dev` group (zero
  usage in `src/`; pure install weight for downstream consumers).
- `.pytest_cache/` is now gitignored.
- Lint is green: all 41 `ruff check` violations fixed (modernized typing
  to `X | Y` / `list[...]` / `collections.abc`, sorted imports, removed
  dead imports, `removesuffix`, `logger.exception` with tracebacks instead
  of swallowed errors) and the 5 pre-existing `ruff format` drifts
  reformatted. Broad `except Exception` guards at CLI boundaries kept with
  targeted `noqa: BLE001` justifications. Codegen output proven
  byte-identical before/after (`diff -r` on restconf+netconf samples
  exercising enums, patterns, list keys, RPC envelopes).

### Fixed (round 2 — found by running the generated SDK against the notconf matrix)

The NETCONF leg of `tests/test_sdk_generate.py` had never actually executed
successfully. Bringing it up surfaced five real defects: three in the
generator/client, and three test-harness bugs that had been masking them. Each
is listed with symptom, root cause, citation, fix, and the test that pins it.

- **A YANG list key named after a Python keyword made the whole client
  unimportable.**
  *Symptom:* generation of Cisco NX-OS (`notconf-cisco-nx:10.4-4`) aborted with
  `data_navigators/Cisco_NX_OS_device.py:94971: invalid syntax`. The file is
  25 MB of generated navigators, so this was a total generation failure for
  that device, not a single bad symbol.
  *Root cause:* the NETCONF navigator template emitted each list key as a
  Python parameter of `__call__` with only `k.replace('-', '_')`. NX-OS
  ships a list keyed on the leaf `if`, yielding
  `def __call__(self, if: str | int, addr: str | int)` — a `SyntaxError`.
  `IRBuilder._to_field_name` already handled keywords for *model* fields, but
  the navigator's key signature bypassed it entirely.
  *Fix:* added `IRNavNode.key_params`, a list of `(python_name, yang_name)`
  pairs built through `_to_field_name`, and switched the template to it. The
  Python parameter is now `if_` while the wire key stays `if`. RESTCONF was
  never affected because it addresses keys positionally via
  `__call__(*keys)`; the test asserts that asymmetry explicitly.
  *Also fixed here:* the same `k.replace('-', '_')` would have mangled a legal
  YANG name that contains a literal underscore, so both protocols' identifier
  derivation now go through the one keyword-safe implementation.
  *Pinned by:* `test_list_key_named_like_python_keyword` (both protocols).

- **The `replace()` guard counted `config false` state leaves as deletions and
  blocked every legitimate partial-data replace.**
  *Symptom:* 10 live `ietf-interfaces` round-trips failed with
  `ValueError: replace() on InterfacesInterfaceItem would DELETE 13 field(s)
  that are not set: admin_status, if_index, oper_status, ...` — every one of
  the listed fields is operational **state**, not configuration.
  *Root cause:* the guard tested only `name not in model_fields_set`. A
  partially-read interface has most of its *state* leaves unset, and state
  never appears in a config body and cannot be deleted by an edit, so the
  guard fired on data that was never at risk.
  *Fix:* the guard now skips fields whose
  `json_schema_extra["is_config"]` is `False` (and, for NETCONF,
  `nc_operation`, which is an attribute rather than a data node). Config
  nodes are still refused loudly, which is the behaviour that matters.
  *Pinned by:* `test_replace_guard_ignores_state_fields`.

- **The generated NETCONF client could not be constructed by its own test
  suite, so the NETCONF SDK layer was never exercised in CI.**
  *Symptom:* all 3 NETCONF tests failed on every image with
  `SSHUnknownHostError: Unknown host key [5b:d7:...] for [127.0.0.1]`, i.e.
  the transport never opened.
  *Root cause:* the tests build the client through the generated
  `NetconfClient(...)` with no `verify` argument, so the secure default
  `verify=True` applied and paramiko rejected the simulator's per-container
  random host key. `tests/test_notconf_protocol.py` already opted out for its
  raw-ncclient path; the generated-client path did not.
  *Fix:* the 4 generated-client constructions now pass `verify=False`
  explicitly, with a comment recording that a real deployment must keep
  `verify=True`. No product default was weakened — this only fixed the
  harness.

- **NETCONF write tests asserted against a datastore nothing was written to.**
  *Symptom:* `test_netconf_sdk_crud_roundtrip` failed at `created entry not
  visible after edit-config` and `test_netconf_sdk_update_roundtrip` at
  `hostname still unset after baseline write`, on every candidate-capable
  image.
  *Root cause:* the NETCONF client defaults `default_target` to `candidate`
  whenever the device advertises it, and `auto_commit` now defaults to
  `False` (the deliberate safety fix — see the `auto_commit` entry above).
  The tests were written when `auto_commit` defaulted to `True`, so every
  write auto-committed; after the safety fix, the edit landed in `candidate`
  and the read of `running` correctly found nothing. The tests had been
  passing by accident, and the candidate datastore was never exercised
  explicitly.
  *Fix:* added `_commit_candidate()`, which runs the sequence `AGENTS.md`
  mandates — edit → `validate` → `commit` (RFC 6241 §8.6.4.1) — and skips
  `validate` when the device does not advertise `:validate`, because
  `<validate>` is optional (RFC 6241 §8.6.4.1) and the client already warns
  and returns `False` in that case.

- **The "every top-level node merged cleanly" test could not fail usefully, and
  then failed for the wrong reason.**
  *Symptom:* two successive shapes of this test: (a) swallowed every node
  error, so the suite stayed green while the device rejected all writes;
  (b) after the first fix, 7 hard failures of the form
  `top-level nodes failed: ietf_interfaces_interfaces_state: HTTP 404`.
  *Root cause:* (a) ignored the return value of the merge. (b) conflated two
  unrelated things: a node the backend cannot *read* at all — a documented
  notconf quirk, since state containers answer 404/400 — with a node the
  backend read and then *rejected a write to*. The first is a skip; only the
  second is a defect.
  *Fix:* split the tracking into `_NODE_READ_SKIPS` (tolerated, reported) and
  `_NODE_WRITE_FAILURES` (asserted empty), mirroring the assertion the NETCONF
  twin already made. An image that exposes no readable config at all
  (`notconf:latest`, the minimal base image) now `pytest.skip`s explicitly,
  because claiming "all nodes merged" over zero nodes is a vacuous pass.

- **The NETCONF CRUD test replaced a fresh minimal payload, which the guard
  correctly refused.**
  *Symptom:* `replace()` on `InterfacesInterfaceItem` reported it "would
  DELETE 4 field(s) that are not set: bind_ni_name, ipv4, ipv6,
  link_up_down_trap_enable".
  *Root cause:* the test rebuilt a minimal payload for the replace step. That
  payload is genuinely incomplete, and per RFC 6241 §8.2.1 an
  `operation="replace"` edit does overwrite the whole node, so omitting those
  subtrees really would delete them. The simulator additionally never returns
  those four leaves, so a complete body is unconstructable there.
  *Fix:* the live test now asserts the property that actually has value — a
  partial replace is refused **loudly** rather than silently deleting the
  subtrees — and then exercises the wire path via the explicit
  `allow_partial=True` opt-in. The guard's config-vs-state split is pinned
  offline.

- **The RESTCONF CRUD test repeated the same stale partial `replace()`.**
  *Symptom:* `test_restconf_sdk_crud_roundtrip` failed with
  `ValueError: replace() on InterfacesInterfaceItem would DELETE 4 field(s)
  that are not set: bind_ni_name, ipv4, ipv6, link_up_down_trap_enable`.
  *Root cause:* identical to the NETCONF twin above — the test built a fresh
  minimal payload for the replace step, which is genuinely incomplete and,
  per RFC 8040 §4.5, a PUT body is the complete resource.
  *Fix:* same treatment in both protocol twins: assert the loud refusal, then
  exercise the wire path via the explicit `allow_partial=True` opt-in. Both
  twins now assert the same safety property, which is what makes RESTCONF and
  NETCONF behaviourally symmetric here.

- **`decimal64` did not enforce `fraction-digits`, so an invalid value only
  failed at the device.**
  *Symptom:* `C.coarse` typed as `decimal64 { fraction-digits 2; }` accepted
  `Decimal("1.234567")` client-side, and the write was rejected by the device.
  *Correction to an earlier claim:* I had recorded that the RESTCONF
  `decimal64` serializer "may be lossy". That was wrong and is retracted —
  `format_at_least_two_places` only ever *pads* the scale (it never truncates),
  and every value round-trips exactly, including `1.5 -> "1.50"`,
  `100 -> "100.00"`, and high-precision values. Verified directly before
  changing anything.
  *Root cause:* the real gap was one level up, in validation:
  `_get_range_constraints` extracts `ge`/`le` but nothing read
  `fraction-digits`, so the scale constraint (RFC 7950 §9.3.2) was never
  modelled.
  *Fix:* the IR now carries `decimal_places` in the constraint map, which both
  protocol templates already render generically, so RESTCONF emits
  `Field(..., decimal_places=2)` and NETCONF `element(..., decimal_places=2)`.
  A value that violates the scale is now rejected locally with pydantic's
  `decimal_max_places` instead of round-tripping to the device.
  *Pinned by:* `test_decimal64_fraction_digits_enforced_locally` (both
  protocols, including that a `fraction-digits 6` sibling still accepts the
  value its stricter sibling rejects).

- **The generator used the OLDEST revision of every multi-revision module —
  the largest fidelity bug found in this audit.**
  *Symptom:* `test_restconf_all_config_nodes_retrieve_update` on
  `notconf-cisco-xr:2531` failed with
  `ValidationError: 2 validation errors for Cef: platform, platform-load-balance
  — Extra inputs are not permitted`. The device served `cef/platform/...`; the
  model described `cef/load-balance/...` with no `platform` at all, so every
  read of that node failed locally.
  *Root cause:* RFC 6022 §3.1.2 lets a server advertise several revisions of
  one module, and it encodes/returns data using the *newest* one unless the
  client asks for another. The downloader faithfully saved every advertised
  revision into one directory (`<name>@<rev>.yang`) and left the choice to
  pyang, which resolved the ambiguity by taking the oldest. Cisco IOS-XR
  advertises multiple revisions for **1199 of its modules**; after this fix,
  cleaning a real device's library removed 1800 stale schema files, so the
  majority of the generated model had described schemas the device was not
  using. Because the models are strict (`extra="forbid"`), this surfaced as a
  hard read failure rather than a silent mismatch — which is the one saving
  grace of `extra="forbid"`.
  *Fix:* the downloader now groups `<schemas>` entries by module identifier,
  keeps only the newest revision of each, says how many modules were affected,
  and fetches only those. Ordering uses a new `_revision_key` that parses the
  `YYYY-MM-DD[:HH:MM]` form from RFC 7950 §4.1, sorts an unparseable revision
  below every real one, and is total and deterministic.
  *Verified:* with the stale revisions removed, `notconf-cisco-xr:2531` goes
  from 1 failed to `5 passed, 2 skipped`.
  *Pinned by:* `test_revision_ordering_picks_newest_yang_revision`.

- **The SDK test suite exercised a *copy* of the downloader, not the
  downloader.**
  *Symptom:* after fixing the revision selection in `cli/downloader.py`,
  `notconf-cisco-xr:2531` still failed with the same `Cef: platform` error.
  The production fix was correct and simply was not being run.
  *Root cause:* `tests/test_sdk_generate.py::_download_yangs` was a
  "mirror of `YangDownloader.download_all`" pasted into the test file, and it
  had diverged — it deduped by *first-seen* identifier, keeping the oldest
  revision, while the shipped downloader kept all of them. Either way the test
  asserted against a code path no user ever runs, and a regression in the real
  downloader would have been invisible.
  *Fix:* the test now imports and calls the shipped `YangDownloader`, and
  asserts that no schema fetch failed. It also clears `temp/yang_modules/notconf`
  first, so a stale revision from an earlier run cannot be resolved by pyang and
  mask a revision-selection regression. Net effect: the integration suite
  exercises the download path users actually invoke.
  *Verified:* `notconf-cisco-xr:2531` is now `5 passed, 2 skipped`, and the
  downloaded library contains `0` modules with more than one revision.

- **`replace()` crashed with an opaque `AttributeError` when given a dict.**
  *Symptom:* `client.data.<list>(key).replace({"name": "lo100"})` raised
  `AttributeError: 'dict' object has no attribute 'model_fields'` from inside
  the guard. Found by re-verifying SR Linux after the guard was added.
  *Root cause:* the NETCONF navigator calls `_require_complete_for_replace(data,
  allow_partial)` and only *afterwards* delegates to `update()`, which is where
  a dict/XML/JSON string is coerced into a model. The guard therefore inspected
  the raw input: a bad error, and — more importantly — a silent bypass of a
  safety check for the most convenient input form. RESTCONF was unaffected
  because it already coerces before calling the guard.
  *Fix:* the guard takes the model class and coerces dict/XML/JSON input with
  the same rules `update()` uses before inspecting fields, so the check always
  sees a model. Both templates pass the class at every call site.
  *Pinned by:* `test_replace_guard_accepts_dict_input` (NETCONF).

- **`has_validate` was a method while its five sibling capability flags were
  attributes.**
  *Symptom:* `c.has_nmda()` raised `TypeError: 'bool' object is not callable`,
  and the converse trap existed too: `if client.has_validate:` is **always
  true** because a bound method is truthy, so validation would be silently
  skipped on a device that does not implement it.
  *Root cause:* `has_validate` was defined as a method that recomputed the
  capability on demand, while `has_candidate`, `has_writable_running`,
  `has_nmda`, `has_confirmed_commit` and `has_rollback_on_error` are plain
  booleans assigned in `__init__`.
  *Fix:* all six are now plain `bool` attributes, consistent with each other and
  with `auto_commit`. Recorded in `AGENTS.md` so a future change does not
  reintroduce a lone method among attributes.

- **`RestconfClient` had no `close()` at all — a protocol-parity break.**
  *Symptom:* `AttributeError: 'RestconfClient' object has no attribute 'close'`
  while `NetconfClient.close()` existed. Found by the G30 re-verification.
  *Root cause:* the NETCONF session manager gained explicit teardown this
  release; the RESTCONF one never did, so a generated client holding a
  `requests.Session` had no way to release its keep-alive sockets and TLS
  session, and a use-after-close produced `AttributeError` on `None` rather
  than a clear error.
  *Fix:* `close()` (idempotent), `__enter__`/`__exit__`, `__del__`, and a
  `RuntimeError("RESTCONF session is closed; construct a new RestconfClient.")`
  guard in `_request`, matching the NETCONF client exactly. AGENTS.md requires
  the public API to stay symmetrical, and a lifecycle method missing from one
  protocol is exactly that kind of divergence.
  *Pinned by:* `test_restconf_client_close_is_symmetric_with_netconf`.

Two further observations are recorded as *not* product defects, with evidence:

- Raw `<get>`/`<get-config>` on `notconf-ietf` returns an empty payload for
  every filter, including no filter at all, while `edit-config` returns
  `<ok/>`. The write is accepted and the read-back is empty, so the round-trip
  failure is a backend limitation, not a client fault. Confirmed with raw
  ncclient independently of the generated client.
- An xpath-filtered `<get>` times out on the simulator
  (`SHM event "oper get" ... processing timed out`). The generated client uses
  a **subtree** filter (RFC 6241 §6.4.3), which the simulator accepts, so the
  SDK is not on the wrong path.

### Planned (not in this change)

- Flatten `yang2sdk.plugin.src.*` → `yang2sdk.plugin.*` (cosmetic; deferred
  behind a regeneration regression run — touches pyang `--plugindir`
  resolution).
- Dependency pins (`uv lock`) for generated clients; field-level `deviated`
  flags (MANIFEST-level provenance shipped).
