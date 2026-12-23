"""
YANG to Pydantic v2 converter plugin (Refactored to IR + Jinja2)

Converts YANG modules to Pydantic v2 Python classes with proper handling of:
- Data nodes (container, list, leaf, leaf-list, choice/case)
- Groupings and uses statements
- RPCs and notifications
- Type mappings with validation
- RFC 7951 JSON encoding compliance
"""

import ast
import builtins
import json
import optparse
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from pyang import plugin

from yang2sdk import layout
from yang2sdk.plugin.src.ir import IRBuilder

TEMPLATES_DIR = Path(__file__).parent / "templates"


def _sdk_options() -> list:
    return [
        optparse.make_option(
            "--sdk-output-dir",
            dest="sdk_output_dir",
            default="./generated_sdk",
            help="Output directory",
        ),
        optparse.make_option(
            "--sdk-config-only",
            dest="sdk_config_only",
            action="store_true",
            help="Only config true nodes",
        ),
        optparse.make_option(
            "--sdk-device",
            dest="sdk_device",
            default="",
            help="Device name for package provenance (PEP440 pkg <device>_<version>).",
        ),
        optparse.make_option(
            "--sdk-device-version",
            dest="sdk_device_version",
            default="",
            help="Device OS version for package provenance.",
        ),
        optparse.make_option(
            "--sdk-package-version",
            dest="sdk_package_version",
            default="",
            help="PEP440 package version (defaults to device version).",
        ),
        optparse.make_option(
            "--sdk-deviation-module",
            dest="sdk_deviation_module",
            action="append",
            default=[],
            help="Deviation module file applied (repeatable, recorded in MANIFEST).",
        ),
        optparse.make_option(
            "--sdk-feature",
            dest="sdk_feature",
            action="append",
            default=[],
            help="Enabled feature mod:feature (repeatable, recorded in MANIFEST).",
        ),
        optparse.make_option(
            "--sdk-features-source",
            dest="sdk_features_source",
            default="none",
            help="Where the effective feature set came from: "
            "device|manual|device+manual|none (recorded in MANIFEST).",
        ),
    ]


def _add_sdk_options_once(optparser) -> None:
    # Both restconf/netconf plugins register in one pyang process; adding the
    # same option twice raises OptionConflictError (breaks in-process compile
    # used by tests). Add only missing options.
    try:
        existing = set()
        for grp in getattr(optparser, "option_groups", []):
            for opt in getattr(grp, "option_list", []):
                existing.update(getattr(opt, "_long_opts", []))
        for opt in getattr(optparser, "option_list", []):
            existing.update(getattr(opt, "_long_opts", []))
    except Exception:  # noqa: BLE001 -- optparse internals vary; fall back to try/add
        existing = set()
    missing = [o for o in _sdk_options() if o._long_opts[0] not in existing]
    if not missing:
        return
    g = optparser.add_option_group("Pydantic output specific options")
    g.add_options(missing)


def _package_name(ctx) -> str:
    """The installable distribution name: ``<device>_<device-version>``."""
    return layout.package_name(
        getattr(ctx.opts, "sdk_device", ""),
        getattr(ctx.opts, "sdk_device_version", ""),
    )


def _package_dirs(output_dir: str, pkg_name: str) -> tuple[Path, Path]:
    """``(project_dir, package_dir)``; see `yang2sdk.layout` for the layout."""
    return layout.package_dirs(output_dir, pkg_name)


def _reset_package_dir(package_dir: Path) -> None:
    """Create the package dir, dropping a previous compile's modules first.

    The old two-copy emitter rebuilt the *published* copy from scratch on every
    run (``rmtree`` + ``copytree``), so a recompile with fewer roots could not
    leave an orphan ``data_models/<removed-root>.py`` behind. The tree is now
    written in place, so that guarantee has to be kept explicitly: an orphan
    module still imports, and it would ship inside the wheel as a model no
    current YANG describes.
    """
    if package_dir.is_dir():
        for sub in ("data_models", "data_navigators"):
            stale = package_dir / sub
            if stale.is_dir():
                shutil.rmtree(stale)
    package_dir.mkdir(parents=True, exist_ok=True)


