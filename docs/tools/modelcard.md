# modelcard: say what an ink or surface model's card is missing

`python -m kit.modelcard` checks a Hugging Face model card against the [scroll model card standard](../standards/model-card.md): license, training scans, input layout, run command and known failures. It names each missing, wrong or contradictory field.

| Field | Value |
| --- | --- |
| Id | `modelcard` |
| Status | Experimental |
| Kind | kit entry point |
| Area | Records and provenance |
| Run | `python -m kit.modelcard check`, `python -m kit.modelcard template`, `python -m kit.modelcard selftest`, `from kit import modelcard` |
| Code | `kit/modelcard.py` |
| Tests | `tests/test_modelcard.py` |
| Needs | Python 3.10 or newer; standard library only |
| Runs on | Any CPU; the 37 tests take under a second (1 Jan 2027, cloud container). Hashing weights that lie beside the card takes as long as reading them |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed to check a card. Publishing or changing a model page needs its owner's yes |
| Released | Public `main` since 2027-01-01 |
| Checked | 2027-01-01 against commit `5a03ead` |

## What it does

A model card is the `README.md` of a Hugging Face model page. Cards of ink and surface models often say in prose, each in its own way, what the model trained on and what to feed it. `modelcard` checks a short fixed form: the license in the front matter (the `---` block the Hub reads) and one fenced JSON block, `scroll-model-card`, for what the Hub has no key for.

It looks for absence and for contradiction: a license more open than that of the data, a training scroll that is also held out, a value range the dtype cannot hold, a voxel size in the wrong unit, template text left in. "unknown" is allowed and is reported as a gap.

It reads what a card says and cannot tell whether that is true. It gives no legal advice: a license line says "check". The maps of any model it describes are model output, not a reading.

## When to use it

- Before a model page is published or changed.
- On someone else's card, to see which questions to ask its author.

Do not use it for a dataset: that is [datacard](datacard.md). Do not use it to decide whether a release is legal: read the licenses.

## Quick start

```bash
python -m kit.modelcard check tests/fixtures/modelcard/bad
```

It prints one line for each finding and exits 1. From that made-up card (excerpt of 1 Jan 2027):

```text
WRONG       training.volumes[0].voxel_um  0.0096 looks like millimeters; give micrometers (9.6?)
CONFLICT    input.value_range  uint8 holds 0 to 255, not 0 to 65535
model card: GAPS (18 gap(s); form docs/standards/model-card.md)
```

To start a card, print the form, paste it into `README.md` and replace every `FILL_IN`:

```bash
python -m kit.modelcard template
```

## Checks and controls

`selftest` is the control: it takes a complete made-up card, removes each of the 29 required fields in turn and plants 9 faults, and fails when one is not caught, when the complete card is refused, or when the raw template passes. The tests also switch one rule off and see `selftest` fail.

Claim label: None (it reports on the form of a card, not on a model or a scroll)

## Commands and options

### `python -m kit.modelcard check`

| Option | Default | Meaning |
| --- | --- | --- |
| `path` | required | A `README.md`, or a folder that holds one. Weights found in the folder are hashed and compared; a Git LFS pointer is read for its sha256 |
| `--json` | off | Print the report as JSON |

### `python -m kit.modelcard template`

No options. Prints the form to paste.

### `python -m kit.modelcard selftest`

No options.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `check(path)` | the report: `card`, `ok`, `gaps`, `items` | `ModelCardError` when it cannot be read | A `README.md` or its folder |
| `check_text(text, folder=None)` | the report without `card` | `ModelCardError` | `folder` is where the weights may be, to compare their sha256 |
| `template()` | the form, a string | nothing | Every `FILL_IN` in it is refused |
| `selftest()` | a list of problems, empty when it passes | nothing | |
| `front_matter(text)` | `(values, keys not read, first line of the text after it)` | `ModelCardError` | The small part of YAML a card needs |
| `find_block(text, first=1)` | `(block or None, first line, last line, hint)` | `ModelCardError` | |
| `license_id(text)` | the Hub identifier, or None | nothing | `CC BY-NC 4.0` gives `cc-by-nc-4.0` |
| `scroll_key(name)` | one spelling for a scroll | nothing | `PHerc. Paris 4`, `PHercParis4` and `Scroll 1` agree |
| `voxel_problem(v)` | None, or what is wrong | nothing | Plausible is 0.3 to 200 micrometers |
| `file_sha256(path)` | the sha256, or None when there is no file | `OSError` | Reads a Git LFS pointer for the sha256 it names |
| `render(fm, block)` | a card's text | nothing | For tests |
| `without(block, path)` | a copy with one field removed | `KeyError` | For tests |
| `ModelCardError` | an exception | | The card cannot be read, so nothing is said about its content |
| `main(argv=None)` | exit code | nothing | The command line |

## Inputs

A UTF-8 Markdown file of at most 4,000,000 bytes. In the front matter, the keys `license`, `license_name`, `license_link`, `base_model`, `library_name`, `pipeline_tag` and `datasets` are read as plain text or plain lists; other keys are skipped and named in a note. The block's fields are in the [form](../standards/model-card.md).

## Outputs

