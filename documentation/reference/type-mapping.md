# Type mapping

How each YANG built-in type becomes a Python annotation in the generated
models. The RESTCONF and NETCONF columns differ only where the wire encoding
differs (JSON per RFC 7951, XML per RFC 7950).

## Built-in types

| YANG type | RESTCONF model | NETCONF model | Constraints carried over |
| --- | --- | --- | --- |
| `int8`, `int16`, `int32` | `int` | `int` | `range` → `ge`/`le` |
| `uint8`, `uint16`, `uint32` | `int` | `int` | `ge=0`, `range` → `ge`/`le` |
| `int64` | `Int64` (serialised as a JSON **string**) | `int` | type bounds, `range` |
| `uint64` | `Uint64` (serialised as a JSON **string**) | `int` | `ge=0`, `le=2⁶⁴−1`, `range` |
| `decimal64` | `Decimal64` (`Decimal`, serialised as a string with at least two decimal places) | `Decimal` | `range`, `fraction-digits` → `decimal_places` |
| `boolean` | `bool` | `bool` | |
| `empty` | `Empty` (serialises as `[null]`, RFC 7951 §6.9) | `Empty` (`str \| None`; an empty element) | |
| `string` | `str` | `str` | `length` → `min_length`/`max_length`; every `pattern` → validator |
| `enumeration` (≤ 3 values) | `Literal["a", "b", "c"]` | same | |
| `enumeration` (> 3 values) | `class <Leaf>Enum(str, Enum)` | same | identical enums in one module share a class |
| `union` | `A \| B \| …` | same | |
| `leafref` | type of the target leaf (else `str`) | same | target's constraints |
| `identityref` | `str` | `str` | |
| `instance-identifier` | `str` | `str`, normalised to canonical form | |
| `bits`, `binary` | `str` | `str` | |
| typedef | resolved recursively to its base type | same | constraints of the base type |
| `anydata`, `anyxml` | `str` | `str` | |

## Structural statements

| YANG | Generated |
| --- | --- |
| `container` | nested model, always optional |
| `list` | `RestconfList[Item]` (RESTCONF; also accepts `{}` as `[]`) / `list[Item]` (NETCONF); `min-elements`/`max-elements` → `min_length`/`max_length` |
| `leaf-list` | `RestconfList[T]` / `list[T]`, with per-item constraints |
| `choice` / `case` | flattened into the parent, all optional; RESTCONF enforces exclusivity |
| `grouping` / `uses` | grouping fields are inlined; a `# Uses: <grouping>` comment marks them |
| `augment` | fields added to the target model, in the augmenting module's namespace |
| `rpc` / `action` | envelope model + `…Input` / `…Output` |
| `notification` | `…Notification` model |

## Patterns

YANG patterns are XML Schema regular expressions (RFC 7950 §9.4.5). yang2sdk:

1. translates `\p{L}`, `\p{Lu}`, `\p{Ll}`, `\p{N}`, `\p{Nd}`, `\p{C}`, `\p{P}`
   and their `\P{…}` negations to Python equivalents;
2. anchors the result as `^(?:…)$`;
3. compiles it with `re` **at build time**, and refuses to generate if that
   fails;
4. emits `AfterValidator(lambda v: check_pattern(<regex>, v))`, which runs on
   every assignment.

Several patterns on one leaf must **all** match.

## Ranges

A range such as `1..5|7` or `0|3..5` becomes the enclosing interval
(`ge=1, le=7` and `ge=0, le=5`). Gaps inside a multi-part range are not
enforced by the model. `min` and `max` leave that side open.

## `identityref` values

`identityref` stays `str` on purpose. Values are written in RFC 7951 §6.8 form,
`module:identity`, or bare when the identity is defined in the leaf's own
module. On NETCONF the client declares every prefix that appears in such
values, and prefixes on read are normalised with the same module map.
