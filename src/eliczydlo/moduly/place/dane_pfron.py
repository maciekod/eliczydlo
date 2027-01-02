"""Wpłata na PFRON za miesiąc: dane reguły, polecenie z odpowiedziami miesiąca i wynik z uwagami."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie


@dataclass(frozen=True, slots=True)
class DanePfron:
    """Wejście reguły `place.pfron`: etaty z umów, etaty z orzeczeniem i odpowiedzi miesiąca."""

    etaty: Decimal
    etaty_niepelnosprawnych: Decimal
    wylaczone_etaty: Decimal
    wylaczone_z_orzeczeniem: Decimal
    upadlosc: bool
    certyfikat: bool


@dataclass(frozen=True, slots=True)
class PoliczPfron:
    """Odpowiedzi za miesiąc: ile etatów odliczyć i czy zwalnia upadłość albo certyfikat. Dla liczenia i zapisu."""

    miesiac: Okres
    wylaczone_etaty: Decimal
    wylaczone_z_orzeczeniem: Decimal
    upadlosc: bool
    certyfikat: bool


@dataclass(frozen=True, slots=True)
class WynikPfron:
    obliczenie: Obliczenie
    uwagi: tuple[str, ...]
