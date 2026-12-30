import json

import pytest

from open_tender_radar.adapters.placsp import parse_placsp
from open_tender_radar.adapters.ted import parse_ted

DEEP = "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&idEvl=Ab1%2B%3D%3D"


def _placsp(links: str) -> str | None:
    xml = (
        '<feed xmlns="http://www.w3.org/2005/Atom"'
        ' xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"'
        ' xmlns:ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2">'
        f"<entry><title>t</title>{links}<ext:ContractFolderStatus>"
        "<cbc:ContractFolderID>X</cbc:ContractFolderID>"
        "</ext:ContractFolderStatus></entry></feed>"
    )
    res = parse_placsp(xml.encode())
    assert not res.issues
    return res.tenders[0].url


def _link(href: str, rel: str = "") -> str:
    escaped = href.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    escaped = escaped.replace("\n", "&#10;").replace("\t", "&#9;")
    return f'<link href="{escaped}"{rel}/>'


@pytest.mark.parametrize(
    "href",
    [DEEP, DEEP.replace("contrataciondelestado.es", "contrataciondelsectorpublico.gob.es")],
)
def test_placsp_entry_link_becomes_url(href: str) -> None:
    assert _placsp(_link(href)) == href


def test_placsp_takes_the_alternate_link_only() -> None:
    other = _link("https://contrataciondelestado.es/other", ' rel="self"')
    assert _placsp(other + _link(DEEP, ' rel="alternate"')) == DEEP
    assert _placsp(other) is None
    assert _placsp("") is None


@pytest.mark.parametrize(
    "href",
    [
        "",
        "http://contrataciondelestado.es/n/1",
        "javascript:alert(1)",
        "//contrataciondelestado.es/n/1",
        "https://example.com/n/1",
        "https://contrataciondelestado.es.example.com/n/1",
        "https://evilcontrataciondelestado.es/n/1",
        "https://contratacionde\u013aestado.es/n/1",
        "https://user@contrataciondelestado.es/n/1",
        "https://contrataciondelestado.es@example.com/n/1",
        "https://contrataciondelestado.es:8443/n/1",
        "https://contrataciondelestado.es\\@example.com/n/1",
        "https://ted.europa.eu/en/notice/-/detail/1-2026",
        "https://contrataciondelestado.es/",
        "https://contrataciondelestado.es/a b",
        "https://contrataciondelestado.es/a\nb",
        "https://contrataciondelestado.es/a\tb",
        "https://contrataciondelestado.es/n/1\n",
        " https://contrataciondelestado.es/n/1",
        "https://contrataciondelestado.es/a)[x](https://example.com",
        "https://contrataciondelestado.es/a>b",
        "https://contrataciondelestado.es/a|b",
        "https://contrataciondelestado.es/a`b",
    ],
)
def test_placsp_untrusted_link_yields_no_url(href: str) -> None:
    assert _placsp(_link(href)) is None


def _ted(publication: object) -> str | None:
    notice = {"publication-number": publication, "notice-title": {"eng": "t"}}
    res = parse_ted(json.dumps({"notices": [notice]}))
    assert not res.issues
    return res.tenders[0].url


@pytest.mark.parametrize("number", ["1-2026", "674346-2026", "00176184-2026"])
def test_ted_publication_number_builds_notice_url(number: str) -> None:
    assert _ted(number) == f"https://ted.europa.eu/en/notice/-/detail/{number}"


@pytest.mark.parametrize(
    "number",
    [
        "",
        "674346",
        "674346-26",
        "123456789-2026",
        "674346-2026\n",
        " 674346-2026",
        "674346-2026/../x",
        "674346-2026?a=1",
        "1)-2026",
        "\u0661\u0662-2026",
        674346,
    ],
)
def test_ted_invalid_publication_number_yields_no_url(number: object) -> None:
    assert _ted(number) is None
