from datetime import date
from pathlib import Path

import pytest

from open_tender_radar.domain.evaluation import evaluate
from open_tender_radar.domain.filtering import filter_tenders, match_tender
from open_tender_radar.domain.models import Outcome, Profile, Source, Tender, Verdict
from open_tender_radar.profile import load_profile

TODAY = date(2026, 11, 4)
PROFILE = Profile(
    name="p",
    cpv_prefixes=("72",),
    include_keywords=("datos",),
    exclude_keywords=("mobiliario",),
    min_value=1000,
    max_value=100000,
)


def mk(**kw: object) -> Tender:
    base: dict[str, object] = {
        "id": "1",
        "source": Source.TED,
        "title": "Servicio de datos",
        "buyer": "b",
        "cpv": frozenset({"72000000"}),
        "estimated_value": 5000.0,
        "deadline": date(2026, 12, 1),
    }
    base.update(kw)
    return Tender(**base)  # type: ignore[arg-type]


def test_go_when_every_criterion_passes() -> None:
    ev = evaluate(mk(), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO
    assert {c.name for c in ev.criteria} == {"cpv", "value", "deadline", "keywords"}


@pytest.mark.parametrize(
    ("kw", "name"),
    [
        ({"cpv": frozenset({"45000000"})}, "cpv"),
        ({"estimated_value": 10.0}, "value"),
        ({"estimated_value": 1e9}, "value"),
        ({"deadline": date(2026, 11, 5)}, "deadline"),
        ({"title": "mobiliario de datos"}, "keywords"),
    ],
)
def test_no_go_names_the_failed_criterion(kw: dict[str, object], name: str) -> None:
    ev = evaluate(mk(**kw), PROFILE, TODAY)
    assert ev.verdict is Verdict.NO_GO
    assert any(c.name == name and c.outcome is Outcome.FAIL for c in ev.criteria)


def test_review_when_value_or_deadline_unknown() -> None:
    assert evaluate(mk(estimated_value=None), PROFILE, TODAY).verdict is Verdict.REVIEW
    assert evaluate(mk(deadline=None), PROFILE, TODAY).verdict is Verdict.REVIEW


def test_missing_keyword_alone_does_not_block() -> None:
    ev = evaluate(mk(title="Servicio"), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO


def test_no_value_limits_always_pass_value() -> None:
    p = Profile(name="x", cpv_prefixes=("72",))
    ev = evaluate(mk(estimated_value=None), p, TODAY)
    assert ev.criteria[1].outcome is Outcome.PASS


def test_filter_keeps_reason_and_drops_excluded() -> None:
    m = match_tender(mk(), PROFILE)
    assert m is not None and "CPV 72000000" in m.reasons[0]
    assert match_tender(mk(title="mobiliario"), PROFILE) is None
    assert match_tender(mk(cpv=frozenset({"45"}), title="otra cosa"), PROFILE) is None
    kw_only = match_tender(mk(cpv=frozenset({"45"})), PROFILE)
    assert kw_only is not None and kw_only.reasons == ("keywords in title: datos",)
    assert len(filter_tenders((mk(), mk(title="mobiliario")), PROFILE)) == 1


def test_load_profile(tmp_path: Path) -> None:
    f = tmp_path / "p.yaml"
    f.write_text("name: n\ncpv_prefixes: ['72']\nmin_value: 5\n", encoding="utf-8")
    p = load_profile(f)
    assert p.cpv_prefixes == ("72",) and p.min_value == 5.0 and p.max_value is None


def test_load_profile_rejects_bad_input(tmp_path: Path) -> None:
    f = tmp_path / "p.yaml"
    f.write_text("- a\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_profile(f)
    f.write_text("name: n\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cpv_prefixes"):
        load_profile(f)


def test_award_notice_is_no_go_with_status_criterion() -> None:
    ev = evaluate(mk(notice_type="can-standard", deadline=None), PROFILE, TODAY)
    assert ev.verdict is Verdict.NO_GO
    status = next(c for c in ev.criteria if c.name == "status")
    assert status.outcome is Outcome.FAIL and "can-standard" in status.evidence


def test_contract_notice_passes_status_and_keeps_verdict() -> None:
    ev = evaluate(mk(notice_type="cn-standard"), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO
    assert next(c for c in ev.criteria if c.name == "status").outcome is Outcome.PASS


def test_unclassified_notice_type_is_unknown_and_never_blocks() -> None:
    ev = evaluate(mk(notice_type="pin-only"), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO
    assert next(c for c in ev.criteria if c.name == "status").outcome is Outcome.UNKNOWN


def test_no_notice_type_adds_no_status_criterion() -> None:
    ev = evaluate(mk(), PROFILE, TODAY)
    assert "status" not in {c.name for c in ev.criteria}


def _placsp(code: str | None, **kw: object) -> Tender:
    return mk(source=Source.PLACSP, notice_type=code, **kw)


@pytest.mark.parametrize("code", ["ADJ", "RES", "ANUL"])
def test_placsp_awarded_resolved_or_annulled_is_no_go(code: str) -> None:
    ev = evaluate(_placsp(code), PROFILE, TODAY)
    assert ev.verdict is Verdict.NO_GO
    status = next(c for c in ev.criteria if c.name == "status")
    assert status.outcome is Outcome.FAIL and code in status.evidence


def test_placsp_published_passes_status_and_keeps_verdict() -> None:
    ev = evaluate(_placsp("PUB"), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO
    assert next(c for c in ev.criteria if c.name == "status").outcome is Outcome.PASS


@pytest.mark.parametrize("code", ["EV", "XYZ"])
def test_placsp_evaluation_or_unknown_code_is_unknown_and_never_blocks(code: str) -> None:
    ev = evaluate(_placsp(code), PROFILE, TODAY)
    assert ev.verdict is Verdict.GO
    assert next(c for c in ev.criteria if c.name == "status").outcome is Outcome.UNKNOWN


def test_ted_prefixes_are_not_applied_to_placsp_codes() -> None:
    ev = evaluate(_placsp("can-standard"), PROFILE, TODAY)
    assert next(c for c in ev.criteria if c.name == "status").outcome is Outcome.UNKNOWN


@pytest.mark.parametrize("currency", [None, "EUR"])
def test_value_in_eur_or_unspecified_currency_is_compared(currency: str | None) -> None:
    ev = evaluate(mk(estimated_value=10.0, currency=currency), PROFILE, TODAY)
    value = next(c for c in ev.criteria if c.name == "value")
    assert value.outcome is Outcome.FAIL and "10 EUR below minimum" in value.evidence


@pytest.mark.parametrize("amount", [10.0, 5000.0, 1e9])
def test_value_in_another_currency_is_unknown_never_compared(amount: float) -> None:
    ev = evaluate(mk(estimated_value=amount, currency="USD"), PROFILE, TODAY)
    value = next(c for c in ev.criteria if c.name == "value")
    assert value.outcome is Outcome.UNKNOWN
    assert value.evidence == "value in USD, not converted"
    assert ev.verdict is Verdict.REVIEW


def test_other_currency_without_value_limits_still_passes_the_value_criterion() -> None:
    p = Profile(name="n", cpv_prefixes=("72",), include_keywords=("datos",))
    ev = evaluate(mk(estimated_value=5000.0, currency="USD"), p, TODAY)
    value = next(c for c in ev.criteria if c.name == "value")
    assert value.outcome is Outcome.PASS


def test_ted_mixed_currency_value_is_unknown_never_compared() -> None:
    ev = evaluate(mk(estimated_value=10.0, currency="EUR+USD"), PROFILE, TODAY)
    value = next(c for c in ev.criteria if c.name == "value")
    assert value.outcome is Outcome.UNKNOWN
    assert value.evidence == "value in EUR+USD, not converted"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ("min_value: .nan", "min_value"),
        ("max_value: .inf", "max_value"),
        ("min_value: -.inf", "min_value"),
        ("min_value: nan", "min_value"),
        ("min_value: true", "min_value"),
        ("max_value: -1", "max_value"),
        ("max_value: abc", "max_value"),
        ("min_value: [1]", "min_value"),
        (f"max_value: 1{'0' * 400}", "max_value"),
        ("min_days_to_deadline: true", "min_days_to_deadline"),
        ("min_days_to_deadline: 7.5", "min_days_to_deadline"),
        ("min_days_to_deadline: -1", "min_days_to_deadline"),
        ("min_days_to_deadline: .inf", "min_days_to_deadline"),
        ("min_days_to_deadline:", "min_days_to_deadline"),
        ("min_value: 10\nmax_value: 5", "min_value"),
    ],
)
def test_load_profile_rejects_bad_numbers(tmp_path: Path, body: str, field: str) -> None:
    f = tmp_path / "p.yaml"
    f.write_text(f"cpv_prefixes: ['72']\n{body}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=field):
        load_profile(f)


def test_load_profile_accepts_valid_number_forms(tmp_path: Path) -> None:
    f = tmp_path / "p.yaml"
    # PyYAML reads `1e6` as a string; it has always been accepted and must stay so.
    f.write_text(
        "cpv_prefixes: ['72']\nmin_value: 0\nmax_value: 1e6\nmin_days_to_deadline: 0\n",
        encoding="utf-8",
    )
    p = load_profile(f)
    assert (p.min_value, p.max_value, p.min_days_to_deadline) == (0.0, 1_000_000.0, 0)
    f.write_text(
        "cpv_prefixes: ['72']\nmin_value: 5\nmax_value: 5\nmin_days_to_deadline: 7.0\n",
        encoding="utf-8",
    )
    p = load_profile(f)
    assert (p.min_value, p.max_value, p.min_days_to_deadline) == (5.0, 5.0, 7)
