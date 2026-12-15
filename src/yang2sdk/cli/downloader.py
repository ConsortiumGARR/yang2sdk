"""Download YANG modules from a lab device. LAB ONLY — never production."""

import logging
import os
import sys
from pathlib import Path

from yang2sdk.cli.device_info import ask, interactive, write_device_info
from yang2sdk.cli.features import (
    FEATURES_FILENAME,
    parse_capability_features,
    write_features_file,
)

try:
    from dotenv import load_dotenv
    from lxml import etree  # ty: ignore[missing-module-member] - lxml ships no stubs
    from ncclient import manager
except ImportError as e:
    raise ImportError(
        "yang-downloader needs the lab extra: pip install 'yang2sdk[lab]' "
        "(or `uv sync --extra lab` for development)"
    ) from e

logger = logging.getLogger(__name__)


def _is_netconf_username(value: str) -> bool:
    """True when every character matches the XML 1.0 ``Char`` production.

    RFC 6242 Sec 3 passes the SSH username to NETCONF unchanged and requires
    an invalid name to be rejected; RFC 6241 Sec 2.2 defines the username as a
    string of XML ``Char`` characters.
    """
    for char in value:
        code = ord(char)
        if (
            code in (0x09, 0x0A, 0x0D)
            or 0x20 <= code <= 0xD7FF
            or 0xE000 <= code <= 0xFFFD
            or 0x10000 <= code <= 0x10FFFF
        ):
            continue
        return False
    return True


_configured = False


def _configure_logging() -> None:
    """Configure logging lazily (no import-time side effects).

    Importing this module must not create files: the previous top-level
    ``basicConfig(FileHandler(temp/yang_downloader.log))`` at DEBUG level
    grew a 118MB log as a side effect of ``--help`` or any test import.
    Default is INFO to stderr; an opt-in rotating file is enabled only via
    ``YANG_DOWNLOADER_LOG_FILE`` (5MB x 3 backups). ``YANG_DOWNLOADER_DEBUG=1``
    selects DEBUG.
    """
    global _configured
    if _configured:
        return
    level = (
        logging.DEBUG
        if os.environ.get("YANG_DOWNLOADER_DEBUG") == "1"
        else logging.INFO
    )
    log_file = os.environ.get("YANG_DOWNLOADER_LOG_FILE", "")
    handlers: list[logging.Handler]
    if log_file:
        from logging.handlers import RotatingFileHandler

        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers = [
            RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3),
            logging.StreamHandler(),
        ]
    else:
        handlers = [logging.StreamHandler()]
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=handlers,
        force=True,
    )
    _configured = True


def _revision_key(version: str) -> tuple:
    """Order a YANG revision date for comparison.

    RFC 7950 Sec 4.1: the `revision` argument is `YYYY-MM-DD`, optionally with
    a `:HH:MM` clock part. A plain string compare would order `2025-02-04`
    above `2025-2-4`-style values wrongly and, more importantly, cannot rank
    a dated revision against a malformed one. Unparseable parts sort first so
    a well-formed revision always wins, and the raw string is the final
    tie-breaker so the result is total and deterministic.
    """
    head, _, clock = version.partition(":")
    try:
        date = tuple(int(part) for part in head.split("-"))
    except ValueError:
        return (0, (), 0, version)
    if len(date) != 3:
        return (0, (), 0, version)
    try:
        time = tuple(int(part) for part in clock.split("-")) if clock else (0, 0, 0)
    except ValueError:
        time = (0, 0, 0)
    return (1, date, time, version)


def _parse_yang(text: str):
    """Parse a YANG text with pyang's own parser; None if it does not parse.

    pyang's tokenizer, not a regex, so an `include` inside a comment or a
    quoted description is not mistaken for a statement.
    """
    from pyang import context, repository, yang_parser

    ctx = context.Context(repository.FileRepository(""))
    return yang_parser.YangParser().parse(ctx, "<get-schema>", text)


def _included_submodules(text: str) -> list[tuple[str, str | None]]:
    """Return ``(submodule, revision-date or None)`` per `include` statement."""
    stmt = _parse_yang(text)
    if stmt is None:
        return []
    found = []
    for inc in stmt.search("include"):
        rev = inc.search_one("revision-date")
        found.append((inc.arg, rev.arg if rev is not None else None))
    return found


def _newest_revision(text: str) -> str | None:
    """Newest `revision` argument of a YANG text, or None if it has none."""
    stmt = _parse_yang(text)
    if stmt is None:
        return None
    revisions = [r.arg for r in stmt.search("revision") if r.arg]
    return max(revisions, key=_revision_key) if revisions else None


