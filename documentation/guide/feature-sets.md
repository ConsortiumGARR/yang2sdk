# Feature sets and model gaps

YANG `if-feature` statements make parts of a module conditional. pyang
compiles with **every feature enabled** unless told otherwise. When a device
implements fewer features, nodes behind `if-feature "X"` show up in the model
although the device does not have them. Worse, nodes behind `if-feature "not
X"` are left out although the device sends them, and the strict models then
reject real replies.

## The device feature set

`yang-downloader` stores the features each module advertises in its
`<hello>` in `features.json` (see
[Downloading](downloading.md#featuresjson)). The compiler picks that file up
automatically from the YANG directory and passes it to pyang as one
`--features <module>:<f1>,<f2>` argument per module. No flag is needed. The
manifest records the result. For the SR Linux 25.10.1 compile used in CI:
`"features_source": "device"`, 287 features enabled.

Only modules that advertised a `features=` parameter are restricted. A module
that said nothing keeps pyang's default (all features on). Features are keyed
by the module that **defines** them, so one central features module covers all
of its users.

## Adding features by hand

```bash
yang2sdk ... --feature ietf-netconf:candidate --feature mymod:feat-a,feat-b
```

`--feature` **adds** to the device set. It never removes a feature, because
narrowing is exactly what produces a model that rejects real data. The
manifest then says `"features_source": "device+manual"` (or `"manual"` when
there is no device file).

| Option | Effect |
| --- | --- |
| `--features-file FILE` | use another features file |
| `--no-device-features` | ignore `<yang-dir>/features.json` |

## Checking for gaps

`--check-model-gaps` (NETCONF only) measures what the feature set changes. It
compiles the same roots twice in separate processes, once with pyang's default
and once with the device's features. It then imports both generated packages
and compares the data nodes each one can address:

```bash
yang2sdk --protocol netconf --device srl --roots srl_nokia-system \
  --check-model-gaps temp/yang_modules/srl/features.json
```

The report has two directions:

| Group | Meaning | Risk |
| --- | --- | --- |
| `missing_from_default` | the device has the node, the default model does not | **read**: `extra="forbid"` rejects the reply |
| `absent_on_device` | the default model has the node, the device does not | **write**: a merge is rejected or ignored |

The compile exits `1` when `missing_from_default` is non-empty.

The same check runs standalone, with a JSON report:

```bash
python -m yang2sdk.cli.model_gaps temp/yang_modules/srl/srl_nokia-system@2025-10-31.yang \
  --yang-dir temp/yang_modules/srl \
  --features-file temp/yang_modules/srl/features.json \
  --device srl --json temp/srl-model-gaps.json
```

Exit codes: `0` no read risk, `1` read risk found, `2` the check itself
failed. Pass `--keep-work` to keep both generated SDKs under
`temp/model_gaps/<device>/`.
