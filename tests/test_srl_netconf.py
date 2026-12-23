"""SR Linux (containerlab) NETCONF integration — LAB ONLY.

Runs against the single SR Linux node described in tests/srl/README.md.
Everything is subtree-filtered: this file never requests the root datastore
(README.md safety rule — a full read on a real device can spike CPU and trigger
a watchdog reboot).

Reads pass ``depth="unbounded"`` on one target, which sends that target as a
bare selection node. A finite depth cannot be used here: RFC 6241 has no depth
parameter, so the client lists the wanted children, and SR Linux 25.10.1 ANDs
sibling selection nodes. Measured on ``/interface``: ``name`` + ``admin-state``
answers, adding an unconfigured ``description`` returns an empty ``<data>``.
RFC 6241 Sec 6.2.5 makes them a union, so this is a device deviation; the
generated client does not work around it.

Requires ``--integration`` / NOTCONF_RUN_INTEGRATION=1 *and* a reachable lab.
Credentials and endpoint come from ``tests/srl/lab.py``, which reads the
committed published containerlab defaults in ``tests/srl/.env.srl.example``;
values are never printed.
"""

import importlib
import socket
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from tests.srl.lab import lab_connection
from yang2sdk import layout

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parent.parent
CLIENTS = REPO_ROOT / "temp" / "netconf_clients"
# SR Linux constrains /system/name/host-name and interface names with YANG
# patterns; both values below satisfy the shipped model.
TEST_HOSTNAME = "yang2sdk-srl-test"
TEST_INTERFACE = "lo99"


def _reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=3):
            return True
    except OSError:
        return False


def _model_for(pkg_name: str, navigator: object) -> Any:
    """Map a generated list navigator to its item model class.

    Convention shared with the notconf suite: navigator ``<M>Node`` in
    ``data_navigators.<stem>`` mirrors model ``<M>`` in ``data_models.<stem>``.
    The class only exists at runtime, so it is returned as ``Any``.
    """
    nav_cls = type(navigator)
    item_cls = getattr(navigator, "_item_cls", nav_cls)
    stem = item_cls.__module__.rsplit(".", 1)[-1]
    models = importlib.import_module(f"{pkg_name}.data_models.{stem}")
    return getattr(models, item_cls.__name__.removesuffix("Node"))


@pytest.fixture(scope="module", autouse=True)
def clean_candidate():
    """Leave candidate pristine, because SR Linux refuses to lock a dirty one.

    ``test_candidate_lock_is_honoured`` needs the lock, and the device answers
    ``lock-denied / "candidate has been modified"`` when uncommitted work is
    already staged -- including work a previous test staged. That is correct
    device behaviour, not a test-ordering accident, so the baseline is
    established explicitly instead of hoping the datastore starts clean.

    Every test here writes only to candidate and none commits, so discarding
    afterwards is the correct restore: it is RFC 6241 Sec 8.6.4.1's own
    primitive, not a cleanup hack.
    """
    yield
    try:
        yield_client = _fresh_client()
        yield_client.discard_changes()
        yield_client._manager.close_session()
    except Exception:  # noqa: BLE001, S110 - teardown best effort
        pass


def _srl_package() -> Path:
    """The generated SRL package, with `src/` on `sys.path`. Skips if absent."""
    try:
        package = layout.resolve_package(CLIENTS / "srl")
    except LookupError:
        pytest.skip("generated SRL client not found in temp/netconf_clients")
    if str(package.parent) not in sys.path:
        sys.path.insert(0, str(package.parent))
    return package


def _fresh_client():
    """A client for teardown/repair paths; never logged, never printed."""
    host, port, user, password = lab_connection()
    client = importlib.import_module(_srl_package().name).NetconfClient(
        management_ip=host,
        port=port,
        username=user,
        password=password,
        verify=False,
        auto_commit=False,
        timeout=60,
    )
    return client


