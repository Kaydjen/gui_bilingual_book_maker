# EvalHub data schema (version 1)

This file describes every file the hub writes and every field of every record. A test
(`tests/test_eval_schema_doc.py`) runs the real writers and fails when a field they write is not
listed here, so keep this file in step with the code. Each file has a heading that names it; the
fields are listed under that heading in backticks.

## Rules

- All data is plain text, UTF-8, LF line ends. `*.jsonl` = one JSON object per line.
- Files are only created or appended to. A line is never rewritten, a file is never renamed or deleted
  by the hub (the one exception is the export, which rebuilds `data/` as a whole).
- The state of a record is the fold of its lines in file order: for each `uid`, later fields win
  (the `notes` object is merged key by key); `retire` / `restore` flip a retired flag; `delete` marks it
  deleted. The history stays in the file.
- Timestamps are UTC ISO text with milliseconds: `2026-12-10T09:27:29.210Z`.
- `uid` is a ULID (26 characters, sortable by creation time). A text folder is named by its text uid,
  a test folder by its test uid.
- A line that cannot be parsed (a torn last line after a crash) is reported as a problem and skipped.

### Common fields of every JSONL line

| field | meaning |
|---|---|
| `v` | schema version of this line (integer, now 1) |
| `uid` | the record this line is about |
| `at` | when the line was written |
| `op` | what the line does, see Ops below |
| `reason` | only on `delete` and `retire`: why (free text; may be empty) |

### Ops

| op | meaning |
|---|---|
| `add` | creates the record with its first fields |
| `set` | changes some fields (only the fields present) |
| `retire` | hides the record from pickers, keeps it (`reason`) |
| `restore` | undoes a retire |
| `delete` | marks the record deleted (`reason` is optional and may be empty); the line history stays |
| `undelete` | undoes a delete (tests and passages; the Undo of the page); the delete `reason` is dropped from the state |
| `move` | queue only: moves a test inside the queue |
| `replace` | a record replaced by another (reserved; no writer uses it yet) |

### Sentence ids

`p<i>.s<j>`: paragraph number from 1, sentence number from 1 inside that paragraph. A passage picks ids
of the SOURCE split; a mark anchors on ids of the REFERENCE split (`p3.s2` for a sentence, `p3` for a
whole paragraph). Source and reference sentences are paired by index inside a paragraph; a paragraph
whose sentence counts differ is "whole" (only paragraph marks).

### Version rules

- Every line carries `v`. Readers upgrade old lines in memory (`evaluation/core/store/schema.py`,
  `upgrade_line`); old lines on disk stay as written.
- A new schema version needs, in one change: an upgrade function in `UPGRADES` of
  `evaluation/core/store/schema.py` (`UPGRADES[N] = function(line of version N) -> line of version N+1`),
  a frozen fixture `tests/evaluation_fixtures/v<N>/` written by the old code, and a section in this file
  that says what changed.
- Text content is versioned separately: a changed text is a new folder `v<N>/`, the old one is kept.

## Files of private/

`private/` is the only place the server writes data to. It is a git repository of its own and is
never committed to the main repository.

### `private/config.json`

Plain JSON, written once by hand. Not a record file (no `v`, `uid`, `at`, `op`).

| field | meaning |
|---|---|
| `cloudflare_credentials` | path of a JSON file with `YOUR_API_TOKEN` and `YOUR_ACCOUNT_ID` |
| `google_settings` | path of the app's `settings.json` that holds the Google key pool |
| `remote` | git url that `private/` is pushed to; empty = no push |
| `google_pace` | optional: Google requests per minute for the whole key pool (default 5) |
| `google_rpm` | optional: per-key per-minute cap (default: the value the key pool learned) |

### `private/models.jsonl`

| field | meaning |
|---|---|
| `name` | display name, for example `gpt-oss-120b` |
| `host` | provider id: `cloudflare`, `google`, or the id of any file in `core/hosts/` |
| `model` | the provider's own model id |
| `defaults` | object: default settings of this model (keys depend on the host) |
| `limits` | object: daily limits you typed, any of `neurons_day`, `rpd`, `tpd`, `rpm` (numbers); without `neurons_day` a Cloudflare model is counted with 10000 |

### `private/prompts.jsonl`

| field | meaning |
|---|---|
| `name` | `P1`, `P2`, ... |
| `from` | uid of the prompt this one was copied from, or null |
| `text` | the system prompt |

### `private/texts/<uid>/text.jsonl`

