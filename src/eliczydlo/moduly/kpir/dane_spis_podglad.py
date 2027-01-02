"""Podgląd spisu z VAT przy likwidacji i spis miesięczny: dane wyniku, odpowiedzi o VAT i ustawienie. Bez SQL i reguł."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.kpir.dane_spis import PodgladSpisu, Spis, ZapiszSpis
from eliczydlo.moduly.vat.dane_remanent import PowodSpisu
from eliczydlo.silnik.odmowa import OpisOdmowy


@dataclass(frozen=True, slots=True)
class PozycjaVatLikwidacji:
    # Numer pozycji liczy się od zera, w kolejności składników spisu.
    numer: int
    bylo_odliczenie: bool
    wartosc_na_dzien_spisu: Decimal


@dataclass(frozen=True, slots=True)
class PytanieVatLikwidacji:
    powod: PowodSpisu
    wniosek_ceidg: bool | None
    ostatnia_czynnosc: date | None
    pozycje: tuple[PozycjaVatLikwidacji, ...]


@dataclass(frozen=True, slots=True)
class PodgladSpisuPelny:
    podstawa: PodgladSpisu
    poprzedni: Spis | None
    roznica: Decimal | None
    # None znaczy, że firma nie ma wiersza VAT albo nie podano odpowiedzi, a nie że VAT wynosi zero.
    vat_od_towarow: Decimal | None
    # Powód zamiast kwoty VAT, gdy reguła odmawia. Spis da się zapisać mimo tego.
    powod_braku_vat: OpisOdmowy | None
    skutki: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class UstawSpisCoMiesiac:
    co_miesiac: bool
    od: date


# Polecenie podglądu: spis jak przy zapisie plus odpowiedzi o VAT. Ten sam spis daje ten sam podgląd co zapis.
@dataclass(frozen=True, slots=True)
class PodgladSpisuVat:
    spis: ZapiszSpis
    vat: PytanieVatLikwidacji | None
