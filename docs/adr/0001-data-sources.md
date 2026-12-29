# ADR 0001: Data sources and ingestion ports

Status: accepted (2026-11-04)

## Context
Two official open sources, verified live today: TED Search API v3 (JSON, no key, per-notice fields) and the PLACSP ATOM syndication feed (large CODICE XML pages, about 13 MB each).

## Decision
- A `TenderSource` port returns normalised `Tender` objects; one adapter per source.
- Parsers are pure functions over bytes/dicts, tested against the recorded fixtures. Network access lives only in thin fetch adapters, excluded from tests.
- Use the TED `classification-cpv` field and PLACSP `ItemClassificationCode` as the common CPV key.
- Parse PLACSP with `xml.etree` streaming (`iterparse`) because pages are large.

## Implementation state (2026-12-29)
- Exists: the `TenderSource` port (`domain/ports.py`) and a TED adapter (`adapters/ted_fetch.py`) over an injectable transport, with a stdlib one (`adapters/ted_http.py`). The opt-in `fetch-ted` command writes a file for the offline CLI. Verified once against the live API on 2026-12-29.
- Does not exist: PLACSP live fetch (no adapter implements the port for it; you download the feed yourself), scheduling, retries, caching. The screening CLI and the demo use no network.
- Network code is tested with fake transports only.

## Consequences
- Tests are deterministic and offline. Fixtures can go stale; they are refreshed manually and the date is recorded.
- TED returns CPV per lot (duplicates); the domain deduplicates.
- Source licences: both are published as EU/Spanish public-sector open data; attribution goes in the README.