class YangDownloader:
    """Download YANG models directly from a running network node."""

    def __init__(
        self,
        host,
        port,
        user,
        password=None,
        output_dir=".",
        *,
        key_filename=None,
        passphrase=None,
    ):
        """Configure a downloader session.

        Authentication is either `password` or SSH public-key
        `key_filename` (a private key or its OpenSSH `<key>-cert.pub`;
        paramiko loads the adjacent private key for certificates).
        `passphrase` unlocks an encrypted key. ncclient carries the passphrase
        in its single SSH `password` transport slot. The *account password* is
        never placed there, but ncclient will also try the passphrase as a
        password if public-key authentication fails; use an unencrypted key if
        that fallback is unacceptable. An explicit key also disables ncclient's
        SSH-agent and `~/.ssh` fallbacks, so an unauthorized key cannot
        silently authenticate as another identity.

        `password` and `key_filename` are alternatives; supplying both is a
        configuration error rather than a silent preference for one.
        """
        self.host = host
        self.port = port
        self.user = user
        if self.user and not _is_netconf_username(self.user):
            raise ValueError(
                "NETCONF username must match the XML Char production "
                "(RFC 6241 Sec 2.2, RFC 6242 Sec 3)."
            )
        if password and key_filename:
            raise ValueError(
                "password and key_filename are alternatives; pass exactly one."
            )
        self.password = None if key_filename else password
        self.passphrase = passphrase
        self.key_filename = (
            os.path.expanduser(os.fspath(key_filename)) if key_filename else None
        )
        if self.key_filename and not os.path.isfile(self.key_filename):
            raise ValueError(
                f"SSH key/certificate file not found: {self.key_filename!r}"
            )
        cert_suffix = "-cert.pub"
        if self.key_filename and self.key_filename.endswith(cert_suffix):
            private_key = self.key_filename[: -len(cert_suffix)]
            if not os.path.isfile(private_key):
                raise ValueError(
                    f"SSH certificate {self.key_filename!r} has no adjacent "
                    f"private key {private_key!r}; agent-held keys are not "
                    "used when an explicit path is given."
                )
        if self.passphrase and not self.key_filename:
            raise ValueError(
                "Passphrase was given without key_filename; a key passphrase "
                "only applies to an explicit SSH key."
            )
        if not self.password and not self.key_filename:
            raise ValueError(
                "Authentication credentials missing: pass password or "
                "key_filename, or set DEVICE_PASS / DEVICE_SSH_KEY."
            )
        # ncclient has one transport password slot. With a key configured it
        # holds the key passphrase or nothing -- never the account password:
        # an account password passed to an unencrypted key makes paramiko
        # refuse the key ("Password was given but private key is not
        # encrypted"), so key auth would never be attempted. For an encrypted
        # key ncclient will also use this slot for password authentication if
        # the public-key attempt fails (SSHSession._auth).
        self.transport_password = (
            self.passphrase if self.key_filename else self.password
        )
        if self.passphrase and self.key_filename:
            logger.warning(
                "A key passphrase was supplied. ncclient uses its password slot "
                "for the passphrase and will try it as a password if public-key "
                "authentication fails; use an unencrypted key if that fallback "
                "is unacceptable."
            )
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def get_schema_list(self, netconf_manager) -> list:
        """Retrieve list of schemas supported by target node."""
        filter_exp = """
        <netconf-state xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring">
            <schemas/>
        </netconf-state>
        """
        response = netconf_manager.get(filter=("subtree", filter_exp))
        root = etree.fromstring(response.xml.encode())
        namespaces = {"mon": "urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring"}
        return root.xpath("//mon:schema", namespaces=namespaces)

    def download_all(self) -> int:
        """Iterate schemas and execute get-schema operations.

        Returns the number of schemas that could not be fetched, so the CLI
        can exit non-zero. It previously returned None and printed
        "CRITICAL SYSTEM ERROR", so a total extraction failure still exited 0
        and looked like success to any script or CI step.
        """
        _configure_logging()
        logger.warning(
            "hostkey_verify=False is a lab-only opt-out; "
            "never use the downloader against production"
        )
        try:
            with manager.connect(  # type: ignore[union-attr] - ncclient stubs
                host=self.host,
                port=self.port,
                username=self.user,
                # See YangDownloader.__init__: with a key configured this is
                # its passphrase (or None), never the account password.
                password=self.transport_password,
                key_filename=self.key_filename,
                # RFC 6242 Sec 6 requires the client to verify the SSH server
                # identity. This CLI is LAB ONLY (see module docstring) and
                # deliberately opts out for throwaway devices; the warning
                # above is part of that contract. Generated clients keep the
                # secure `verify=True` default.
                hostkey_verify=False,
                # ncclient tries the agent and ~/.ssh after an explicit key
                # fails. With a key configured, the named key is the only
                # identity this run may present.
                allow_agent=not self.key_filename,
                look_for_keys=not self.key_filename,
            ) as m:
                schemas = self.get_schema_list(m)
                saved = 0
                failed: list[str] = []
                # RFC 6241 Sec 8.3: the <hello> capabilities carry the exact
                # per-module feature set the device implements. Persist it so a
                # later compile can reproduce the device's model instead of
                # pyang's "all features supported" default (see cli/features.py).
                features = parse_capability_features(m.server_capabilities)
                write_features_file(
                    self.output_dir / FEATURES_FILENAME,
                    features,
                    source="netconf-hello",
                )
                print(
                    f"[*] Found {len(schemas)} schemas on node. "
                    f"Advertised features for {len(features)} module(s). "
                    "Commencing extraction..."
                )

                # RFC 6022 Sec 3.1.2: a server may advertise several
                # revisions of one module, and it encodes/returns data using
                # the *newest* revision it supports unless a client asks for
                # another. Saving every advertised revision into one directory
                # left the choice to pyang, which took the oldest -- so on
                # Cisco IOS-XR (which ships 3 revisions of many modules) the
                # generated model described an older schema than the device
                # actually served. Because the models are strict
                # (extra="forbid"), every read of an affected node then failed
                # validation locally. Keep only the newest revision per module
                # and say which older ones were dropped.
                newest: dict[str, tuple[str, str]] = {}
                # An ordered set: the schema list carries one entry per
                # *format* (RFC 6022 Sec 2.1.3 keys it by identifier, version
                # and format), so an undated module listed as both yang and
                # yin used to be fetched and written twice.
                undated: dict[str, None] = {}
                for schema in schemas:
                    name_el = schema.find(
                        "{urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring}identifier"
                    )
                    ver_el = schema.find(
                        "{urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring}version"
                    )
                    if name_el is None or not name_el.text:
                        continue
                    name = name_el.text
                    version = ver_el.text if ver_el is not None else None
                    if version is None:
                        undated.setdefault(name)
                        continue
                    current = newest.get(name)
                    if current is None or _revision_key(version) > _revision_key(
                        current[0]
                    ):
                        newest[name] = (version, name)

                duplicates = 0
                for name, (version, _) in newest.items():
                    advertised = sum(
                        1
                        for other in schemas
                        if (
                            other.findtext(
                                "{urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring}"
                                "identifier"
                            )
                            == name
                        )
                    )
                    if advertised > 1:
                        duplicates += 1
                if duplicates:
                    print(
                        f"[*] {duplicates} module(s) advertise multiple revisions; "
                        "keeping only the newest, which is the one the device "
                        "encodes data with (RFC 6022 Sec 3.1.2)."
                    )

                wanted: list[tuple[str, str | None, str]] = [
                    (n, v, f"{n}@{v}.yang") for n, (v, _) in newest.items()
                ]
                wanted += [(n, None, f"{n}.yang") for n in undated if n not in newest]

                fetched: list[str] = []
                for name, version, filename in wanted:
                    filepath = self.output_dir / filename

                    try:
                        content = m.get_schema(identifier=name, version=version).data
                        filepath.write_text(content, encoding="utf-8")
                        print(f"[+] Saved: {filepath}")
                        saved += 1
                        fetched.append(content)
                    except Exception:
                        # Broad: one broken schema must not abort the whole
                        # extraction. logger.exception records the traceback,
                        # which also satisfies BLE001 (no blind swallow).
                        logger.exception(f"Failed to fetch {name}")
                        print(f"[!] Failed to fetch {name}")
                        failed.append(name)

                # RFC 7950 Sec 7.1.6 / 7.2: a module cannot be compiled
                # without the submodules it `include`s. A server need not list
                # those submodules in netconf-state/schemas, but <get-schema>
                # (RFC 6022 Sec 3.1) still serves them. Measured on
                # ghcr.io/notconf/notconf-cisco-xr:762 (image rebuilt
                # 2026-11-24): 0 of 433 submodules listed there, while
                # ietf-yang-library lists all of them and get-schema returns
                # each one -- so every Cisco module with an `include` was
                # saved uncompilable (pyang MODULE_NOT_FOUND). Follow the
                # include closure, nested includes included.
                known = set(newest) | set(undated)
                extra = 0
                while fetched:
                    for sub, rev in _included_submodules(fetched.pop()):
                        if sub in known:
                            continue
                        known.add(sub)
                        try:
                            # No revision-date: omit `version`, the server
                            # then returns the one it has (RFC 6022 Sec 3.1).
                            content = m.get_schema(identifier=sub, version=rev).data
                        except Exception:
                            logger.exception(f"Failed to fetch submodule {sub}")
                            print(f"[!] Failed to fetch included submodule {sub}")
                            failed.append(sub)
                            continue
                        rev = rev or _newest_revision(content)
                        filepath = self.output_dir / (
                            f"{sub}@{rev}.yang" if rev else f"{sub}.yang"
                        )
                        filepath.write_text(content, encoding="utf-8")
                        print(f"[+] Saved included submodule: {filepath}")
                        saved += 1
                        extra += 1
                        fetched.append(content)
                if extra:
                    print(
                        f"[*] {extra} included submodule(s) not listed in "
                        "netconf-state/schemas were fetched by name."
                    )

            print(f"[*] Extraction finished: {saved} saved, {len(failed)} failed")
            if saved == 0 and failed:
                print("[!] No schema could be extracted at all.", file=sys.stderr)
                return len(failed)
            return len(failed)

        except Exception as e:
            logger.critical(f"System extraction error: {e}", exc_info=True)
            print(f"CRITICAL SYSTEM ERROR: {e}", file=sys.stderr)
            return 1


