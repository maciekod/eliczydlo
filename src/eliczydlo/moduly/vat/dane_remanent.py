"""Dane remanentu likwidacyjnego VAT (art. 14 ustawy o VAT): powód spisu, pozycje i rozliczenie. Bez SQL i bez reguł."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.silnik.slad import Obliczenie


class PowodSpisu(Enum):
    ZAPRZESTANIE = auto()
    ROZWIAZANIE_SPOLKI = auto()
    BEZCZYNNOSC = auto()


class StawkaTowaru(Enum):
    PODSTAWOWA = auto()
    OBNIZONA = auto()
    OBNIZONA_DRUGA = auto()


@dataclass(frozen=True, slots=True)
class PozycjaSpisu:
    id: str
    wartosc_na_dzien_spisu: Decimal
    stawka: StawkaTowaru
    bylo_odliczenie: bool


@dataclass(frozen=True, slots=True)
class DaneSpisu:
    powod: PowodSpisu
    pozycje: tuple[PozycjaSpisu, ...]
    wniosek_ceidg: bool | None
    zawieszona: bool
    ostatnia_czynnosc: date | None


@dataclass(frozen=True, slots=True)
class StawkaPozycji:
    pozycja_id: int
    nazwa: str
    # None znaczy, że stawkę bierze się z pozycji spisu.
    stawka: StawkaTowaru | None
    bylo_odliczenie: bool
    wartosc_na_dzien_spisu: Decimal


@dataclass(frozen=True, slots=True)
class RozliczRemanent:
    spis_id: int | None
    powod: PowodSpisu
    dzien: date
    wniosek_ceidg: bool | None
    ostatnia_czynnosc: date | None
    stawki: tuple[StawkaPozycji, ...]


@dataclass(frozen=True, slots=True)
class PodgladRemanentu:
    # Bez obowiązku podstawa i dzień są zerem i brakiem, a podatek zawsze jest w złotych.
    podstawa: Decimal
    podatek: Decimal
    obowiazek: bool
    dzien_opodatkowania: date | None
    miejsce: str | None
    stornowane: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RozliczonyRemanent:
    obliczenie_id: int
    obliczenie: Obliczenie
    wpis_id: int | None