One line for each finding: kind, field, message. Then a last line with the number of gaps. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `card` | string | The file read |
| `ok` | bool | No gaps |
| `gaps` | int | Findings that are not notes |
| `items[].kind` | string | `MISSING`, `PLACEHOLDER`, `UNKNOWN`, `WRONG`, `CONFLICT`, `CHECK` or `NOTE` |
| `items[].field`, `items[].message` | string | Where, and what |
| `error` | string | Only when the card could not be read, with `ok` false |

| Exit code | Meaning |
| --- | --- |
| `0` | `check`: complete; `template`: printed; `selftest`: passed |
| `1` | `check`: at least one gap; `selftest`: a fault was not caught |
| `2` | The card could not be read, or bad arguments |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `the scroll-model-card block holds ..., which is not JSON` | `NaN` or `Infinity` in the block; JSON has neither | Write a number, or `"unknown"` |
| `front matter line ...: ... is outside what the checker reads; put plain text, or quote it` | An anchor, a tag, a `\|` block or a `key: value` inside a value of a key the checker reads | Write the value as plain text on one line, or quote it |
| `front matter line ...: ... is a yes/no value in YAML; quote it if it is a name` | YAML reads `no`, `yes`, `on` and `off` as true or false | Quote it |
| `front matter line ...: a value that runs over several lines; put it on one` | A wrapped value in a key the checker reads | Put it on one line |
| `front matter opens with --- on line 1 and never closes` | The closing `---` is missing | Add it after the last key |
| `two scroll-model-card blocks (lines ... and ...); keep one` | Two marked blocks; the checker will not choose | Keep one; quote an example in a fence of four backticks |
| `line ...: the scroll-model-card block must be a JSON object` | The block is a list or a single value | Start from `template` |
| `no model card at` | PATH is not a file, or the folder has no `README.md` | Give the card's path |
| `... is over ... bytes; this is not a model card` | The file is over 4,000,000 bytes | Give the card, not the weights |
| `kit modelcard:` | The card could not be read; the rest of the line says why | Fix what the line names and rerun |
| `front matter line ...: this quoted value is outside what the checker reads` | A quote that does not close, or a backslash inside | Use plain text, or simple quotes with no backslash |
| `front matter line ...: write this list as plain [a, b] or as '- item' lines` | A nested or quoted inline list | One `- item` on each line |
| `front matter line ...: expected '- item', got ...` | A mapping where the key takes a list | One `- item` on each line |
| `front matter line ...: a tab; YAML wants spaces` | YAML does not allow tabs for spacing | Use spaces |
| `front matter line ...: expected 'key: value', got ...` | A line that is no key, no list item and no comment | Write `key: value` |
| `front matter line ...: ... is given twice` | The same key twice | Keep one |
| `front matter line ...: ... belongs to no key` | A list item or an indented line before the first key | Put it under its key |
| `the scroll-model-card block gives ... twice` | The same field twice in the block | Keep one |
| `line ...: the scroll-model-card block is not JSON: ...` | A comma or a quote is missing; the line is given | Fix that line |
| `line ...: the scroll-model-card block cannot be read: ...` | Nested far too deep, or a number too long | Start from `template` |
| `is not UTF-8 text` | Another encoding, or not a text file | Save it as UTF-8 |
| `line ...: the scroll-model-card block never closes` | The closing fence is missing | Add three backticks on a line of their own |

## How it works

1. The front matter is read by a small strict parser. A key it uses must hold plain text or a plain list; anything else stops the check with the line number.
2. The one block marked `json scroll-model-card` is read as JSON. Doubled fields and `NaN` are refused.
3. Each required field (`REQUIRED`) gives at most one of missing, placeholder, unknown or wrong type. A field name outside the form is wrong.
4. The values are compared with each other. Licenses are compared by four limits: noncommercial, no derivatives, share alike, own terms. A limit of the data or a base model that the card's license does not keep gives `CHECK`; a source that allows no derivatives always does.
5. A voxel size outside `VOXEL_UM` (0.3 to 200) is tried as millimeters, meters and nanometers to name the likely slip. The sizes to run at should hold one of the training sizes within `VOXEL_TOLERANCE` (5 %).

The license identifiers are the Hub's own list, [Licenses](https://huggingface.co/docs/hub/repositories-licenses), read 1 January 2027.

## Cost and time

Instant, apart from hashing weights in the folder.

## For agents

- **Command:** `python -m kit.modelcard check PATH --json`.
- **Parse:** `ok`, `gaps`, and `items[]` with `kind`, `field`, `message`.
- **Rerun:** safe; it writes nothing.
- **Success:** exit 0, `ok` true.
- **Not a pass:** exit 0 says the form is complete and agrees with itself, not that its statements are true. Read the notes: a card with nothing held out passes with a note.
- **Go-ahead:** Nothing for a check. Any change to a public page needs its owner's yes.
- **Never:** fill a field by guessing (write "unknown"); call a license line a legal finding; call a map a reading.

## Tests

`python3 -m unittest tests.test_modelcard`. They cover a made-up good card, a made-up bad card with each planted fault named, the raw template, each required field removed alone, each answered "unknown", the contradictions, and 20 texts the parser must refuse. They do not cover how the Hub shows the block.

## History

- 2027-01-01: first public release, form version 0.1, prepared from commit `5a03ead`.

## Related

- [Scroll model card standard](../standards/model-card.md): the form.
- [datacard](datacard.md): the same kind of check for a dataset.