# IANA-assigned NETCONF-over-SSH port (RFC 6242 Sec 3).
DEFAULT_NETCONF_PORT = "830"


def _resolve_settings() -> dict[str, str]:
    """Read the target from the environment, asking for whatever is missing.

    `.env` stays the primary source; a prompt only fills a gap, and only when
    a human is at a terminal. Without a TTY a missing required value is still
    the exit-2 configuration error it always was, so CI never blocks on a read.
    `NETCONF_PORT` defaults to 830 and the release is optional (it names the
    generated package later, `<device>_0_0_0` when unknown).
    """
    tty = interactive()
    env = os.environ
    settings: dict[str, str] = {}
    missing: list[str] = []

    def take(key: str, label: str, default: str | None = None) -> None:
        value = env.get(key, "")
        if not value and tty:
            value = ask(label, default)
        if not value and default is not None:
            value = default
        settings[key] = value
        if not value and default is None:
            missing.append(key)

    if tty and not env.get("DEVICE_IP"):
        print(
            "yang-downloader is LAB ONLY: never point it at a production device.",
            file=sys.stderr,
        )
    take("DEVICE_IP", "Device IP (lab only)")
    take("DEVICE_NAME", "Device name")
    take("DEVICE_VERSION", "Device release (OS version, empty if unknown)", "")
    take("NETCONF_PORT", "NETCONF port", DEFAULT_NETCONF_PORT)
    take("DEVICE_USER", "Username")
    if missing:
        print(
            f"Environment configuration missing key(s): {', '.join(missing)}. "
            "Set them in .env, or run from a terminal to be asked.",
            file=sys.stderr,
        )
        sys.exit(2)
    try:
        int(settings["NETCONF_PORT"])
    except ValueError:
        print(
            f"NETCONF_PORT must be an integer, got {settings['NETCONF_PORT']!r}",
            file=sys.stderr,
        )
        sys.exit(2)
    return settings