One record per text; every new version or label change is a `set` line.

| field | meaning |
|---|---|
| `name` | display name |
| `src_lang` | language code of the source, for example `en` |
| `tgt_lang` | language code of the reference, for example `ru` |
| `label_source` | `private` or `public`: may the source half leave this machine |
| `label_reference` | `private` or `public`: the same for the reference half |
| `version` | current version number (integer from 1) |
| `sha_source` | SHA-256 of `v<version>/source.txt` |
| `sha_reference` | SHA-256 of `v<version>/reference.txt` |
| `origin` | free note: where the text comes from |
| `source_author` | optional: author of the source, text (empty or absent = unknown) |
| `source_links` | optional: list of links (URLs as text) about the source |
| `reference_author` | optional: author (translator) of the reference, text |
| `reference_links` | optional: list of links about the reference |

Author and links are written with the text (Add passage) or later by a `set` line. A passage cut from a text
shows the text's author and links. They belong to one half each: the export drops the ones of a private half.

A text whose file no longer matches its recorded hash is refused when read.

### `private/texts/<uid>/v<N>/source.txt` and `reference.txt`

The two halves of version N. Paragraphs separated by one empty line, UTF-8, LF, one final newline.
Created once, never changed.

### `private/texts/<uid>/v<N>/split.json`

Plain JSON, written once with the version. Not a record file.

| field | meaning |
|---|---|
| `v` | schema version (1) |
| `splitter` | name and version of the sentence splitter, for example `split@1` |
| `source` | list of paragraphs, each a list of sentences of the source |
| `reference` | the same for the reference |

### `private/texts/<uid>/alignments.jsonl`

Sentences matched by hand inside one paragraph, for a pair of sentences the splitter did not pair one to one.
One line = one group: the source sentences `src[0]`..`src[1]` are the translation of the reference sentences
`ref[0]`..`ref[1]` (1-based, both ends included). Append-only; an undo is a `delete` line, which the server
refuses while a source sentence of the group has a live grade, rank or comparison in any test. A paragraph whose
live groups together cover every source and every reference sentence is read as paired by those groups; any
other paragraph stays as the splitter pairs it. Nothing is rewritten: the groups are applied when the data is read.

| field | meaning |
|---|---|
| `text` | uid of the text |
| `version` | the text version the sentence numbers belong to |
| `p` | paragraph number (from 1) |
| `src` | `[first, last]` source sentence numbers of the group |
| `ref` | `[first, last]` reference sentence numbers of the group |

### `private/model_checks.jsonl`

One line per finished run of the availability check of a host's models (Google). Never exported. The check
asks every listed model one tiny question; a control model is asked first and last, and a run in which the
control did not answer is stored as failed (`ok` false, `results` empty) and not used.

| field | meaning |
|---|---|
| `host` | host id, for example `google` |
| `results` | object: model name mapped to `ok`, `no` (a zero quota for this model), `gone` (not found) or `unknown` |
| `ok` | true when the run can be trusted |
| `error` | why the run failed (empty when `ok` is true) |

### `private/passages.jsonl`

A passage is a chosen set of source sentences of one text version.

| field | meaning |
|---|---|
| `name` | short name: `A`, `B`, ..., `Z`, `A2`, ... |
| `title` | free title (the name given in Add passage; for a cut passage `<parent title> · ¶N` or `<parent title> · N sentences`, computed by the server) |
| `from` | uid of the passage this one was cut from (it keeps the same text and version), or null |
| `text` | uid of the text |
| `text_v` | version of the text the sentences belong to |
| `sentences` | list of source sentence ids in text order |
| `retired` | boolean, false when created (retire and restore lines flip the folded state) |

A passage that no live test uses can be edited: a `set` line changes its `title` and/or `sentences`.
A passage that a test lists cannot be edited (its sentences are content) or deleted, but it can be renamed:
a `set` line with a new `title` (a title is not content).

Ways a passage is made: Add passage saves a text and one passage with all its sentences (`title` = the name
given); a cut takes a subset of the sentences of an existing passage (`from` = that passage); the older way
picks sentences of a text by hand.

Migration: a text that never had any passage line (not even a deleted one) gets one whole-text passage when the
server starts, titled by the text name; it is written as an ordinary passage line, so it happens once. A text
whose passages were all deleted has passage lines, so it gets none.

### `private/experiments/e0/experiment.jsonl`

One record, the question of the experiment.

| field | meaning |
|---|---|
| `question` | what the experiment wants to learn |
| `wanted_texts` | list of free text: which texts are wanted |

