"""Dane ewidencji IP Box: prawa, zapisy przychodów i kosztów oraz ich wyniki. Bez bazy i bez reguł."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.moduly.pit.dane_ipbox import CzescPrawa


class RodzajPrawa(Enum):
    # Rodzaje z art. 30ca ust. 2 pkt 1-8.
    PATENT = auto()
    WZOR_UZYTKOWY = auto()
    WZOR_PRZEMYSLOWY = auto()
    TOPOGRAFIA = auto()
    DODATKOWE_OCHRONNE = auto()
    REJESTRACJA_LEKU = auto()
    ODMIANA_ROSLIN = auto()
    PROGRAM = auto()


class TytulPrawa(Enum):
    # Prawo, ekspektatywa (ust. 12) albo licencja wyłączna (ust. 14).
    PRAWO = auto()
    EKSPEKTATYWA = auto()
    LICENCJA_WYLACZNA = auto()


class Ujecie(Enum):
    # Ujęcie z art. 30ca ust. 9 i art. 30cb ust. 1 pkt 4 i 5.
    PRAWO = auto()
    PRODUKT = auto()
    GRUPA = auto()


class RodzajZapisuIp(Enum):
    PRZYCHOD = auto()
    KOSZT = auto()
    # Wskaźnik nexus z art. 30cb ust. 1 pkt 1-4: koszty A, B, C i D.
    NEXUS_A = auto()
    NEXUS_B = auto()
    NEXUS_C = auto()
    NEXUS_D = auto()


class ZrodloIp(Enum):
    # Źródła przychodu z art. 30ca ust. 7 pkt 1-4.
    LICENCJA = auto()
    SPRZEDAZ = auto()
    CENA_PRODUKTU = auto()
    ODSZKODOWANIE = auto()


class PowodUtraty(Enum):
    # Powody z art. 30ca ust. 13: wycofanie zgłoszenia, odmowa albo odrzucenie.
    WYCOFANIE = auto()
    ODMOWA = auto()
    ODRZUCENIE = auto()


@dataclass(frozen=True, slots=True)
class DodajPrawo:
    nazwa: str
    rodzaj: RodzajPrawa
    tytul: TytulPrawa
    ujecie: Ujecie
    wytworzone_w_br: bool
    dzien_poczatku: date


@dataclass(frozen=True, slots=True)
class ZakonczPrawo:
    prawo_id: int
    dzien: date
    powod: PowodUtraty


@dataclass(frozen=True, slots=True)
class DodajZapisIp:
    prawo_id: int
    data: date
    rodzaj: RodzajZapisuIp
    zrodlo: ZrodloIp | None
    kwota: Decimal
    opis: str
    bezposredni: bool | None


@dataclass(frozen=True, slots=True)
class StornujZapisIp:
    zapis_id: int
    powod: str


@dataclass(frozen=True, slots=True)
class PokazEwidencjeIp:
    rok: int


@dataclass(frozen=True, slots=True)
class PrawoIp:
    id: int
    nazwa: str
    rodzaj: RodzajPrawa
    tytul: TytulPrawa
    ujecie: Ujecie
    dzien_poczatku: date
    # None oznacza, że prawo trwa.
    dzien_utraty: date | None


@dataclass(frozen=True, slots=True)
class KwotyPrawa:
    # Części okien udziału i cztery kwoty nexus z całej firmy, narastająco od początku prac do końca roku.
    czesci: tuple[CzescPrawa, ...]
    nexus_a: Decimal
    nexus_b: Decimal
    nexus_c: Decimal
    nexus_d: Decimal


@dataclass(frozen=True, slots=True)
class WierszIp:
    id: int
    nazwa: str
    przychod: Decimal
    koszt: Decimal
    dochod: Decimal
    nexus: Decimal


@dataclass(frozen=True, slots=True)
class EwidencjaIp:
    wiersze: tuple[WierszIp, ...]
    uwagi: tuple[str, ...]