def _refuse_on_stale_output(output_dir: str, pkg_name: str) -> None:
    """Refuse to generate into a container that holds another client.

    See `yang2sdk.layout.stale_entries` for why this is a refusal rather than
    a cleanup.
    """
    stale, legacy = layout.stale_entries(output_dir, pkg_name)
    if not stale and not legacy:
        return
    print(
        f"Error: refusing to generate: {output_dir} already contains output "
        f"that is not {pkg_name!r}.",
        file=sys.stderr,
    )
    for name in stale:
        print(f"  stale package: {name}/", file=sys.stderr)
    for name in legacy:
        print(f"  legacy flat copy: {name}", file=sys.stderr)
    print(
        "  --output-dir is a container for one generated client. Remove the "
        "entries above (they are previous compiles, not inputs) or pass a "
        "fresh --output-dir.",
        file=sys.stderr,
    )
    sys.exit(1)


def _pep440_version(raw: str) -> str:
    # Best-effort OS-version → PEP440 (23.4R1 → 23.4.1, 10.4-4 → 10.4.4).
    v = re.sub(r"[^0-9A-Za-z_.+-]", ".", raw.strip())
    v = re.sub(r"[Rr](\d+)", r".\1", v)
    v = v.replace("-", ".").replace("_", ".")
    v = re.sub(r"\.+", ".", v).strip(".")
    return v or "0.0.0"


def _refuse_on_error(ctx, modules) -> bool:
    """Exit before writing anything if YANG errors survived --ignore-error.

    pyang prints errors and then calls the emitter anyway, exiting non-zero
    only afterwards, so without this both happen: a complete client on disk
    AND a failure for the same run. Measured 2026-10-16 with a `confirmation`
    statement (which belongs to ietf-yang-metadata, not the core grammar): the
    models were byte-identical to a clean compile and the exit was still 1.
    Two ways that misleads -- a CI job reddens on a good artifact, and a human
    trusting "Generated SDK in: <dir>" publishes a model built from rejected
    YANG.
    """
    unsuppressed = _unsuppressed_errors(ctx, modules)
    if not unsuppressed:
        return False
    tags = sorted({tag for _, tag, _ in unsuppressed})
    print(
        f"Error: refusing to generate: {len(unsuppressed)} YANG error(s) "
        f"({', '.join(tags)}). No client written. Fix the model, or pass "
        "--ignore-error <TAG> for the errors you accept.",
        file=sys.stderr,
    )
    if "PATTERN_ERROR" in tags:
        print(
            "hint: a YANG `pattern` is an XML Schema regular expression "
            "(RFC 7950 Sec 9.4.5), and libxml2's XSD engine implements "
            "neither Python's lookahead/lookbehind nor its backreferences. A "
            "vendor pattern using `(?!...)` is therefore refused here even "
            "though Python's `re` would accept it. `--ignore-error "
            "PATTERN_ERROR` accepts the model and KEEPS the constraint: the "
            "pattern is read from the statement itself (not from pyang's "
            "compiled type), emitted as a Python regex, and compiled before "
            "the client is written.",
            file=sys.stderr,
        )
    sys.exit(1)


def _refuse_on_pattern_error(problems: list[str]) -> None:
    """Refuse a pattern the generated client could not enforce.

    ``check_pattern`` runs ``re.match`` when a value is *assigned*, so an
    untranslatable pattern never fails generation, import or installation --
    it fails the first caller that sets the leaf, with a traceback pointing at
    generated code in *their* project. That is the same failure class
    ``_validate_generated`` refuses for syntax; it just hides one step later.

    Measured: `pattern "\\p{IsBasicLatin}+"` is a valid XML Schema regex that
    libxml2 accepts, ``re`` rejects, and the emitter used to ship as
    ``check_pattern('^(?:\\p{IsBasicLatin}+)$', v)`` -- a model that imported
    fine and raised ``re.error: bad escape \\p`` on ``Model(leaf="abc")``.
    """
    if not problems:
        return
    # `build()` intentionally walks top-level containers twice (once to name
    # them, once through the module root model so collision renames propagate),
    # and `_register_model` only dedupes the models -- the walk itself runs
    # again, so the same leaf would be reported twice. Report each pattern once.
    problems = list(dict.fromkeys(problems))
    print(
        f"Error: refusing to generate: {len(problems)} YANG pattern(s) cannot "
        "be expressed as a Python regular expression. No client written, "
        "because the pattern is enforced by `re.match` when a value is "
        "assigned: shipping it would raise `re.error` in the caller's project "
        "instead of here. Fix the pattern, or replace it with a deviation "
        "module (RFC 7950 Sec 7.20.3, --deviation-module).",
        file=sys.stderr,
    )
    for problem in problems:
        print(f"  {problem}", file=sys.stderr)
    sys.exit(1)


