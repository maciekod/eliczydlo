"""Różnice kursowe CIT (art. 9b i 15a): metoda, zdarzenia, kursy i polecenia usługi.

Wartość każdego Enuma to zapis w bazie, bo CHECK tabel tego kroku wymienia te same napisy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from eliczydlo.moduly.cit.dane_roznice import ZrodloPrzychodow


class MetodaRoznic(Enum):
    PODATKOWA = "podatkowa"
    RACHUNKOWA = "rachunkowa"


class ZdarzenieKursowe(Enum):
    PRZYCHOD_NALEZNY = "przychod_nalezny"
    KOSZT = "koszt"
    SRODKI_WLASNE = "srodki_wlasne"
    POZYCZKA_UDZIELONA = "pozyczka_udzielona"
    POZYCZKA_OTRZYMANA = "pozyczka_otrzymana"


class ZrodloKursu(Enum):
    FAKTYCZNY = "faktyczny"
    SREDNI_NBP = "sredni_nbp"


@dataclass(frozen=True, slots=True)
class DaneRoznicyKursowej:
    # Wynik dla przypadku z samymi kursami, bez zapisu. Kursy w złotych za jednostkę waluty.
    zdarzenie: ZdarzenieKursowe
    waluta: str
    kwota_wal: Decimal
    dzien_poczatku: date
    kurs_poczatkowy: Decimal
    dzien_konca: date
    kurs_koncowy: Decimal
    zrodlo_koncowego: ZrodloKursu
    kurs_sredni_konca: Decimal


@dataclass(frozen=True, slots=True)
class UjmijRozniceKursowa:
    # Polecenie ujęcia zrealizowanej różnicy. `kurs_poczatkowy = None` znaczy kurs średni NBP z dnia wskazanego przez termin.
    zdarzenie: ZdarzenieKursowe
    waluta: str
    kwota_wal: Decimal
    dzien_poczatku: date
    kurs_poczatkowy: Decimal | None
    dzien_konca: date
    kurs_koncowy: Decimal | None
    zrodlo_koncowego: ZrodloKursu
    zrodlo: ZrodloPrzychodow
    # Zrealizowana różnica już ujęta w księgach dla tego zdarzenia, w złotych z groszami, kwoty dodatnie.
    zaksiegowana_dodatnia: Decimal
    zaksiegowana_ujemna: Decimal
    dekret_id: int | None
    opis: str


@dataclass(frozen=True, slots=True)
class DaneWyboruMetody:
    metoda: MetodaRoznic
    badane_sprawozdania: bool
    poczatek_stosowania: date
    # Rok, od którego rezygnuje się z metody rachunkowej. `None`, gdy nie ma rezygnacji.
    poczatek_roku_rezygnacji: date | None


@dataclass(frozen=True, slots=True)
class DaneKorektyWyceny:
    metoda: MetodaRoznic
    wycena_przychody: Decimal
    wycena_koszty: Decimal
    odwrocenie_przychody: Decimal
    odwrocenie_koszty: Decimal


@dataclass(frozen=True, slots=True)
class PrzejscieMetody:
    # Przejście z art. 9b ust. 5 i 6: naliczone różnice z ksiąg na ostatni dzień poprzedniego roku.
    rok_koniec: date
    dodatnie: Decimal
    ujemne: Decimal
    zrodlo: ZrodloPrzychodow


@dataclass(frozen=True, slots=True)
class PokazMetode:
    # Dzień, dla którego pyta się o metodę. Bez czynnego oświadczenia wychodzi metoda podatkowa.
    dzien: date


@dataclass(frozen=True, slots=True)
class MetodaNaDzien:
    dzien: date
    metoda: MetodaRoznic