### `private/experiments/e0/tests.jsonl`

A test = arms + prompt + passages + repeats. An arm is one model with its settings (1 to 8 arms, so one test
can compare several models on the same passages and prompt). It expands into one request per arm, per passage,
per repeat, in that order.

| field | meaning |
|---|---|
| `name` | the test number as text: `1`, `2`, ... |
| `arms` | list of 1 to 8 objects `{"model": <uid of the model>, "settings": {...}}`; the settings are as they will be sent (host defaults, overlaid by the model's defaults, overlaid by the arm's own) |
| `model`, `settings` | old lines only (written before arms existed): a line with these and no `arms` is read as one arm; the file is not rewritten |
| `prompt` | uid of the prompt |
| `passages` | list of passage uids |
| `repeats` | how many times each passage is sent (integer, at least 1) |
| `state` | `new`, `queued`, `running`, `paused`, `done` or `failed` |
| `notes` | object: your notes by field name (merged key by key). `goal` is the goal of the test (what you want to learn from it): set when the test is created (`POST /api/test` with `goal`) and editable at any time, also on a test that has run (`POST /api/test/note` with `field` `goal`) |
| `rerun_cut` | object: uid of a cut request mapped to the output-token limit its rerun will use |

### `private/experiments/e0/tests/<test uid>/requests.jsonl`

One "sent" line per request, written BEFORE the call, then a result line for the same `uid`.
A "sent" line without a result after a restart becomes a result with status `lost`.

#### sent line (`op` add)

| field | meaning |
|---|---|
| `name` | `<test>.<passage>.<repeat>`, for example `12.A.1`; for a test with several arms `<test>.m<arm>.<passage>.<repeat>`, for example `12.m2.A.1` (m is the arm number from 1) |
| `arm` | index of the arm of the test this request belongs to, from 0 (absent on old lines = 0) |
| `passage` | uid of the passage |
| `repeat` | repeat number from 1 |
| `host` | provider id |
| `model` | the provider's model id |
| `settings_sent` | object: the settings actually sent |
| `builder` | request builder and its version, for example `e0-builder@1` (a rerun needs the same one) |
| `request` | the exact request body, never with a key |
| `sha_passage` | SHA-256 of the user text built from the passage |
| `status` | `sent` |
| `replaces` | uid of the cut request this one reruns (written as a `set` line right after, only for reruns) |

#### result line (`op` set)

| field | meaning |
|---|---|
| `status` | `ok`, `cut` (the answer was cut by the token limit), `empty`, `error`, or `lost` |
| `request` | the body as the host reports it sent |
| `reply` | the answer text |
| `reply_split` | the answer split into sentences: list of paragraphs, each a list of sentences |
| `finish` | why the answer ended: `stop`, `length`, `unknown`, `blocked:<reason>` or the provider's own |
| `tokens_in` | input tokens (null when unknown) |
| `tokens_out` | output tokens (null when unknown) |
| `tokens_reasoning` | reasoning tokens (null when the provider does not say) |
| `neurons` | Cloudflare cost units (null for other hosts) |
| `ms` | duration of the call in milliseconds |
| `retries` | how many times the call was retried after a minute limit |
| `error` | text of the error (status `error` or `lost`) |
| `model_version` | the model version the provider reports |
| `response_raw` | the whole parsed response body |

### `private/experiments/e0/tests/<test uid>/grades.jsonl`

Your impression of a reply (written by the page since ratings v2). Every write is a new `add` line with its
own `uid`; the lines are never changed. The LATEST line per (`request`, `unit`, `anchor`) is that reply's own state.

| field | meaning |
|---|---|
| `request` | uid of the rated request |
| `unit` | `s` (sentence) or `p` (paragraph) |
| `anchor` | `p3.s2` or `p3`, ids of the REFERENCE split |
| `grade` | `-1` (dislike), `0` (so-so), `1` (like) or null (none) |
| `rank` | `best`, `worst` or null; `best` is written with grade 1, `worst` with grade -1 |
| `comment` | free text |

One best and one worst per (test, passage, unit, anchor) is decided when reading, not when writing: among the test's
live requests (not deleted, not replaced by a rerun) the latest best line wins, the latest worst line wins,
and only while it is still the latest line of its reply (removing that best leaves the slot empty). An earlier best line of another reply reads as grade 1 without a rank, an earlier worst line as grade -1 without
a rank. A grade line with `rank` null after a best removes that best. A rank on a request that is no longer live
does not count. Nothing is cleared by writing other lines.

