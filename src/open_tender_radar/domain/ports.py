"""Ports: how tenders enter the application."""

from __future__ import annotations

from typing import Protocol

from .models import ParseResult


class TenderSource(Protocol):
    def fetch(self) -> ParseResult:
        """Return normalised tenders from this source."""
        ...
