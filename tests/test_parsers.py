from datetime import date
from pathlib import Path

import pytest

from open_tender_radar.adapters.placsp import parse_placsp
from open_tender_radar.adapters.ted import parse_ted
from open_tender_radar.domain.models import Source

FIX = Path(__file__).parent / "fixtures"


def test_ted_fixture_yields_five_tenders_with_deduplicated_cpv() -> None:
    res = parse_ted((FIX / "ted_search_sample.json").read_bytes())
    assert len(res.tenders) == 5 and not res.issues
    first = res.tenders[0]
    assert first.source is Source.TED and first.id == "674346-2026"
    assert first.cpv == frozenset({"48000000", "72267000"})
    assert first.deadline == date(2026, 10, 30)
    assert first.estimated_value is None


def test_ted_sums_lot_values_and_takes_earliest_deadline() -> None:
    res = parse_ted((FIX / "ted_search_sample.json").read_bytes())
    t = next(t for t in res.tenders if t.id == "674630-2026")
    assert t.estimated_value is not None and round(t.estimated_value, 1) == 4555281.7


def test_ted_malformed_notice_is_skipped_and_reported() -> None:
    payload = '{"notices": [{"publication-number": "1-2026"}, {"nope": 1}, "x"]}'
    res = parse_ted(payload)
    assert not res.tenders and len(res.issues) == 3


def test_ted_unreadable_response_reports_issue() -> None:
    assert parse_ted("not json").issues[0].ref == "<response>"
    assert parse_ted('{"x": 1}').issues


def test_placsp_fixture_yields_six_tenders() -> None:
    res = parse_placsp((FIX / "placsp_sample.atom").read_bytes())
    assert len(res.tenders) == 6 and not res.issues
    t = res.tenders[0]
    assert t.source is Source.PLACSP and t.id == "017/26-SI"
    assert "72246000" in t.cpv and t.estimated_value == 274965.0
    assert t.deadline == date(2026, 10, 1)


def test_placsp_broken_xml_reports_issue_without_raising() -> None:
    res = parse_placsp(b"<feed><entry>")
    assert res.issues and res.issues[0].ref == "<feed>"


def test_placsp_entry_without_folder_is_skipped() -> None:
    xml = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>x</title></entry></feed>'
    res = parse_placsp(xml)
    assert not res.tenders and res.issues[0].reason == "no ContractFolderStatus"


def test_placsp_deadline_with_timezone_suffix_is_accepted() -> None:
    xml = (
        '<feed xmlns="http://www.w3.org/2005/Atom"'
        ' xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"'
        ' xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2"'
        ' xmlns:ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">'
        "<entry><title>t</title><ext:ContractFolderStatus><cbc:ContractFolderID>X</cbc:ContractFolderID>"
        "<cac:TenderSubmissionDeadlinePeriod><cbc:EndDate>2026-12-01+01:00</cbc:EndDate>"
        "</cac:TenderSubmissionDeadlinePeriod></ext:ContractFolderStatus></entry></feed>"
    )
    res = parse_placsp(xml.encode())
    assert not res.issues and res.tenders[0].deadline == date(2026, 12, 1)


def test_ted_notice_type_is_parsed() -> None:
    res = parse_ted((FIX / "ted_search_sample.json").read_bytes())
    types = {t.id: t.notice_type for t in res.tenders}
    assert types["674346-2026"] == "cn-standard"
    assert types["674568-2026"] == "can-standard"
    assert sum(v == "can-standard" for v in types.values()) == 2


def test_ted_missing_notice_type_is_none() -> None:
    payload = '{"notices": [{"publication-number": "1-2026", "notice-title": {"spa": "t"}}]}'
    assert parse_ted(payload).tenders[0].notice_type is None


def test_ted_non_string_notice_type_is_reported_not_coerced() -> None:
    payload = (
        '{"notices": [{"publication-number": "1-2026", "notice-title": {"spa": "t"},'
        ' "notice-type": ["can-standard"]}]}'
    )
    res = parse_ted(payload)
    assert not res.tenders and res.issues[0].ref == "1-2026"
    assert "notice-type" in res.issues[0].reason


