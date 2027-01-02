"""Dane zmiany etapu składek właściciela: polecenie, podgląd i odczyt okresów z ulgami."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from eliczydlo.moduly.zus.dane_kartoteka import OkresOsoby, PodstawaZdrowotnej, Skladka
from eliczydlo.moduly.zus.dane_tytul import RodzajRenty
from eliczydlo.moduly.zus.dane_wspolnik import TabelaOkna
from eliczydlo.silnik.okres import Okres


class Etap(Enum):
    ULGA_NA_START = "ulga_na_start"
    PREFERENCYJNE = "preferencyjne"
    MZP = "mzp"
    PELNE = "pelne"


@dataclass(frozen=True, slots=True)
class ZmienEtap:
    osoba_id: int
    etap: Etap
    od: date
    zgloszono: date | None
    chorobowe: bool
    # `None` bierze wartość z poprzedniego okresu, a gdy go nie ma, zmiana się nie udaje.
    podstawa_zdrowotnej: PodstawaZdrowotnej | None
    poczatek_dzialalnosci: date
    pierwsza_dzialalnosc: bool | None
    koniec_poprzedniej: date | None
    byly_pracodawca: bool | None
    rolnik_art_5a: bool | None
    # Odpowiedzi 0, 1, 2 i 0 do 4 potrzebne tylko wtedy, gdy osoba nie ma zapisanego statusu.
    emerytura_renta: str | None
    rodzaj_renty: RodzajRenty | None
    niepelnosprawnosc: str | None
    wspolpracuje_z: int | None


@dataclass(frozen=True, slots=True)
class PodgladEtapu:
    kod_tytulu: str
    etap: str
    zakres: tuple[Skladka, ...]
    # `None` znaczy, że podstawy na ten rok jeszcze nie ma albo etap jej nie ma, a uwaga mówi dlaczego.
    podstawa: Decimal | None
    koniec_ulgi: date | None
    poprzedni_do: date | None
    termin_zgloszenia: date | None
    do_korekty: tuple[Okres, ...]
    uwagi: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PokazPodleganie:
    # `None` znaczy wszystkie osoby firmy.
    osoba_id: int | None
    okres: Okres


@dataclass(frozen=True, slots=True)
class WierszPodlegania:
    id: int
    osoba_id: int
    osoba: str
    tabela: TabelaOkna
    od: date
    # `None` znaczy okres bez końca.
    do: date | None
    etap: str
    kod_tytulu: str | None
    ubezpieczenia: str
    # `None` znaczy, że etatu nie wpisano, a nie zero.
    etat: Decimal | None
    zawieszone: bool


@dataclass(frozen=True, slots=True)
class HistoriaPodlegania:
    wiersze: tuple[WierszPodlegania, ...]
    okresy: tuple[OkresOsoby, ...]
    uwagi: tuple[str, ...]