def _unsuppressed_errors(ctx, modules) -> list[tuple]:
    """Errors pyang would actually REPORT, minus anything downgraded.

    pyang filters three times before printing, and this guard has to apply the
    same filters or it becomes stricter than the tool it wraps:

    * the blanket ``--ignore-errors`` empties ``ctx.errors`` outright;
    * a per-tag ``--ignore-error`` skips printing but leaves the entry there;
    * and, crucially, ``setup_fmt`` sets ``ctx.implicit_errors = False``, which
      makes pyang skip errors belonging to modules pulled in by ``import`` rather
      than named on the command line (pyang_tool.py:502-509). Those entries stay
      in ``ctx.errors``.

    Without that third filter the guard refused to generate on the SR Linux
    tree: 58 errors, all UNUSED_IMPORT / XPATH_NODE_NOT_FOUND1 from implicitly
    imported modules, none of which pyang prints. The guard must be exactly as
    strict as the reporting, or a green blocking job turns red.
    """
    from pyang import error as pyang_error

    opts = ctx.opts
    if getattr(opts, "ignore_errors", False):
        return []
    ignored = set(getattr(opts, "ignore_error_tags", None) or [])
    # pyang's own rule (pyang_tool.py:512-522): a warning-level tag is only a
    # failure when the operator promoted it with `--errors`. Without this the
    # guard refused the SR Linux tree on 43 UNUSED_IMPORT / XPATH_NODE_NOT_FOUND1
    # entries that pyang prints as `warning:` and does not fail on.
    promoted = set(getattr(opts, "errors", None) or [])
    modulenames = {m.arg for m in modules}
    # pyang's `filenames` is a local in run() (pyang_tool.py:230), not an
    # option, so it cannot be read off ctx.opts. The command-line files become
    # modules carrying that same path as `.ref`, which is where it comes from.
    filenames = {getattr(m, "ref", None) for m in modules}

    out: list[tuple] = []
    for entry in getattr(ctx, "errors", []):
        epos, etag, _eargs = entry
        if etag in ignored:
            continue
        level = pyang_error.err_level(etag)
        if pyang_error.is_warning(level) and etag not in promoted:
            continue
        top = getattr(epos, "top", None)
        if (
            getattr(ctx, "implicit_errors", True) is False
            and top is not None
            and top.arg not in modulenames
            and (
                not hasattr(top, "i_modulename") or top.i_modulename not in modulenames
            )
            and epos.ref not in filenames
        ):
            continue
        out.append(entry)
    return out


def _package_context(ctx, modules, ir_modules, protocol: str) -> dict:
    device = getattr(ctx.opts, "sdk_device", "") or "device"
    device_version = getattr(ctx.opts, "sdk_device_version", "") or "0.0.0"
    pkg_version_raw = getattr(ctx.opts, "sdk_package_version", "") or device_version
    deviations = list(getattr(ctx.opts, "sdk_deviation_module", None) or [])
    features = list(getattr(ctx.opts, "sdk_feature", None) or [])
    try:
        from yang2sdk import __version__ as gen_version
    except Exception:  # noqa: BLE001 -- installed metadata may be missing
        gen_version = "unknown"
    pkg_name = _package_name(ctx)
    pkg_version = _pep440_version(pkg_version_raw)
    mods = []
    for m, ir in zip(modules, ir_modules):
        rev = ""
        try:
            r = m.search_one("revision")
            rev = r.arg if r else ""
        except Exception:  # noqa: BLE001 -- pyang AST variance
            rev = getattr(ir, "revision", "")
        mods.append(
            {
                "name": m.arg,
                "revision": rev or getattr(ir, "revision", ""),
                "namespace": getattr(ir, "namespace", ""),
            }
        )
    # Reproducibility: a wall-clock stamp makes two compiles of identical YANG
    # differ, so `diff -r` can never be clean and no generated output can ever
    # be committed as a golden fixture. Honour SOURCE_DATE_EPOCH (the
    # reproducible-builds convention) and omit the field entirely otherwise,
    # so the default build is byte-identical run to run.
    created_utc = ""
    source_date_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if source_date_epoch:
        try:
            created_utc = (
                datetime.fromtimestamp(int(source_date_epoch), tz=UTC)
                .isoformat()
                .replace("+00:00", "Z")
            )
        except (ValueError, OverflowError, OSError):
            created_utc = ""
    return {
        "package_name": pkg_name,
        "package_version": pkg_version,
        "device": device,
        "device_version": device_version,
        "protocol": protocol,
        "generator_version": gen_version,
        "modules": mods,
        "deviations": deviations,
        "features": features,
        "features_source": getattr(ctx.opts, "sdk_features_source", "none") or "none",
        "created_utc": created_utc,
    }


