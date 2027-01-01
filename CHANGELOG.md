# Changelog

## Unreleased

### Added
- `Tender.url`: screened tenders link to the official notice in text (`notice` line), JSON (`url`, `null` when unavailable) and Markdown (`Notice:` line). TED links are built from a validated publication number; PLACSP links come from the entry's atom link and are kept only for `https` pages on the official hosts. Verdicts are unchanged. The trimmed PLACSP fixture links point to the site root, so they yield no link.

### Fixed
- A missing or malformed `--profile`, `--ted` or `--placsp` file now exits 2 with a one-line message naming the file, and no report is written. Before, a missing file or bad profile ended in a traceback, and an unreadable TED response or PLACSP feed only counted as skipped and exited 0 (a truncated feed now fails instead of reporting its first entries). A document that is not an Atom feed (for example an HTML error page saved as one) also fails instead of reading as an empty feed. A single bad notice or entry is still skipped.
- Untrusted tender text is sanitised when a report is rendered (text, Markdown and JSON). Control, format and surrogate characters are removed and line breaks and tabs become a space, so feed text can no longer send terminal escape sequences and a lone surrogate no longer aborts the report. Markdown also escapes markup, HTML, entities and bare URL / `www.` / e-mail autolinks. JSON keeps markup as data: escape it before putting it in HTML. Demo output is unchanged. A too deeply nested TED field or response is reported as a parse issue instead of aborting, and characters the terminal encoding cannot represent are printed as `\uXXXX`.
- TED `estimated-value-proc` / `estimated-value-cur-proc` (the procedure-level total) are read. Before, a notice that published only that total was reported as "estimated value not published". The procedure total takes precedence over the sum of lots and is never added to it, so a notice carrying both can change value; conflicting currencies are not compared; a zero procedure total is ignored as a placeholder. Demo output on the recorded fixtures is unchanged.
- A TED notice whose `estimated-value-lot`, `classification-cpv` or `deadline-receipt-tender-date-lot` is not a list (absent and null are still accepted) is reported as a parse issue. Before, a string or object was iterated: a value of `"500"` was read as 5 and a CPV string as single characters, with no issue. A non-text CPV item is now a parse issue too; `null` there used to abort the whole run. Fixture output is unchanged.
- NaN, infinite, negative or out-of-range estimated amounts from TED or PLACSP (and JSON booleans in TED) are treated as not published (`value` is `unknown`) instead of being compared with the profile limits; `NaN` used to pass as "within limits". One unusable TED lot value leaves the whole total unpublished. Fixture output is unchanged.

### Changed
- A TED response whose `notices` is not a list (number, string, object or null) is reported as one unreadable-response issue. Before, a number or null raised `TypeError`, and a string or object produced one issue per character or key.
- Include and exclude keywords are matched accent-insensitively (NFKD, combining marks stripped, casefold) through one shared helper used by screening and filtering; `ñ` is kept distinct from `n`. Evidence text keeps the keyword as the profile wrote it. Before, a title 'Servicio de análisis de datos e informática' with keywords `analisis`/`informatica` gave `keywords: unknown`. Demo, text, Markdown and JSON output on the recorded fixtures are byte-identical to before: no verdict changes. Possible effect for existing profiles: an exclude keyword now also hits accent variants, which can turn a GO into NO_GO.
- TED `estimated-value-cur-lot` is read into `Tender.currency`. A non-EUR currency, or lots declaring more than one currency (kept visible as e.g. `EUR+USD`, or `EUR+UNDECLARED` when one lot leaves it blank), makes the `value` criterion `unknown` ("value in XXX, not converted"); a notice without the field behaves as before. The recorded fixture gained that one public field (`EUR` for its only valued notice, added by hand); demo, text, Markdown and JSON output are byte-identical to before.
- PLACSP `currencyID` on the estimated amount is read into a new `Tender.currency` field. A value in a currency other than EUR is no longer compared with the (EUR) profile limits: the `value` criterion is `unknown` with the evidence "value in XXX, not converted" and there is no conversion. EUR and undeclared currency behave as before. The recorded fixtures only contain EUR, so demo, text, Markdown and JSON output are byte-identical to before.
- PLACSP `ContractFolderStatusCode` is parsed and feeds the `status` criterion: `ADJ` / `RES` / `ANUL` fail, `PUB` passes, `EV` and other codes are unknown. In the demo no verdict changes: PLACSP:2027/001/PNSP (ADJ) was already NO_GO on value and now also fails status; PLACSP:412026 (PUB) passes status; the three `EV` tenders show status unknown; the other verdicts are untouched. The matrix `status` column is now filled for PLACSP.
- TED notice type is parsed; award notices (`can-*`) now fail a new `status` criterion and are NO_GO. In the demo, TED:674568-2026 and TED:674694-2026 move from REVIEW to NO_GO; all other verdicts are unchanged. The Markdown matrix gains a `status` column (`-` for PLACSP).
- Profile numbers are validated on load: `min_value`, `max_value` and `min_days_to_deadline` must be finite and non-negative (no booleans), days must be whole and `min_value` must not exceed `max_value`; otherwise loading raises `ValueError` naming the field. Before, `.nan` silently disabled a limit, `true` became 1 and `7.9` days became 7. Valid profiles are unaffected.

## 0.1.0

Changes since v0.0.1 (1 commit on main; see `git log v0.0.1..v0.1.0`).

### Changed
- CI actions moved to current major versions. No functional change to screening.

### Known limits
- Keyword matching is a substring match on the title only; many TED notices lack value or deadline and become REVIEW.
- Notice status is not considered; currency is assumed to be EUR.
- Fixtures are small recordings from 2026-11-04 and will go stale. Not a bid advisor.
See the README for the full list.
