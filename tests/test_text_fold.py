"""Accent-insensitive keyword matching (synthetic titles only)."""

from datetime import date

import pytest

from open_tender_radar.domain.evaluation import evaluate
from open_tender_radar.domain.filtering import match_tender
from open_tender_radar.domain.models import Outcome, Profile, Source, Tender
from open_tender_radar.domain.text import fold

TODAY = date(2026, 11, 4)


def mk(title: str) -> Tender:
    return Tender(
        id="1",
        source=Source.TED,
        title=title,
        buyer="b",
        cpv=frozenset({"99000000"}),
        estimated_value=None,
        deadline=None,
    )


def prof(include: tuple[str, ...] = (), exclude: tuple[str, ...] = ()) -> Profile:
    return Profile(
        name="p", cpv_prefixes=("72",), include_keywords=include, exclude_keywords=exclude
    )


def kw(title: str, p: Profile):
    ev = evaluate(mk(title), p, TODAY)
    return next(c for c in ev.criteria if c.name == "keywords")


def test_fold_strips_marks_keeps_enye_and_casefolds() -> None:
    assert fold("Análisis ÜBER") == "analisis uber"
    assert fold("año") == "año"
    assert fold("ano") == "ano"
    assert fold("año") != fold("ano")


def test_accented_title_unaccented_keyword() -> None:
    c = kw("Servicio de análisis de datos e informática", prof(("analisis", "informatica")))
    assert c.outcome is Outcome.PASS
    assert c.evidence == "keywords: analisis, informatica"  # as the profile wrote them


def test_accented_keyword_unaccented_title() -> None:
    c = kw("Servicio de analisis", prof(("análisis",)))
    assert c.outcome is Outcome.PASS
    assert c.evidence == "keywords: análisis"


def test_enye_not_folded_to_n() -> None:
    assert kw("Servicio de ano nuevo", prof(("año",))).outcome is Outcome.UNKNOWN
    assert kw("Servicio de año nuevo", prof(("ano",))).outcome is Outcome.UNKNOWN
    assert kw("Servicio de año nuevo", prof(("año",))).outcome is Outcome.PASS


def test_exclude_keywords_folded() -> None:
    c = kw("Suministro de mobiliário", prof(("suministro",), ("mobiliario",)))
    assert c.outcome is Outcome.FAIL
    assert c.evidence == "excluded keywords: mobiliario"
    assert (
        match_tender(mk("Suministro de mobiliário"), prof(("suministro",), ("mobiliario",))) is None
    )


def test_filter_include_folded_and_reason_keeps_profile_spelling() -> None:
    m = match_tender(mk("Gestión de datos"), prof(("gestion",)))
    assert m is not None and m.reasons == ("keywords in title: gestion",)


@pytest.mark.parametrize("title", ["Servicio de informática", "SERVICIO DE INFORMATICA"])
def test_case_and_accent_together(title: str) -> None:
    assert kw(title, prof(("Informática",))).outcome is Outcome.PASS