def pyang_plugin_init():
    """Register the plugin"""
    plugin.register_plugin(Yang2Restconf())
    plugin.register_plugin(Yang2Netconf())


class Yang2Restconf(plugin.PyangPlugin):
    """Main plugin class for YANG to Pydantic conversion"""

    def __init__(self):
        plugin.PyangPlugin.__init__(self, "yang2restconf")
        self.multiple_modules = True

    def add_output_format(self, fmts):
        fmts["restconf"] = self

    def add_opts(self, optparser):
        _add_sdk_options_once(optparser)

    def setup_fmt(self, ctx):
        ctx.implicit_errors = False

    def emit(self, ctx, modules, fd):
        """Main emission function orchestration."""
        output_dir = ctx.opts.sdk_output_dir
        config_only = ctx.opts.sdk_config_only

        # A YANG error means the model is not trustworthy, so nothing is
        # written and nothing is announced. pyang prints errors and then calls
        # this emitter anyway, exiting non-zero only afterwards -- which had us
        # writing a complete, working client AND reporting failure for the same
        # run. Two ways that misleads: a CI job goes red on a good artifact, and
        # a human who trusts "Generated SDK in: <dir>" publishes a model built
        # from YANG pyang rejected.
        #
        # `--ignore-error <TAG>` is the escape hatch and stays authoritative:
        # pyang keeps a downgraded tag in ctx.errors, so the operator's
        # downgrades are re-checked here rather than assumed (and the blanket
        # --ignore-errors clears ctx.errors outright, so nothing survives).
        # Measured 2026-10-16: a `confirmation` statement (which belongs to
        # ietf-yang-metadata, not to the core grammar) produced byte-identical
        # models and exit 1 at the same time.
        if _refuse_on_error(ctx, modules):
            return

        env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR), trim_blocks=True, lstrip_blocks=True
        )
        ir_modules = []
        pattern_errors: list[str] = []

        # 1. Parse AST to IR
        for module in modules:
            builder = IRBuilder(ctx, module, config_only)
            ir_module = builder.build()
            ir_modules.append(ir_module)
            pattern_errors.extend(builder.pattern_errors)

        # Refuse before any write: an un-compilable pattern is a validation-time
        # crash for the client's user, not a build-time one.
        _refuse_on_pattern_error(pattern_errors)

        # `temp/` is untracked and created on demand: ensure the output root
        # exists before any write (makedirs below would also create it, but
        # the package/static writers must not depend on that ordering). See
        # `_package_dirs` for why the package sits one project level deep.
        os.makedirs(output_dir, exist_ok=True)
        pkg_name = _package_name(ctx)
        _refuse_on_stale_output(output_dir, pkg_name)
        _project_dir, package_dir = _package_dirs(output_dir, pkg_name)
        _reset_package_dir(package_dir)
        models_dir = str(package_dir / "data_models")
        navigators_dir = str(package_dir / "data_navigators")

        for d in [models_dir, navigators_dir]:
            os.makedirs(d, exist_ok=True)

        # 2. Render IR with Jinja2
        for ir_mod in ir_modules:
            model_out = env.get_template("restconf/data_models/models.py.jinja").render(
                module=ir_mod
            )
            with open(os.path.join(models_dir, f"{ir_mod.py_name}.py"), "w") as f:
                f.write(model_out)

            if ir_mod.nav_nodes:
                nav_out = env.get_template(
                    "restconf/data_navigators/navigators.py.jinja"
                ).render(module=ir_mod)
                with open(
                    os.path.join(navigators_dir, f"{ir_mod.py_name}.py"), "w"
                ) as f:
                    f.write(nav_out)

        # Global rendering
        all_data_props = []
        all_rpc_props = []
        module_names = []
        for mod in ir_modules:
            module_names.append(mod.py_name)
            all_data_props.extend(mod.root_data_props)
            all_rpc_props.extend(mod.root_rpc_props)
        module_aliases = _module_annotation_aliases(ir_modules)

        with open(os.path.join(models_dir, "__init__.py"), "w") as f:
            f.write(
                env.get_template("restconf/data_models/__init__.py.jinja").render(
                    module_names=module_names,
                    module_aliases=module_aliases,
                    data_props=all_data_props,
                    rpc_props=all_rpc_props,
                )
            )

        with open(os.path.join(navigators_dir, "__init__.py"), "w") as f:
            f.write(
                env.get_template("restconf/data_navigators/__init__.py.jinja").render(
                    module_names=module_names,
                    data_props=all_data_props,
                    rpc_props=all_rpc_props,
                )
            )

        # Static Scaffold files
        self._write_static_files(env, str(package_dir))
        _write_package_files(env, output_dir, ctx, modules, ir_modules, "restconf")
        fd.write(f"Generated SDK in: {_project_dir}\n")

    def _write_static_files(self, env: Environment, out_dir: str):
        """Render and write the static scaffolding files from their templates."""
        static_files = {
            "__init__.py": "restconf/__init__.py.jinja",
            "session_manager.py": "restconf/session_manager.py.jinja",
            "data_models/_base.py": "restconf/data_models/_base.py.jinja",
            "data_navigators/_base.py": "restconf/data_navigators/_base.py.jinja",
        }

        for target_path, template_path in static_files.items():
            full_path = os.path.join(out_dir, target_path)
            with open(full_path, "w") as f:
                f.write(env.get_template(template_path).render())