def test_placsp_status_code_is_parsed_into_notice_type() -> None:
    res = parse_placsp((FIX / "placsp_sample.atom").read_bytes())
    codes = {t.id: t.notice_type for t in res.tenders}
    assert codes["2027/001/PNSP"] == "ADJ"
    assert sorted(v for v in codes.values() if v) == ["ADJ", "EV", "EV", "EV", "PUB", "PUB"]


def test_placsp_entry_without_status_code_has_no_notice_type() -> None:
    xml = (
        '<feed xmlns="http://www.w3.org/2005/Atom"'
        ' xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"'
        ' xmlns:ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">'
        "<entry><title>t</title><ext:ContractFolderStatus><cbc:ContractFolderID>X</cbc:ContractFolderID>"
        "</ext:ContractFolderStatus></entry></feed>"
    )
    res = parse_placsp(xml.encode())
    assert not res.issues and res.tenders[0].notice_type is None


_PLACSP_HEAD = (
    '<feed xmlns="http://www.w3.org/2005/Atom"'
    ' xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"'
    ' xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2"'
    ' xmlns:ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">'
    "<entry><title>t</title><ext:ContractFolderStatus><cbc:ContractFolderID>X</cbc:ContractFolderID>"
)


def _placsp_with_amount(amount_element: str) -> bytes:
    xml = (
        f"{_PLACSP_HEAD}<cac:ProcurementProject><cac:BudgetAmount>{amount_element}"
        "</cac:BudgetAmount></cac:ProcurementProject></ext:ContractFolderStatus></entry></feed>"
    )
    return xml.encode()


def test_placsp_fixture_amounts_are_declared_in_eur() -> None:
    res = parse_placsp((FIX / "placsp_sample.atom").read_bytes())
    assert {t.currency for t in res.tenders if t.estimated_value is not None} == {"EUR"}


def test_placsp_reads_a_non_eur_currency_id_without_converting() -> None:
    payload = _placsp_with_amount(
        '<cbc:EstimatedOverallContractAmount currencyID="usd">1000'
        "</cbc:EstimatedOverallContractAmount>"
    )
    t = parse_placsp(payload).tenders[0]
    assert t.currency == "USD" and t.estimated_value == 1000.0


def test_placsp_amount_without_currency_id_is_unknown_currency() -> None:
    payload = _placsp_with_amount(
        "<cbc:EstimatedOverallContractAmount>1000</cbc:EstimatedOverallContractAmount>"
    )
    t = parse_placsp(payload).tenders[0]
    assert t.currency is None and t.estimated_value == 1000.0


def _ted_with(values: str, cur: str | None) -> str:
    cur_part = f', "estimated-value-cur-lot": {cur}' if cur is not None else ""
    return (
        '{"notices": [{"publication-number": "9-2026", "notice-title": {"spa": "t"},'
        f' "estimated-value-lot": {values}{cur_part}}}]}}'
    )


def test_ted_recorded_fixture_value_notice_is_eur() -> None:
    res = parse_ted((FIX / "ted_search_sample.json").read_bytes())
    with_value = [t for t in res.tenders if t.estimated_value is not None]
    assert with_value and all(t.currency == "EUR" for t in with_value)


def test_ted_single_declared_currency_is_read() -> None:
    t = parse_ted(_ted_with('["10", "20"]', '["usd", "USD"]')).tenders[0]
    assert t.currency == "USD" and t.estimated_value == 30.0


def test_ted_mixed_lot_currencies_are_kept_visible_not_merged() -> None:
    t = parse_ted(_ted_with('["10", "20"]', '["EUR", "USD"]')).tenders[0]
    assert t.currency == "EUR+USD"


def test_ted_absent_or_empty_currency_keeps_previous_behaviour() -> None:
    assert parse_ted(_ted_with('["10"]', None)).tenders[0].currency is None
    assert parse_ted(_ted_with('["10"]', "[]")).tenders[0].currency is None
    assert parse_ted(_ted_with('["10"]', '[""]')).tenders[0].currency is None


def test_ted_non_string_currency_is_reported_not_coerced() -> None:
    res = parse_ted(_ted_with('["10"]', "[1]"))
    assert not res.tenders and "estimated-value-cur-lot" in res.issues[0].reason


def test_ted_blank_lot_currency_next_to_declared_one_is_not_eur() -> None:
    t = parse_ted(_ted_with('["10", "20"]', '["EUR", " "]')).tenders[0]
    assert t.currency == "EUR+UNDECLARED"