### `private/experiments/e0/tests/<test uid>/marks.jsonl`

OLD ratings of a reply against the reference or against another test (no longer written by the page; the file
stays as it is). Readers show a live `better` / `worse` against the reference as a comparison of +1 / -1 with
`b` = `reference` (only when no newer pairs line exists for the same request, unit, anchor and `b`). A mark
against another test, or `none`, is not shown as a score. A mark comment is shown as the grade comment when the
reply has no grade comment. When you change such a comparison, a pairs line is written and the old mark gets
a `delete` line (its comment moves to a grade line first).

| field | meaning |
|---|---|
| `request` | uid of the rated request |
| `unit` | `s` (sentence) or `p` (paragraph) |
| `anchor` | `p3.s2` or `p3`, ids of the REFERENCE split |
| `value` | `better`, `worse` or `none` |
| `vs` | `reference` or the uid of another test |
| `comment` | free text |

Clearing a mark is a `delete` line with the reason `cleared`.

### `private/experiments/e0/tests/<test uid>/pairs.jsonl`

Your comparisons: a reply of this test against the reference or against another reply (of the same test, or of
another test). Scores are integers `-2` to `2`. Old lines (score of two replies of one test) stay valid unchanged.

| field | meaning |
|---|---|
| `a` | uid of the rated request |
| `b` | uid of the request it is compared with (another model of the same test, or any request of another test), or the literal `reference` for the reference text |
| `unit` | `s` (sentence) or `p` (paragraph) |
| `anchor` | `p3.s2` or `p3`, ids of the REFERENCE split |
| `score` | `-2`, `-1`, `0` (same), `1` or `2`; positive means `a` is better than `b`, negative means worse |
| `blind` | `true` if the models were hidden when the rating was given |

There is one live record per pair of replies (in either order), unit and anchor. A new score for the same
pair replaces it: a `set` line writes `a`, `b`, `score` and `blind`, so the stored order becomes the new one.
Clearing a rating is a `delete` line with the reason `cleared`.

### `private/experiments/e0/journal.jsonl`

What happened to the tests: finished, failed, limits, pauses, write errors, git and export problems.

| field | meaning |
|---|---|
| `test` | uid of the test the event is about, or empty |
| `event` | short name, for example `done`, `failed`, `day_limit`, `throttled`, `app_busy`, `request_error`, `write_error`, `push_failed`, `export_leak` |
| `detail` | free text |

### `private/state/queue.jsonl`

The waiting list of tests. The live queue is the replay of all lines. Not exported, not committed
(`private/.gitignore` lists `state/`).

| field | meaning |
|---|---|
| `test` | uid of the test |
| `after` | on a `move` line: uid of the test it goes behind, or null for the front |

`op` is `add` (join), `move` (reorder) or `delete` (leave; `reason` is `removed`).

### `private/state/lock.json`

Plain JSON that says which server owns this folder. Not data, not committed.

| field | meaning |
|---|---|
| `pid` | process id of the server (0 when released) |
| `port` | port of the page (0 when released) |
| `started` | when the server started, UTC |

### Other files of `private/`

- `private/.git/`, `private/.gitattributes` (`* text eol=lf`), `private/.gitignore` (`state/`): the git repository.

## Files of data/

`data/` is generated from `private/` by the export and committed by the owner; do not edit it by hand.
It has the same tree as `private/` (without `config.json` and `state/`) and the same files with the
same fields, with these differences.

- A text with a private half is listed under the name `private text`; it has no `origin`, no hash of
  the private half, and no files of that half (a public half is still exported). A text with both halves
  private has only its `text.jsonl`. `split.json` of an exported version holds only the exported halves.
- A passage of a private source has the title `private passage`.
- A request line of a passage of a private-source text keeps numbers only (`name`, `passage`, `repeat`,
  `host`, `model`, `settings_sent`, `builder`, `status`, `finish`, `tokens_in`, `tokens_out`,
  `tokens_reasoning`, `neurons`, `ms`, `retries`, `model_version`, `replaces`). It has no `request`,
  `reply`, `reply_split`, `response_raw`, and it gets one extra field, `private`, set to `true`.
- `texts/<uid>/alignments.jsonl` is exported only for a text whose two halves are both public.
  `private/model_checks.jsonl` is not exported.