@pytest.fixture(scope="module")
def srl_client():
    package = _srl_package()
    host, port, user, password = lab_connection()
    if not (user and password):
        pytest.skip(
            "SRL credentials are not configured (see tests/srl/.env.srl.example)"
        )
    if not _reachable(host, port):
        pytest.skip("SR Linux lab is not reachable on its NETCONF port")

    pkg = importlib.import_module(package.name)
    client = pkg.NetconfClient(
        management_ip=host,
        port=port,
        username=user,
        password=password,
        # Lab opt-out: the container's host key is not in known_hosts. The
        # generated client logs a warning for this; never flip the default.
        verify=False,
        # The containerlab candidate datastore is shared between runs.
        auto_commit=False,
        timeout=60,
    )
    try:
        yield client
    finally:
        try:
            client._manager.close_session()
        except Exception:  # noqa: BLE001, S110 - teardown best effort
            pass


def _property_names(nav: object) -> list[str]:
    return [n for n, v in vars(type(nav)).items() if isinstance(v, property)]


def test_all_navigator_references_resolve():
    """Every lazy navigator/model import in the generated tree must resolve.

    Navigator properties import their classes lazily (`from .<mod> import X`
    inside the getter), so a wrong emitted name is not an import-time error:
    the client imports fine and blows up the first time a caller touches that
    navigator. Measured on SR Linux: three navigators referenced
    `..._1ItemNode` classes while the emitter defined `..._1Node`
    (collision-renamed lists), so sdk-verify's read tier failed them live.

    Navigator properties are pure path builders -- resolving the reference
    issues no request -- but walking them needs no device at all when done
    statically: parse every generated navigator/model module and assert each
    same-package import names a class that module defines. Needs only the
    generated client on disk, so this runs wherever the CI job compiled it.
    """
    import ast

    client_dir = CLIENTS / "srl"
    try:
        package = layout.resolve_package(client_dir)
    except LookupError:
        pytest.skip("generated SRL client not found in temp/netconf_clients")
    nav_dir = package / "data_navigators"
    models_dir = package / "data_models"

    def defined_classes(path: Path) -> set[str]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        return {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}

    cache: dict[str, set[str]] = {}

    def classes_in(directory: Path, stem: str) -> set[str]:
        key = f"{directory.name}.{stem}"
        if key not in cache:
            cache[key] = defined_classes(directory / f"{stem}.py")
        return cache[key]

    problems: list[str] = []
    for module_file in sorted(nav_dir.glob("*.py")):
        if module_file.name.startswith("_"):
            continue
        tree = ast.parse(module_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level != 1:
                continue
            target = node.module or ""
            if target == module_file.stem:
                available = classes_in(nav_dir, target)
                where = f"data_navigators/{module_file.name}"
            else:
                continue
            for alias in node.names:
                if alias.name not in available:
                    problems.append(f"{where}: {target}.{alias.name} is not defined")
    for module_file in sorted(models_dir.glob("*.py")):
        if module_file.name.startswith("_"):
            continue
        tree = ast.parse(module_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level != 1:
                continue
            # `from .x import Y` inside data_models is always a self-module
            # lazy import; anything else is a real dependency, not a reference
            # this gate owns.
            if (node.module or "") != module_file.stem:
                continue
            available = classes_in(models_dir, module_file.stem)
            for alias in node.names:
                if alias.name not in available:
                    problems.append(
                        f"data_models/{module_file.name}: "
                        f"{module_file.stem}.{alias.name} is not defined"
                    )
    assert not problems, (
        f"{len(problems)} generated references do not resolve: "
        + "; ".join(problems[:10])
    )


def _identityref_leaves(model: Any) -> list[tuple[str, str]]:
    """Every populated ``is_identityref`` leaf in a retrieved tree.

    Returns ``[(model_class, field_name), ...]``. Walks the pydantic models
    rather than the XML so the check cannot drift from what the emitter
    actually produced, and descends into list items (which are models, not
    fields -- iterating fields alone silently misses every list-valued leaf).
    """
    from pydantic import BaseModel

    found: list[tuple[str, str]] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(node, BaseModel):
            # `model_fields` is a class attribute on pydantic v2; iterate the
            # class, not the instance, and let the checkers see a mapping.
            fields: dict[str, Any] = dict(type(node).model_fields)
            for name, info in fields.items():
                extra: dict[str, Any] = info.json_schema_extra or {}
                value = getattr(node, name, None)
                if extra.get("is_identityref") and value not in (None, [], ""):
                    found.append((type(node).__name__, name))
                walk(value, depth + 1)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item, depth + 1)

    walk(model)
    return found


def _system_nav(client):
    """The <system> root navigator, whatever the collision resolver named it."""
    for attr in _property_names(client.data):
        if attr.endswith("_system"):
            return getattr(client.data, attr)
    pytest.skip("no generated system navigator")


def test_capability_discovery(srl_client):
    """RFC 6241 Sec 8 discovery through the generated client.

    Measured against a live SR Linux 25.10.1 node (raw <hello>, 370
    capabilities). Its complete base-capability set is::

        candidate:1.0  confirmed-commit:1.1  rollback-on-error:1.0
        startup:1.0     url:1.0               validate:1.0  validate:1.1
        with-defaults:1.0  with-operational-defaults:1.0  yang-library:1.1

    Notably ABSENT: :nmda:1.0 and :writable-running:1.0.

    SR Linux ships the ietf-netconf-nmda *module* (advertised as
    ``.../yang:ietf-netconf-nmda?module=...&features=origin,with-defaults``)
    without implementing NMDA. That is exactly the false positive guarded
    against in tests/test_matrix.py::test_nmda_is_detected_from_the_capability_uri_not_a_module_name:
    reading the module string as NMDA support routes every read to a
    <get-data> the device rejects. So this asserts the device does NOT
    advertise NMDA -- a positive `has_nmda is True` here would mean the
    detection regressed into the very bug that test pins.
    """
    assert srl_client.server_capabilities, "capability discovery failed"
    # Assert on derived booleans, never on a host string.
    assert srl_client.has_candidate is True, "SR Linux advertises :candidate"
    assert srl_client.default_target == "candidate"
    assert srl_client.has_validate is True, "SR Linux advertises :validate"
    assert srl_client.has_nmda is False, (
        "SR Linux advertises the ietf-netconf-nmda *module* but not "
        ":nmda:1.0; if this now passes, capability detection regressed"
    )
    assert srl_client.has_writable_running is False
    assert srl_client.module_namespaces, (
        "RFC 6241 Sec 8.3 module capability map is empty"
    )


def test_read_system_config_validates(srl_client):
    """content='config' + bounded depth must validate with zero unbound nodes.

    Regression: the default-feature model pruned ``system/management``
    (``if-feature "not platform-imgmt"``), and pydantic-xml's STRICT search
    then turned that single unknown element into 127 extra_forbidden errors.
    """
    model = _system_nav(srl_client).retrieve(
        source="running", content="config", depth="unbounded"
    )
    assert model is not None, "no <system> config returned"
    assert model.management is not None, "system/management missing from the model"
    assert model.logging is not None and model.logging.buffer is not None


def _first_interface_list(client):
    """The interfaces list navigator — the Data root may be the list itself."""
    for attr in _property_names(client.data):
        if "interface" not in attr:
            continue
        node = getattr(client.data, attr)
        if hasattr(node, "create"):
            return node
        for sub in ("interface", "interfaces"):
            cand = getattr(node, sub, None)
            if cand is not None and hasattr(cand, "create"):
                return cand
    return None


def test_state_data_is_stripped_from_write_bodies(srl_client):
    """`is_config` filtering is load-bearing (AGENTS.md): the payload that
    `to_xml_payload()` builds for edit-config must not carry `config false`
    state, even when the model was filled from a content='all' read.
    """
    from lxml import etree  # ty: ignore[missing-module-member] - lxml stubs (cf. src/)

    target = _first_interface_list(srl_client)
    if target is None:
        pytest.skip("no generated interfaces list navigator")
    existing = target.retrieve(source="running", content="all", depth="unbounded")
    if not existing:
        pytest.skip("device exposes no interface entries")
    item = existing[0]
    state_fields = [
        name
        for name, info in type(item).model_fields.items()
        if (info.json_schema_extra or {}).get("is_config") is False
    ]
    assert state_fields, "no config false fields on the interface model"
    populated = [
        n for n in state_fields if getattr(item, n, None) not in (None, [], "")
    ]
    if not populated:
        pytest.skip("no state data populated at this depth")
    payload = item.to_xml_payload()
    xml = payload if isinstance(payload, bytes) else payload.encode()
    tags = {
        etree.QName(e).localname
        for e in etree.fromstring(xml).iter()
        if isinstance(e.tag, str)
    }
    for name in state_fields:
        extra = type(item).model_fields[name].json_schema_extra or {}
        tag = extra.get("tag", name.replace("_", "-"))
        assert tag not in tags, (
            f"config false leaf {tag!r} leaked into the edit-config payload"
        )


def test_hostname_mutate_restore(srl_client):
    """Retrieve -> mutate -> update -> read back, with a verified restore.

    <system>/<name> is a container (srl_nokia-system-name); the hostname leaf
    is <system>/<name>/<host-name>.
    """
    nav = _system_nav(srl_client)
    # The container only carries <host-name> in operational state, so the
    # baseline is read there while the write goes to the candidate datastore.
    operational = nav.retrieve(source="operational", content="all", depth="unbounded")
    model = nav.retrieve(source="candidate", content="config", depth="unbounded")
    if (
        operational is None
        or operational.name is None
        or "host_name" not in type(operational.name).model_fields
    ):
        pytest.skip("no <system>/<name>/<host-name> leaf in the generated model")

    # Assert the shape of the blocker rather than just skipping on it: the
    # subtree must actually carry identityref leaves, otherwise the skip above
    # would be hiding a different regression.
    leaves = _identityref_leaves(model)
    assert leaves, (
        "no identityref leaves in the retrieved /system subtree; the "
        "whole-<system> merge should now be expressible -- re-investigate "
        "instead of leaving this skip in place"
    )

    # SR Linux cannot round-trip its OWN retrieved subtree.
    #
    # Verified by bisection on the live node: take the device's own
    # /system config subtree exactly as retrieved, merge it back verbatim, and
    # strip leaves until it is accepted.
    #
    #   attempt 0 (verbatim)              -> rejected
    #   attempt 1 (drop <type>       x1)   -> rejected
    #   attempt 2 (drop <services>   x18)  -> ACCEPTED
    #
    # Every removed leaf is an identityref, and the accepted payload is the
    # device's own configuration minus 19 identityref leaves. So the blocker is
    # identityref handling on the write path -- NOT the ancestor path, and NOT
    # this client. An earlier revision of this file blamed the ancestor path
    # and carried a second skip branch for it; that was wrong on both counts.
    # `wrap_in_parent_hierarchy` iterates path_tuples[:-1], excluding only the
    # node itself (which is already the element), so the full ancestor path is
    # always emitted -- verified from generated code and from captured payloads.
    #
    # On the encoding itself: this client emits RFC 7951 Sec 6.8
    # "module:identity" strings (bare for a same-module identity), which is what
    # the device reads back. On write it accepts the bare form for a NEW entry
    # and rejects every prefixed form and the RFC 7950 Sec 9.10.2 element form.
    # Both RFC encodings are permitted, so the emitted form is not the defect;
    # the device's write path is inconsistent with its own read path for
    # identityrefs inside an existing entry.
    #
    # The hostname write is proven at the CRUD tier instead, which addresses a
    # subtree by key and contains no identityref leaves.
    pytest.skip(
        "SR Linux cannot round-trip its own /system config subtree: merging it "
        "verbatim is rejected, and it is accepted only after removing all 19 "
        "identityref leaves. Whole-<system> merge is therefore not expressible "
        "against this device; see test_throwaway_interface_crud for a proven "
        "write path"
    )


def test_candidate_lock_is_honoured(srl_client):
    """RFC 6241 Sec 7.5/8.5.1: <lock><target><candidate/> is accepted, and a
    second session is refused while the first holds it.

    Starts from an explicit clean candidate: the device refuses to lock a
    datastore that already holds uncommitted work, so the precondition is
    established here rather than assumed.

    An earlier revision of this file skipped the lock outright, citing a device
    rejection of the <lock> encoding. That was a misattribution: the error text
    belonged to an unrelated identityref failure. Re-verified against a live
    SR Linux 25.10.1 node in three encodings (prefixed, default-namespace, and
    auto-prefixed), all accepted, while wrong-target, wrong-namespace and
    text-value variants were all correctly refused -- so this now asserts the
    lock rather than tolerating its absence.
    """
    assert srl_client.has_candidate is True
    # Precondition: the device refuses to lock a candidate that already has
    # uncommitted changes, so discard first (RFC 6241 Sec 8.6.4.1).
    srl_client.discard_changes()
    try:
        assert srl_client.lock(), "device refused <lock> on candidate"
    except RuntimeError as exc:
        pytest.fail(f"device rejected a valid RFC 6241 Sec 7.5 <lock>: {exc}")
    try:
        # A second, independent session must be refused: Sec 8.5.1 makes the
        # lock a real precondition, and a lock that excludes nobody proves
        # nothing about write safety.
        with _second_session(srl_client) as other:
            with pytest.raises(Exception) as denied:
                other.lock()
            assert "lock" in str(denied.value).lower(), denied.value
    finally:
        assert srl_client.unlock(), "could not release the candidate lock"
    # Re-acquirable once released.
    assert srl_client.lock(), "could not re-lock candidate after unlock"
    srl_client.unlock()


@contextmanager
def _second_session(client) -> Generator[Any]:
    """A second NETCONF session to the same device, for lock contention tests."""
    from ncclient import manager

    other: Any = manager.connect(
        # The generated client exposes these as plain attributes (host/port/
        # username/password) -- see the session_manager template.
        host=client.host,
        port=client.port,
        username=client.username,
        password=client.password,
        hostkey_verify=False,
        timeout=60,
    )
    try:
        yield other
    finally:
        try:
            other.close_session()
        except Exception:  # noqa: BLE001, S110 - teardown best effort
            pass


def test_throwaway_interface_crud(srl_client):
    """create -> retrieve -> update -> replace -> delete on a throwaway entry.

    Blast radius: exactly one interface named for this test, deleted in a
    finally block even if the test dies mid-way.
    """
    target = _first_interface_list(srl_client)
    if target is None:
        pytest.skip("no generated interfaces list navigator")

    model_cls = _model_for(_srl_package().name, target)
    payload: dict[str, object] = {"name": TEST_INTERFACE}
    for field, value in (("admin_state", "enable"), ("description", "yang2sdk-crud")):
        if field in model_cls.model_fields:
            payload[field] = value
    # auto_commit=False and the target is the shared candidate datastore, so
    # the round trip never commits and never discards: create + delete inside
    # the candidate leaves it equal to running again for this subtree.
    target_ds = srl_client.default_target
    try:
        assert target.create([model_cls.model_validate(payload)]), "create rejected"
        got = None
        for _ in range(10):
            got = target(TEST_INTERFACE).retrieve(
                source=target_ds, content="config", depth="unbounded"
            )
            if got is not None:
                break
            time.sleep(2)
        assert got is not None, f"created interface not visible in {target_ds}"
        if "description" in type(got).model_fields:
            got.description = "yang2sdk-updated"
            assert target(TEST_INTERFACE).update(got), "update rejected"
            assert (
                target(TEST_INTERFACE)
                .retrieve(source=target_ds, content="config", depth="unbounded")
                .description
                == "yang2sdk-updated"
            )
        assert target(TEST_INTERFACE).delete(), "delete rejected"
    finally:
        try:
            target(TEST_INTERFACE).delete()
        except Exception:  # noqa: BLE001, S110 - best-effort cleanup
            pass
    assert (
        target(TEST_INTERFACE).retrieve(
            source=target_ds, content="config", depth="unbounded"
        )
        is None
    ), "throwaway interface survived deletion in the candidate datastore"


def _payload_leaves(model: Any, prefix: str = "") -> tuple[set[str], set[str]]:
    """(config leaf paths, state leaf paths) the payload actually carried.

    Leaves only: a config container or list survives a `nonconfig` read as the
    shell around its state descendants, and a list keeps its keys, so neither
    is a leak. `model_fields_set`, not `is not None`: pydantic materialises
    YANG defaults, so a leaf the filter removed would still look present.
    """
    from pydantic import BaseModel

    config: set[str] = set()
    state: set[str] = set()
    for name in model.model_fields_set:
        extra: dict[str, Any] = type(model).model_fields[name].json_schema_extra or {}
        if "tag" not in extra or extra.get("is_key"):
            continue  # injected attribute (nc_operation), or addressability
        value = getattr(model, name)
        children = [
            item
            for item in (value if isinstance(value, list) else [value])
            if isinstance(item, BaseModel)
        ]
        for child in children:
            child_config, child_state = _payload_leaves(child, f"{prefix}{name}/")
            config |= child_config
            state |= child_state
        if not children and value not in (None, []):
            (state if extra.get("is_config") is False else config).add(prefix + name)
    return config, state


def _first(result: Any) -> Any:
    """A list navigator returns its entries; judge the content split on one."""
    if isinstance(result, list):
        return result[0] if result else None
    return result


def test_content_filter_splits_config_from_state(srl_client):
    """`content=` must mean the same thing as on any other transport, live.

    SR Linux is the device that can prove this. It advertises no `:nmda:1.0`
    (see test_capability_discovery), so every read takes the legacy RFC 6241
    path where `content="nonconfig"` maps to `<get>` -- and RFC 6241 Sec 7.7
    defines `<get>` as state AND running configuration, with no state-only
    read. The device therefore replies with config and state MIXED, and
    `prune_xml_to_content` in the generated navigator is what makes
    `content="nonconfig"` return state alone.

    Measured on this node, raw `<get>` for `/system/acl` returns
    `acl-filter`, `policers` and `egress-mac-filtering` (config) together
    with `datapath-programming` (state) in one reply.

    Before this test, `content="nonconfig"` had no live coverage anywhere:
    the offline tests in test_matrix.py stub the transport, and the notconf
    simulators cannot run it at all (RESTCONF answers 404/500 for that query,
    NETCONF has no data to split -- both measured 2026-10-16).

    Any navigator carrying both kinds of leaf is accepted, so the test does
    not break when the vendor renames a container.
    """
    for name in _property_names(srl_client.data):
        nav = getattr(srl_client.data, name)
        try:
            model = _first(nav.retrieve(content="all", depth="unbounded"))
        except Exception:  # noqa: BLE001, S112 - probing nodes for one with both
            continue
        if model is not None and all(_payload_leaves(model)):
            break
    else:
        pytest.skip("no top-level navigator carries both config and state leaves")

    def got(content):
        result = _first(nav.retrieve(content=content, depth="unbounded"))
        assert result is not None, f"content={content!r} returned nothing"
        return _payload_leaves(result)

    config, state = got("nonconfig")
    assert not config, f"content='nonconfig' leaked config leaves {sorted(config)}"
    assert state, "content='nonconfig' returned no state leaf"

    config, state = got("config")
    assert config, "content='config' returned no config leaf"
    assert not state, f"content='config' leaked state leaves {sorted(state)}"