class Yang2Netconf(plugin.PyangPlugin):
    """Main plugin class for YANG to NETCONF Pydantic-XML conversion"""

    def __init__(self):
        plugin.PyangPlugin.__init__(self, "yang2netconf")
        self.multiple_modules = True

    def add_output_format(self, fmts):
        fmts["netconf"] = self

    def add_opts(self, optparser):
        _add_sdk_options_once(optparser)

    def setup_fmt(self, ctx):
        ctx.implicit_errors = False

    def emit(self, ctx, modules, fd):
        output_dir = ctx.opts.sdk_output_dir
        config_only = ctx.opts.sdk_config_only

        if _refuse_on_error(ctx, modules):
            return

        env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR), trim_blocks=True, lstrip_blocks=True
        )
        ir_modules = []
        pattern_errors: list[str] = []

        for module in modules:
            builder = IRBuilder(ctx, module, config_only, target_format="netconf")
            ir_modules.append(builder.build())
            pattern_errors.extend(builder.pattern_errors)

        # See the restconf emit: refuse before any write.
        _refuse_on_pattern_error(pattern_errors)

        # `temp/` is untracked and created on demand: ensure the output root
        # exists before any write (see the restconf emit above).
        os.makedirs(output_dir, exist_ok=True)
        pkg_name = _package_name(ctx)
        _refuse_on_stale_output(output_dir, pkg_name)
        project_dir, package_dir = _package_dirs(output_dir, pkg_name)
        _reset_package_dir(package_dir)
        models_dir = str(package_dir / "data_models")
        navigators_dir = str(package_dir / "data_navigators")

        for d in [models_dir, navigators_dir]:
            os.makedirs(d, exist_ok=True)

        for ir_mod in ir_modules:
            model_out = env.get_template("netconf/data_models/models.py.jinja").render(
                module=ir_mod
            )
            with open(os.path.join(models_dir, f"{ir_mod.py_name}.py"), "w") as f:
                f.write(model_out)

            if ir_mod.nav_nodes:
                nav_out = env.get_template(
                    "netconf/data_navigators/navigators.py.jinja"
                ).render(module=ir_mod)
                with open(
                    os.path.join(navigators_dir, f"{ir_mod.py_name}.py"), "w"
                ) as f:
                    f.write(nav_out)

        all_data_props, all_rpc_props, module_names = [], [], []
        for mod in ir_modules:
            module_names.append(mod.py_name)
            all_data_props.extend(mod.root_data_props)
            all_rpc_props.extend(mod.root_rpc_props)
        module_aliases = _module_annotation_aliases(ir_modules)

        with open(os.path.join(models_dir, "__init__.py"), "w") as f:
            f.write(
                env.get_template("netconf/data_models/__init__.py.jinja").render(
                    module_names=module_names,
                    module_aliases=module_aliases,
                    data_props=all_data_props,
                    rpc_props=all_rpc_props,
                )
            )

        with open(os.path.join(navigators_dir, "__init__.py"), "w") as f:
            f.write(
                env.get_template("netconf/data_navigators/__init__.py.jinja").render(
                    module_names=module_names,
                    data_props=all_data_props,
                    rpc_props=all_rpc_props,
                )
            )

        static_files = {
            "__init__.py": "netconf/__init__.py.jinja",
            "session_manager.py": "netconf/session_manager.py.jinja",
            "data_models/_base.py": "netconf/data_models/_base.py.jinja",
            "data_navigators/_base.py": "netconf/data_navigators/_base.py.jinja",
        }

        # Every module pyang loaded, name -> namespace, merged across the roots.
        # An identityref value is "module-name:identity" (RFC 7951 Sec 6.8), an
        # XML QName whose prefix MUST be declared (RFC 7950 Sec 9.10.3). Handing
        # this to the client makes the write path namespace-complete without
        # depending on the peer advertising the module in its <hello>.
        merged_module_namespaces: dict[str, str] = {}
        # Data paths the model-free plan builder needs, merged across the roots:
        # the instance-identifier leaves, whose values it writes in the XML form
        # (RFC 7950 Sec 9.13.2), the `ordered-by user` nodes, whose entry order
        # it compares and restores (Sec 7.7.7), and the `presence` containers,
        # which it removes as nodes (Sec 7.5.1).
        wire_nodes: dict[str, set[tuple[tuple[str, str], ...]]] = {
            "instance_identifier_nodes": set(),
            "user_ordered_lists": set(),
            "user_ordered_leaf_lists": set(),
            "presence_containers": set(),
        }
        for ir_module in ir_modules:
            merged_module_namespaces.update(getattr(ir_module, "module_namespaces", {}))
            for name, nodes in wire_nodes.items():
                nodes.update(getattr(ir_module, name))

        for target_path, template_path in static_files.items():
            full_path = os.path.join(str(package_dir), target_path)
            with open(full_path, "w") as f:
                f.write(
                    env.get_template(template_path).render(
                        module_namespaces_literal=repr(merged_module_namespaces),
                        **{
                            f"{name}_literal": f"frozenset({sorted(nodes)!r})"
                            for name, nodes in wire_nodes.items()
                        },
                    )
                )

        _write_package_files(env, output_dir, ctx, modules, ir_modules, "netconf")
        fd.write(f"Generated NETCONF SDK in: {project_dir}\n")