def main():
    _configure_logging()
    load_dotenv()
    settings = _resolve_settings()
    ip = settings["DEVICE_IP"]
    port = settings["NETCONF_PORT"]
    username = settings["DEVICE_USER"]
    device_name = settings["DEVICE_NAME"]
    release = settings["DEVICE_VERSION"]

    # Password and SSH key are alternatives. Both are optional here so the
    # constructor can report the single actionable "credentials missing" error
    # rather than this loop failing on whichever name is absent.
    password = os.environ.get("DEVICE_PASS")
    key_filename = os.environ.get("DEVICE_SSH_KEY")
    passphrase = os.environ.get("DEVICE_SSH_KEY_PASSPHRASE")
    if not password and not key_filename and interactive():
        # Never echoed, never logged (getpass).
        password = ask("Password", secret=True) or None
    if password and key_filename:
        # Same rule as the generated NETCONF client: an environment key wins
        # over an environment password, but never silently. The downloader
        # constructor rejects an explicit override of both.
        logger.warning(
            "Both DEVICE_PASS and DEVICE_SSH_KEY are set; using the SSH key. "
            "Unset DEVICE_SSH_KEY to authenticate with the password."
        )
        password = None

    output_path = Path.cwd() / "temp" / "yang_modules" / device_name
    try:
        extractor = YangDownloader(
            host=ip,
            port=int(port),
            user=username,
            password=password,
            output_dir=output_path,
            key_filename=key_filename,
            passphrase=passphrase,
        )
    except ValueError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        sys.exit(2)
    failed = extractor.download_all()
    # Record which device/release these modules came from, so `yang2sdk`
    # names the package `<device>_<release>` without repeating --release.
    write_device_info(output_path, device=device_name, release=release)
    if failed:
        # download_all() already reported the failure; make the CLI status
        # agree with it. Returning normally here made an authentication error
        # or a total extraction failure look like success to scripts and CI.
        sys.exit(1)


if __name__ == "__main__":
    main()
