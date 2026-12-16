# Pinned notconf images (LAB ONLY)

Every notconf simulator image is pulled **by digest**, never by tag alone.
`matrix.json` is the source of truth (`digest` per entry); `tests/conftest.py`
pulls `registry/package:tag@digest`, so the tag is only a label. `compose.yaml`
uses the same references, and `tests/test_matrix.py` fails if the two drift or
an entry has no digest.

Why: notconf re-publishes its tags (`notconf-cisco-xr:762` was rebuilt on
2026-11-24). Pulling by tag let the nightly go red from 2026-11-18 on an
unchanged commit and an unchanged `uv.lock` — a failure with no diff to bisect.
A digest cannot be re-pointed upstream, so a new image now arrives only as a
reviewed change to `matrix.json`.

## Refreshing a digest

Read the manifest-list digest the tag points to today:

```bash
docker buildx imagetools inspect ghcr.io/notconf/notconf-cisco-xr:762 | grep '^Digest'
```

Put it in `matrix.json` and `compose.yaml` **in the same commit**, run the
integration shard for that image locally, and say in the commit message what the
new image changed. Bump one family at a time so a red shard names its cause.
