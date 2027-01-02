"""Dane IP Box: prawa własności intelektualnej roku, ich koszty wskaźnika nexus, straty i reszty B+R z lat poprzednich."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto


@dataclass(frozen=True, slots=True)
class ResztaIp:
    # Id wiersza ewidencji IP roku; jeden wiersz może mieć stratę i resztę B+R, a klucze obu są osobne.
    id: int
    # Rok, w którym reszta powstała. Ważność liczy się od 31.12 tego roku.
    rok: int
    # Kwota nieodliczona, większa od zera, w pełnych groszach.
    kwota: Decimal


@dataclass(frozen=True, slots=True)
class CzescPrawa:
    # Przychód i koszt firmy w jednym oknie udziału, w kwotach firmy, bez przeliczenia na udział.
    przychod: Decimal
    koszt: Decimal
    udzial_licznik: int
    udzial_mianownik: int


@dataclass(frozen=True, slots=True)
class PrawoRoku:
    id: int
    # False: z ksiąg nie da się ustalić dochodu z prawa, art. 30cb ust. 3.
    mozna_ustalic: bool
    # True: prawo utracone w tym roku, art. 30ca ust. 13.
    utracone: bool
    czesci: tuple[CzescPrawa, ...]
    # Koszty wskaźnika nexus z art. 30ca ust. 4, w kwotach podatnika.
    nexus_a: Decimal
    nexus_b: Decimal
    nexus_c: Decimal
    nexus_d: Decimal
    # Koszty B+R tego prawa w roku, już po udziale wspólnika.
    br_biezace: Decimal
    # Straty z tego prawa, od najstarszej.
    straty: tuple[ResztaIp, ...]
    # Reszty B+R z tego prawa, od najstarszej.
    br_reszty: tuple[ResztaIp, ...]


@dataclass(frozen=True, slots=True)
class IpBox:
    prawa: tuple[PrawoRoku, ...]


@dataclass(frozen=True, slots=True)
class RokUtraconego:
    rok: int
    # Kwalifikowany dochód roku z IP Box, w pełnych groszach.
    kwalifikowany: Decimal
    # Podstawa roku przed stawką 5 %; zero albo mniej wyłącza rok z podatku.
    podstawa_surowa: Decimal
    # Podatek z IP Box za ten rok, z zapisanego obliczenia roku.
    podatek: Decimal


@dataclass(frozen=True, slots=True)
class UtrataPrawa:
    # Lata od zgłoszenia prawa do roku utraty, art. 30ca ust. 13.
    lata: tuple[RokUtraconego, ...]


@dataclass(frozen=True, slots=True)
class DaninaIp:
    # Podstawa z reguły IP Box, już w pełnych złotych.
    podstawa: Decimal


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
    # Prawo, ekspektatywa zgłoszona do urzędu albo licencja wyłączna.
    PRAWO = auto()
    EKSPEKTATYWA = auto()
    LICENCJA_WYLACZNA = auto()


class Ujecie(Enum):
    # Ujęcie prawa, produktu albo grupy produktów, art. 30ca ust. 9 i art. 30cb ust. 1 pkt 4 i 5.
    PRAWO = auto()
    PRODUKT = auto()
    GRUPA = auto()


class RodzajZapisuIp(Enum):
    PRZYCHOD = auto()
    KOSZT = auto()
    # Koszty wskaźnika nexus z art. 30cb ust. 1 pkt 1-4, oznaczone literami A-D.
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
    # Powody utraty prawa z art. 30ca ust. 13.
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