def _module_annotation_aliases(ir_modules) -> dict[str, str]:
    """Map each module's ``py_name`` to a collision-proof annotation alias.

    The aggregate ``data_models/__init__.py`` refers to top-level model
    classes as ``<module>.<class>``. Pydantic evaluates those annotations at
    class-creation time, and a bare module stem can resolve to a builtin
    (``license``) or to a name the template itself imported (``element``,
    ``Field``) -- the resulting ``AttributeError`` is not deferred the way a
    ``NameError`` is. A prefixed alias is undefined at runtime, so pydantic
    defers exactly as it does for every ordinary cross-module reference,
    while type checkers still see the real module.
    """
    aliases: dict[str, str] = {}
    taken = {module.py_name for module in ir_modules}
    for module in ir_modules:
        base = re.sub(r"[^0-9A-Za-z_]", "_", module.py_name)
        alias = f"_m_{base}"
        while alias in taken:
            alias += "_"
        taken.add(alias)
        aliases[module.py_name] = alias
    return aliases


def _target_names(node: ast.expr) -> set[str]:
    """Names bound by an assignment target."""
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    if isinstance(node, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for element in node.elts:
            names.update(_target_names(element))
        return names
    return set()


def _is_module_import_call(value: ast.expr) -> bool:
    """True for ``alias = importlib.import_module(".name", __package__)``.

    The aggregate binds its module aliases at runtime with importlib so that
    ``Data.from_xml()`` can rebuild the model. That is still a *module*
    binding: the alias must resolve, and the guard below must not treat it as
    an object whose attribute access can raise.
    """
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    if not isinstance(func, ast.Attribute) or func.attr != "import_module":
        return False
    return _root_name(func.value) in ("importlib", "_importlib")


def _annotation_runtime_names(tree: ast.Module) -> set[str]:
    """Names an aggregate annotation would see before pydantic evaluates it.

    Only top-level statements count. A *module* binding -- an ``import`` or
    ``alias = importlib.import_module(...)`` -- makes ``alias.Class`` valid and
    is removed from the dangerous set. An *object* binding (the template's
    ``element`` / ``Field`` / ``ConfigDict``) is added to it, because attribute
    access on a non-module raises ``AttributeError``, which pydantic does not
    defer. Assignments, classes and functions are treated as objects unless
    the value is an ``import_module`` call.
    """
    dangerous = set(dir(builtins))
    safe_modules: set[str] = set()

    def bind_module(name: str) -> None:
        dangerous.discard(name)
        safe_modules.add(name)

    def bind_object(name: str) -> None:
        safe_modules.discard(name)
        dangerous.add(name)

    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bind_module(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.module == "__future__":
                continue
            # `from . import x` binds a submodule; `from .models import X`
            # binds an attribute of a module, which may be a class.
            if stmt.level and stmt.module is None:
                for alias in stmt.names:
                    if alias.name != "*":
                        bind_module(alias.asname or alias.name)
            else:
                for alias in stmt.names:
                    if alias.name != "*":
                        bind_object(alias.asname or alias.name)
        elif isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            bind_object(stmt.name)
        elif isinstance(stmt, ast.Assign):
            module_binding = _is_module_import_call(stmt.value)
            for target in stmt.targets:
                for name in _target_names(target):
                    if module_binding:
                        bind_module(name)
                    else:
                        bind_object(name)
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            for name in _target_names(stmt.target):
                bind_object(name)
    return dangerous


def _root_name(node: ast.expr) -> str | None:
    """Left-most name of an ``a.b.c`` expression."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _root_name(node.value)
    return None


def _module_stem(node: ast.expr) -> str | None:
    """Return the module stem of a module-qualified annotation, if any.

    Handles the shapes the aggregate can emit: ``license.X``, quoted
    ``'license.X | None'``, PEP 604 unions, and module-qualified types nested
    in a subscript (``list[license.X]``). Plain builtin annotations such as
    ``dict[str, Any]`` have no attribute access and are correctly ignored.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        match = re.match(r"\s*([A-Za-z_]\w*)\s*\.", node.value)
        return match.group(1) if match else None
    if isinstance(node, ast.Attribute):
        return _root_name(node.value)
    if isinstance(node, ast.BinOp):
        return _module_stem(node.left) or _module_stem(node.right)
    if isinstance(node, ast.Subscript):
        return _module_stem(node.slice)
    if isinstance(node, (ast.Tuple, ast.List)):
        for element in node.elts:
            stem = _module_stem(element)
            if stem:
                return stem
    return None


def _aggregate_annotation_errors(path: Path, source: str | None = None) -> list[str]:
    """Report aggregate annotations that resolve to a runtime name.

    This is the AST half of ``_validate_generated``: it catches the shape that
    parses but cannot import, without importing generated code (the NETCONF
    client needs ``lxml``/``ncclient``, which are not base dependencies).
    """
    try:
        tree = ast.parse(
            source if source is not None else path.read_text(encoding="utf-8"),
            filename=str(path),
        )
    except SyntaxError:
        return []
    dangerous = _annotation_runtime_names(tree)
    errors: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign):
                continue
            stem = _module_stem(stmt.annotation)
            if stem is None or stem not in dangerous:
                continue
            errors.append(
                f"  {path}:{stmt.lineno}: aggregate annotation "
                f"{ast.unparse(stmt.annotation)!r} resolves to runtime name "
                f"{stem!r}; use the generated module alias instead"
            )
    return errors


def _validate_generated(output_dir: str) -> None:
    """Fail the build if any emitted .py file cannot be imported as written.

    A code generator that reports success while shipping a file Python cannot
    import is worse than one that crashes: the failure surfaces in the
    *consumer's* project as an opaque SyntaxError pointing at generated code.
    A YANG `description` containing a triple quote or a trailing backslash used
    to do exactly that. Validating here turns any future escaping bug into a
    build-time error with the offending file and line.

    Parsing is necessary but not sufficient. The aggregate
    ``data_models/__init__.py`` annotates fields as ``<module>.<Class>``, and
    pydantic evaluates those annotations at class-creation time. A module
    stem that resolves at runtime -- a builtin (``license``) or one of the
    template's own imports (``element``, ``Field``) -- raises ``AttributeError``
    instead of being deferred, so the file parses and still cannot be imported.
    ``_aggregate_annotation_errors`` checks that shape without importing the
    generated package.
    """
    errors: list[str] = []
    for path in sorted(Path(output_dir).rglob("*.py")):
        try:
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec")
        except SyntaxError as e:
            errors.append(f"  {path}:{e.lineno}: {e.msg}")
            continue
        except (OSError, UnicodeDecodeError) as e:  # pragma: no cover - IO guard
            errors.append(f"  {path}: {e}")
            continue
        if path.name == "__init__.py" and path.parent.name == "data_models":
            errors.extend(_aggregate_annotation_errors(path, source))
    if errors:
        raise SyntaxError(
            "Generated Python is not importable; refusing to ship a client "
            "that cannot be imported:\n" + "\n".join(errors)
        )


def _write_package_files(
    env: Environment, out_dir: str, ctx, modules, ir_modules, protocol: str
) -> None:
    """Emit registry-ready packaging (pyproject/README/MANIFEST/py.typed).

    Packaging metadata goes in the project dir that ``uv add`` is told to
    point at, ``out_dir/<package_name>/``, next to the ``src/`` tree the
    README's install line names. No secrets, no ``temp/`` absolute imports,
    secure defaults documented. See ``_package_dirs`` for the layout.
    """
    pkg = _package_context(ctx, modules, ir_modules, protocol)
    pkg_name, pkg_version = pkg["package_name"], pkg["package_version"]
    project_dir, package_dir = _package_dirs(out_dir, pkg_name)
    # Defensive: `emit()` already created these, but `_write_package_files`
    # must not depend on call ordering (model_gaps introspection, tests).
    package_dir.mkdir(parents=True, exist_ok=True)
    # pyproject.toml (project root = out_dir/<package_name>)
    if protocol == "restconf":
        deps = ['"pydantic>=2.12.5"', '"requests>=2.32.5"']
    else:
        deps = [
            '"pydantic>=2.12.5"',
            '"pydantic-xml>=2.21.0"',
            '"lxml>=4.9.0"',
            '"ncclient>=0.7.0"',
        ]
    deps_str = ",\n    ".join(deps)
    (project_dir / "pyproject.toml").write_text(
        "[build-system]\n"
        'requires = ["hatchling"]\n'
        'build-backend = "hatchling.build"\n\n'
        "[project]\n"
        f'name = "{pkg_name}"\n'
        f'version = "{pkg_version}"\n'
        f'description = "Generated {protocol.upper()} SDK for {pkg["device"]} {pkg["device_version"]}."\n'
        'readme = "README.md"\n'
        'requires-python = ">=3.12"\n'
        f"dependencies = [\n    {deps_str},\n]\n\n"
        "[tool.hatch.build.targets.wheel]\n"
        # `src/` layout, spelled out rather than inferred. A project whose
        # modules sit in its own root cannot be packaged by hatchling: the
        # wheel gets `./__init__.py` and `./data_models/`, which land directly
        # in site-packages (measured with uv build + uv pip install --target).
        f'packages = ["src/{pkg_name}"]\n',
        encoding="utf-8",
    )
    mod_rows = "\n".join(
        f"| `{m['name']}` | `{m['revision'] or '-'}` | `{m['namespace']}` |"
        for m in pkg["modules"]
    )
    dev_rows = "\n".join(f"- `{d}`" for d in pkg["deviations"]) or "- none"
    feat_rows = "\n".join(f"- `{f}`" for f in pkg["features"]) or "- none"
    (project_dir / "README.md").write_text(
        f"# {pkg_name}\n\n"
        f"Generated {protocol.upper()} SDK for `{pkg['device']}` "
        f"version `{pkg['device_version']}`.\n\n"
        f"- Protocol: `{protocol}`\n"
        f"- Generator: `yang2sdk {pkg['generator_version']}`\n"
        f"- Features: source `{pkg['features_source']}` "
        f"({len(pkg['features'])} enabled)\n"
        + (f"- Created (UTC): `{pkg['created_utc']}`\n" if pkg["created_utc"] else "")
        + "- Secure defaults: `verify=True` (explicit `verify=False` lab-only "
        "with warning); RESTCONF `scheme=https` default.\n"
        "- No credentials, IPs, or CA bundles are embedded; pass auth at runtime.\n\n"
        "## Install\n\n"
        "```bash\n"
        f"uv add path/to/{pkg_name}  # or --editable\n"
        "```\n\n"
        "## Modules\n\n"
        "| module | revision | namespace |\n"
        "|---|---|---|\n"
        f"{mod_rows}\n\n"
        "## Deviations applied\n\n"
        f"{dev_rows}\n\n"
        "## Features enabled\n\n"
        f"{feat_rows}\n\n"
        "## Use\n\n"
        "```python\n"
        + (
            f"from {pkg_name} import RestconfClient\n"
            "client = RestconfClient(management_ip=..., username=..., password=..., verify=True)\n"
            if protocol == "restconf"
            else f"from {pkg_name} import NetconfClient\n"
            "client = NetconfClient(management_ip=..., username=..., password=..., verify=True)\n"
            "# or SSH key / OpenSSH certificate:\n"
            "client = NetconfClient(management_ip=..., username=..., key_filename='~/.ssh/id_ed25519', verify=True)\n"
        )
        + "```\n",
        encoding="utf-8",
    )
    (project_dir / "MANIFEST.yang-revisions.json").write_text(
        json.dumps(pkg, indent=2), encoding="utf-8"
    )
    # py.typed marker inside the package (PEP 561), not at the project root:
    # the root is not on `sys.path`, the package is.
    (package_dir / "py.typed").write_text("", encoding="utf-8")

    # Last step: a client that cannot be imported is not a deliverable. The
    # project dir is scanned with `rglob`, so `src/` needs no special case.
    _validate_generated(str(project_dir))
