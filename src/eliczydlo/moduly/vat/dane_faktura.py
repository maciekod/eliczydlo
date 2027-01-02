"""Dane faktur VAT: polecenia terminu wpłaty podatku (art. 103) i kwot na fakturze (art. 106e). Bez SQL i bez reguł."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto

from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie


@dataclass(frozen=True, slots=True)
class DaneWplaty:
    # Miesiąc, w którym powstał obowiązek podatkowy; termin liczy się od jego ostatniego dnia.
    okres: Okres
    # Pierwszy miesiąc kwartału po utracie prawa do rozliczeń kwartalnych (art. 103 ust. 1a).
    pierwszy_miesiac_po_utracie: bool


class MetodaKwot(Enum):
    # Cena podana netto albo brutto: od tego zależy, z której kwoty liczy się podatek (art. 106e ust. 1 pkt 14, ust. 7).
    OD_NETTO = auto()
    OD_BRUTTO = auto()


class SumowaniePodatku(Enum):
    # Podatek od sumy pozycji albo suma podatków z pozycji (art. 106e ust. 1 pkt 14, ust. 10).
    OD_SUMY = auto()
    Z_POZYCJI = auto()


class StawkaFaktury(Enum):
    PODSTAWOWA = auto()
    OBNIZONA = auto()
    OBNIZONA_DRUGA = auto()
    ZERO_KRAJ = auto()
    WDT = auto()
    EKSPORT = auto()
    ZWOLNIONA = auto()
    NP_I = auto()
    NP_II = auto()
    ODWROTNE = auto()
    OSS = auto()


class WalutaFaktury(Enum):
    PLN = auto()
    EUR = auto()
    INNA = auto()


@dataclass(frozen=True, slots=True)
class PozycjaRachunku:
    # Stawka po wyborze z listy; stawka_oss to ułamek, nie procent.
    stawka: StawkaFaktury
    cena: Decimal
    ilosc: Decimal
    opust: Decimal
    stawka_oss: Decimal | None


@dataclass(frozen=True, slots=True)
class DaneRachunkuFaktury:
    # Dzień czynności wyznacza stawkę (art. 41 ust. 14a), więc wchodzi do rachunku razem z pozostałymi danymi.
    dzien_czynnosci: date
    metoda: MetodaKwot
    sumowanie: SumowaniePodatku
    waluta: WalutaFaktury
    pozycje: tuple[PozycjaRachunku, ...]


@dataclass(frozen=True, slots=True)
class PozycjaKwot:
    # Stawka podana jako kod z bazy, np. `23`, `0 WDT`; stawka_oss w procentach, np. 19.
    stawka_kod: str
    cena: Decimal
    ilosc: Decimal
    opust: Decimal
    stawka_oss: Decimal | None


@dataclass(frozen=True, slots=True)
class DaneKwotFaktury:
    dzien_czynnosci: date
    metoda: MetodaKwot
    sumowanie: SumowaniePodatku
    waluta: str
    pozycje: tuple[PozycjaKwot, ...]


@dataclass(frozen=True, slots=True)
class KwotaPozycji:
    netto: Decimal
    podatek: Decimal
    brutto: Decimal


@dataclass(frozen=True, slots=True)
class KwotaStawki:
    stawka_kod: str
    # Ułamek, np. 0,23; None, gdy stawka nie ma podatku według tabeli albo OSS ma dwie różne stawki.
    stawka: Decimal | None
    netto: Decimal
    podatek: Decimal
    brutto: Decimal


@dataclass(frozen=True, slots=True)
class KwotyFaktury:
    pozycje: tuple[KwotaPozycji, ...]
    stawki: tuple[KwotaStawki, ...]
    netto: Decimal
    podatek: Decimal
    brutto: Decimal
    obliczenie: Obliczenie


class RodzajNabycia(Enum):
    # Rodzaj usługi z art. 88 ust. 1 pkt 4 lit. b i c. Catering to GASTRONOMIA, bo nie ma osobnej wartości.
    INNE = auto()
    NOCLEG = auto()
    NOCLEG_DO_ODPRZEDAZY = auto()
    GASTRONOMIA = auto()
    POSILKI_DLA_PASAZEROW = auto()


@dataclass(frozen=True, slots=True)
class DaneZakazu:
    dzien: date
    usluga: RodzajNabycia


@dataclass(frozen=True, slots=True)
class DaneNieodliczonego:
    dzien: date
    # Podatek z faktury ze znakiem; korekta ma minus, tak jak w rejestrze.
    naliczony: Decimal
    # Odliczona kwota ze znakiem faktury; zero pasuje do każdego znaku.
    odliczony: Decimal


@dataclass(frozen=True, slots=True)
class DaneZaplatyDluznika:
    dzien_zaplaty: date
    # Podatek z korekty art. 89b ust. 1, bez znaku.
    podatek_skorygowany: Decimal
    # Brutto objęte tą korektą.
    naleznosc_skorygowana: Decimal
    # Zapłata z tego dnia.
    zaplacono: Decimal
    # Wcześniejsze zapłaty tej należności, zero gdy ich nie było.
    zaplacono_wczesniej: Decimal
    # Suma wcześniejszych zwiększeń podatku naliczonego, zero gdy ich nie było.
    zwiekszono_wczesniej: Decimal


@dataclass(frozen=True, slots=True)
class PoleDeklaracji:
    kod: str
    nazwa: str


@dataclass(frozen=True, slots=True)
class WzorDeklaracji:
    kod: str
    # Symbol wzoru z urzędowego schematu, np. VAT-7 (23), który trafia do pola KodFormularza.
    kod_systemowy: str