- A test that touches a private text loses its `notes` (so also its goal); its marks and grades lose their `comment`.
- A text with a private source loses `source_author` and `source_links`; a private reference loses
  `reference_author` and `reference_links` (the author and links of a public half are kept).
- Before writing, every sentence of 25 characters or more of every private half and of every private
  reply is searched in all exported bytes. One hit stops the export and leaves `data/` as it was.
- The export is deterministic: the same `private/` always gives byte-identical files. It also writes
  `data/README.md`.

### `data/README.md`

Plain text, generated; explains the files above for a reader of the public repository.

## Files of dist/

`dist/` is generated by `python -m evaluation.core.build` (not committed, not edited by hand): a copy of
`core/site/` where `index.html` carries `data-static="1"` on the `<html>` tag, plus `bundle.json`.
`bundle.json` is the read-only bundle of `data/` (the same shape the page gets from the server, without
`queue` and `status`, `"readonly": true`; keys are listed in `core/server/bundle.py`), written with
sorted keys, so an unchanged `data/` gives identical bytes. A failed build leaves the previous `dist/` as it was.

## Test export

`GET /api/export?test=<test uid>&kind=data|all` downloads one test (the icon in the test header and the right-click
menu of a test row). It reads the store and writes nothing; a deleted test can be exported. The answer is a file
(`Content-Disposition: attachment`): `test-<test name>-ratings.json` or `test-<test name>-everything.zip`, the name made ASCII-safe
(the test uid when nothing is left). An unknown test is 404, another `kind` is 400. Code: `core/store/test_export.py`.
The export is private to the owner: it is not part of `data/` and the leak check of the public export does not apply.

### Ratings and comments (`kind=data`, one `.json`)

UTF-8 JSON with indent 2. Built from a list of allowed fields, never from a whole stored line: it holds no source, reference,
reply, request body, raw response or split text.

| key | meaning |
|---|---|
| `export` | `kind`, `format` (1), `exported_at`, `test` (uid) |
| `test` | `uid`, `name`, `state`, `repeats`, `created_at`, `deleted` (`deleted_reason` when deleted), `notes` (your notes as written, the goal included), `rerun_cut`, `arms` (`arm`, `settings`, `model` = `uid`, `name`, `host`, `model`, `defaults`, `limits`), `prompt` (`uid`, `name`, `text`) |
| `passages` | per passage: `uid`, `name`, `title`, `from`, `text`, `text_name`, `text_version`, `sentence_ids`, `sentence_count`, `paragraphs` |
| `requests` | numbers only per request: `uid`, `name`, `passage`, `repeat`, `arm`, `host`, `model`, `settings_sent`, `builder`, `status`, `finish`, `tokens_in`, `tokens_out`, `tokens_reasoning`, `neurons`, `ms`, `retries`, `model_version`, `replaces`, `created_at`, `deleted`, `replaced` |
| `grades` | the resolved grades of the test: `request`, `unit`, `anchor`, `grade`, `rank`, `comment` |
| `pairs` | live comparisons: `uid`, `a`, `b`, `unit`, `anchor`, `score`, `blind` |
| `marks` | live old marks: `uid`, `request`, `unit`, `anchor`, `value`, `vs`, `comment` |
| `hand_matches` | per text version in use: `text`, `version`, `groups` (`uid`, `p`, `src`, `ref`) |

### Everything (`kind=all`, one `.zip`)

Entries in a fixed order: `test.json`, then `raw/` sorted by path.

- `test.json` has the keys above (`export.kind` is `all`) and these changes: every entry of `requests` is the whole folded
  request (the request body, `reply`, `reply_split`, `response_raw`, the error), replaced ones included (`replaced` true);
  `texts` lists each text version in use (`uid`, `name`, `src_lang`, `tgt_lang`, `version`, `split`, and `source` / `reference` as
  `{"id", "text"}` sentences); each entry of `passages` gets `source` (the sentences of the passage) and `reference` (the reference
  sentences of the paragraphs it touches).
- `raw/` holds byte copies of the stored files at the same paths as in `private/` (for example
  `raw/texts/<uid>/v1/source.txt`): the test folder files that exist (`requests`, `grades`, `pairs`, `marks`), `experiments/e0/tests.jsonl`
  with only the lines of this test, `experiments/e0/journal.jsonl` with only its lines, `passages.jsonl`, `prompts.jsonl` and
  `models.jsonl` with only the lines of the passages, prompt and models it uses, and for each text in use `text.jsonl`,
  `alignments.jsonl` and the `v<N>/` folders of the versions used.