@pytest.mark.parametrize("bad", ['""', "0", "{}", '"EUR"'])
def test_ted_falsey_or_scalar_currency_is_reported_not_ignored(bad: str) -> None:
    res = parse_ted(_ted_with('["10"]', bad))
    assert not res.tenders and "estimated-value-cur-lot" in res.issues[0].reason


@pytest.mark.parametrize("notices", ["5", '"abc"', '{"a": 1}', "null"])
def test_ted_non_list_notices_is_unreadable_response(notices: str) -> None:
    result = parse_ted('{"notices": ' + notices + "}")
    assert result.tenders == ()
    assert len(result.issues) == 1
    assert result.issues[0].ref == "<response>"
    assert result.issues[0].reason == "unreadable: notices must be a list"


def _synthetic_placsp(amount: str) -> bytes:
    return f"""<feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"
 xmlns:ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">
<entry><title>Synthetic</title><ext:ContractFolderStatus>
<cbc:ContractFolderID>SYN-1</cbc:ContractFolderID>
<cbc:EstimatedOverallContractAmount currencyID="EUR">{amount}</cbc:EstimatedOverallContractAmount>
</ext:ContractFolderStatus></entry></feed>""".encode()


def _ted_with_values(values: str) -> str:
    return (
        '{"notices": [{"publication-number": "1-2026", "notice-title": {"eng": "Synthetic"}, '
        f'"estimated-value-lot": {values}}}]}}'
    )


@pytest.mark.parametrize("amount", ["NaN", "inf", "-inf", "Infinity", "1e999", "-1"])
def test_placsp_unusable_amount_is_unpublished(amount: str) -> None:
    res = parse_placsp(_synthetic_placsp(amount))
    assert not res.issues
    assert res.tenders[0].estimated_value is None


@pytest.mark.parametrize(
    "values",
    [
        "[NaN]",
        '["NaN"]',
        "[Infinity]",
        '["-inf"]',
        "[-1]",
        "[500, -1]",
        "[500, NaN]",
        "[1e308, 1e308]",
        "[1" + "0" * 400 + "]",
        "[true]",
    ],
)
def test_ted_unusable_lot_value_makes_total_unpublished(values: str) -> None:
    res = parse_ted(_ted_with_values(values))
    assert not res.issues
    assert res.tenders[0].estimated_value is None


def test_zero_and_finite_values_are_kept() -> None:
    assert parse_placsp(_synthetic_placsp("0")).tenders[0].estimated_value == 0.0
    assert parse_ted(_ted_with_values('["10.5", 2]')).tenders[0].estimated_value == 12.5


@pytest.mark.parametrize("values", ['[-1, "abc"]', '["abc", -1]', "[true, null]"])
def test_ted_non_numeric_lot_value_is_reported_in_any_order(values: str) -> None:
    res = parse_ted(_ted_with_values(values))
    assert not res.tenders and len(res.issues) == 1


_TED_ARRAY_FIELDS = (
    "estimated-value-lot",
    "classification-cpv",
    "deadline-receipt-tender-date-lot",
)


@pytest.mark.parametrize("field", _TED_ARRAY_FIELDS)
@pytest.mark.parametrize("bad", ['"72000000"', '{"500": 1}', '""', "{}", "0", "false"])
def test_ted_non_list_array_field_is_reported_not_iterated(field: str, bad: str) -> None:
    res = parse_ted(
        '{"notices": [{"publication-number": "1-2026", "notice-title": {"eng": "x"},'
        f' "{field}": {bad}}}]}}'
    )
    assert not res.tenders
    assert res.issues[0].ref == "1-2026" and field in res.issues[0].reason


@pytest.mark.parametrize("field", _TED_ARRAY_FIELDS)
@pytest.mark.parametrize("empty", ["null", "[]"])
def test_ted_null_or_empty_array_field_is_unpublished(field: str, empty: str) -> None:
    res = parse_ted(
        '{"notices": [{"publication-number": "1-2026", "notice-title": {"eng": "x"},'
        f' "{field}": {empty}}}]}}'
    )
    t = res.tenders[0]
    assert not res.issues
    assert t.cpv == frozenset() and t.estimated_value is None and t.deadline is None


