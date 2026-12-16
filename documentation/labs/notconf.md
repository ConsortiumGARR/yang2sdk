# notconf simulators

[notconf](https://github.com/notconf/notconf) packages a NETCONF and RESTCONF
server (netopeer2 + sysrepo + rousette) into containers preloaded with
various YANG models. Containers start in seconds, need no license, and use
`admin` / `admin`. That makes them ideal for trying yang2sdk and for CI.

| Image | Contents |
| --- | --- |
| `ghcr.io/notconf/notconf` | base image, minimal module set |
| `ghcr.io/notconf/notconf-ietf` | IETF device models (`ietf-system`, `ietf-interfaces`, `ietf-ip`, …) |

Both serve **NETCONF on 830** and **RESTCONF over plain HTTP on 80** inside
the container.

## Running one

```bash
docker run -d --rm --name notconf-ietf -p 1830:830 -p 1080:80 \
  ghcr.io/notconf/notconf-ietf:latest
```

The repository's local lab file starts the images CI uses, pinned by digest:

```bash
docker compose -f tests/notconf/compose.yaml up -d base-latest ietf-latest
# base-latest: NETCONF 11830, RESTCONF 18080
# ietf-latest: NETCONF 11831, RESTCONF 18081
```

## Pipeline against `notconf-ietf`

The [Quickstart](../getting-started/quickstart.md) walks through this in
detail:

```bash
export DEVICE_IP=127.0.0.1 NETCONF_PORT=1830 DEVICE_USER=admin DEVICE_PASS=admin
DEVICE_NAME=notconf-ietf DEVICE_VERSION="" yang-downloader
yang2sdk --protocol netconf  --device notconf-ietf --release "" --roots ietf-system,ietf-interfaces
yang2sdk --protocol restconf --device notconf-ietf --release "" --roots ietf-system,ietf-interfaces \
  --output-dir temp/restconf_clients/notconf-ietf
sdk-verify --device notconf-ietf --protocol netconf --tiers read,rpc --no-verify-tls
```

## Simulator settings

The simulators use random host keys and plain HTTP, so both opt-outs are
needed and both log a warning:

=== "NETCONF"

    ```python
    NetconfClient(
        management_ip="127.0.0.1",
        port=1830,
        username="admin",
        password="admin",
        verify=False,
    )
    ```

=== "RESTCONF"

    ```python
    RestconfClient(
        management_ip="127.0.0.1",
        port=1080,
        scheme="http",
        username="admin",
        password="admin",
    )
    ```

    `sdk-verify` needs `--restconf-scheme http` and `RESTCONF_PORT` set to the
    mapped port.

## Observed behaviour

Against `notconf-ietf`, the client reports `has_candidate=True`,
`has_validate=True` and `has_nmda=False`. It therefore takes the legacy
RFC 6241 path, with `default_target == "candidate"`.

RESTCONF writes to `/restconf/data` land in `running`. However, a
`GET /restconf/data/...?content=config` read on this image did **not** show
leaves that a previous PATCH (or a NETCONF commit) had set. The same leaves are
visible on `/restconf/ds/ietf-datastores:running/...` (RFC 8527). When
round-tripping config over RESTCONF on this simulator, verify the write
through NETCONF or the `running` datastore resource.

## In CI

`tests/notconf/matrix.json` pins 11 notconf images by digest. The PR pipeline
runs a smoke subset (latest image per family): it downloads, compiles both
transports, runs RESTCONF and NETCONF CRUD round-trips, and runs `sdk-verify
--tiers read,rpc` as a **blocking** gate per image. The nightly pipeline runs
the full matrix.