@pytest.mark.parametrize("item", ["null", "1", "true", "{}"])
def test_ted_non_string_cpv_item_is_reported(item: str) -> None:
    res = parse_ted(
        '{"notices": [{"publication-number": "1-2026", "notice-title": {"eng": "x"},'
        f' "classification-cpv": [{item}]}}]}}'
    )
    assert not res.tenders
    assert res.issues[0].ref == "1-2026" and "classification-cpv" in res.issues[0].reason


def _ted_proc(fields: str) -> str:
    return (
        '{"notices": [{"publication-number": "3-2026", "notice-title": {"eng": "Synthetic"}, '
        + fields
        + "}]}"
    )


def test_ted_procedure_value_alone_is_published() -> None:
    res = parse_ted(
        _ted_proc('"estimated-value-proc": "460220.4", "estimated-value-cur-proc": "eur"')
    )
    assert not res.issues
    assert res.tenders[0].estimated_value == 460220.4
    assert res.tenders[0].currency == "EUR"


def test_ted_procedure_total_wins_over_lots_and_is_never_added_to_them() -> None:
    fields = (
        '"estimated-value-proc": "100", "estimated-value-cur-proc": "EUR", '
        '"estimated-value-lot": ["40", "50"], "estimated-value-cur-lot": ["EUR"]'
    )
    assert parse_ted(_ted_proc(fields)).tenders[0].estimated_value == 100.0


@pytest.mark.parametrize("bad", ['"NaN"', '"-1"', '"inf"', "true"])
def test_ted_unusable_procedure_value_is_unpublished_without_lot_fallback(bad: str) -> None:
    res = parse_ted(_ted_proc(f'"estimated-value-proc": {bad}, "estimated-value-lot": ["40"]'))
    assert not res.issues
    assert res.tenders[0].estimated_value is None


def test_ted_procedure_currency_is_kept_and_lot_currency_is_the_fallback() -> None:
    own = '"estimated-value-proc": "5", "estimated-value-cur-proc": "SEK"'
    assert parse_ted(_ted_proc(own)).tenders[0].currency == "SEK"
    lot_only = (
        '"estimated-value-proc": "5", "estimated-value-lot": ["5"], '
        '"estimated-value-cur-lot": ["SEK"]'
    )
    assert parse_ted(_ted_proc(lot_only)).tenders[0].currency == "SEK"


def test_ted_disagreeing_procedure_and_lot_currencies_are_not_compared_as_eur() -> None:
    fields = (
        '"estimated-value-proc": "5", "estimated-value-cur-proc": "EUR", '
        '"estimated-value-lot": ["5"], "estimated-value-cur-lot": ["SEK"]'
    )
    assert parse_ted(_ted_proc(fields)).tenders[0].currency == "EUR+SEK"


@pytest.mark.parametrize(
    "fields",
    [
        '"estimated-value-proc": ["5"]',
        '"estimated-value-proc": "abc"',
        '"estimated-value-proc": "5", "estimated-value-cur-proc": ["EUR"]',
    ],
)
def test_ted_malformed_procedure_fields_are_reported(fields: str) -> None:
    res = parse_ted(_ted_proc(fields))
    assert not res.tenders and len(res.issues) == 1


@pytest.mark.parametrize("zero", ['"0"', '"0.00"', "0"])
def test_ted_zero_procedure_total_is_a_placeholder_not_a_value(zero: str) -> None:
    alone = parse_ted(_ted_proc(f'"estimated-value-proc": {zero}'))
    assert not alone.issues and alone.tenders[0].estimated_value is None
    zero_lots = _ted_proc(f'"estimated-value-proc": {zero}, "estimated-value-lot": ["0"]')
    assert parse_ted(zero_lots).tenders[0].estimated_value is None
    real_lots = _ted_proc(
        f'"estimated-value-proc": {zero}, "estimated-value-lot": ["0", "2500000"], '
        '"estimated-value-cur-lot": ["EUR"]'
    )
    tender = parse_ted(real_lots).tenders[0]
    assert tender.estimated_value == 2500000.0 and tender.currency == "EUR"


def test_ted_non_numeric_procedure_value_names_the_field() -> None:
    res = parse_ted(_ted_proc('"estimated-value-proc": "abc"'))
    assert "estimated-value-proc" in res.issues[0].reason
