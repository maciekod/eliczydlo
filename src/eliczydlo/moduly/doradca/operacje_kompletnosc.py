"""Operacja „Miesiące bez wpisów”: odczyt kompletności KPiR, ewidencji i ksiąg po częściach miesiąca. Tylko odczyt."""

from __future__ import annotations

from typing import Never

from eliczydlo.moduly.doradca import usluga
from eliczydlo.moduly.doradca.dane_kompletnosc import (
    PokazKompletnosc,
    StanMiesiaca,
    WierszKompletnosci,
    WynikKompletnosci,
)
from eliczydlo.operacje.deklaracja import FiltrListy, KolumnaWyniku, Menu, Operacja, PoleWejscia, Skutek, WynikLista
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.strona.widok import RodzajKolumny, Ton

_NAZWY_KSIEG: tuple[tuple[Ksiega, str], ...] = (
    (Ksiega.KPIR, "KPiR"),
    (Ksiega.EWIDENCJA_RYCZALTU, "Ewidencja ryczałtu"),
    (Ksiega.KSIEGI_RACHUNKOWE, "Księgi rachunkowe"),
)

_NAZWY_STANU: tuple[tuple[StanMiesiaca, str], ...] = (
    (StanMiesiaca.SA_WPISY, "są wpisy"),
    (StanMiesiaca.ZAWIESZONY, "zawieszona działalność"),
    (StanMiesiaca.TRWA, "miesiąc trwa"),
    (StanMiesiaca.BRAK_WPISOW, "brak wpisów"),
    (StanMiesiaca.NIE_SPRAWDZONO, "nie sprawdzono"),
)

# Każda księga ma własny widok, który otwiera się na miesiącu z wiersza
_ADRESY_KSIEG: dict[Ksiega, str] = {
    Ksiega.KPIR: "/op/kpir/ksiega",
    Ksiega.EWIDENCJA_RYCZALTU: "/op/ryczalt/ewidencja",
    Ksiega.KSIEGI_RACHUNKOWE: "/op/ksiegi/dziennik",
}


def _adres(wiersz: WierszKompletnosci) -> str:
    # Dni bez cech nie mają księgi, więc nie mają też dokąd prowadzić
    if wiersz.ksiega is None:
        return ""
    return f"{_ADRESY_KSIEG[wiersz.ksiega]}?miesiac={wiersz.miesiac.od:%Y-%m}"


def _ton_stanu(wiersz: WierszKompletnosci) -> Ton:
    if wiersz.stan in (StanMiesiaca.BRAK_WPISOW, StanMiesiaca.NIE_SPRAWDZONO):
        return Ton.UWAGA
    return Ton.ZWYKLY


def _do_sprawdzenia(wiersz: WierszKompletnosci) -> bool:
    return wiersz.stan in (StanMiesiaca.BRAK_WPISOW, StanMiesiaca.NIE_SPRAWDZONO)


type OperacjaKompletnosci = Operacja[PokazKompletnosc, WynikKompletnosci, WierszKompletnosci, Never]

OPERACJE: tuple[OperacjaKompletnosci, ...] = (
    Operacja(
        klucz="doradca.kompletnosc",
        nazwa="Miesiące bez wpisów",
        opis="Każdy miesiąc roku po częściach według formy firmy: są wpisy, brak wpisów, zawieszenie albo miesiąc trwa.",
        skutek=Skutek.ODCZYT,
        polecenie=PokazKompletnosc,
        wykonaj=usluga.kompletnosc,
        pola=(
            PoleWejscia(
                nazwa="miesiac",
                etykieta="Miesiąc",
                podpowiedz="Program pokaże cały rok tego miesiąca.",
            ),
        ),
        wynik=WynikLista(
            kolumny=(
                KolumnaWyniku(nazwa="miesiac", naglowek="Miesiąc", adres=_adres),
                KolumnaWyniku(nazwa="ksiega", naglowek="Księga", nazwy=_NAZWY_KSIEG, brak="nie ustalono"),
                KolumnaWyniku(
                    nazwa="stan",
                    naglowek="Stan",
                    rodzaj=RodzajKolumny.STAN,
                    nazwy=_NAZWY_STANU,
                    ton=_ton_stanu,
                ),
            ),
            panel=(
                KolumnaWyniku(nazwa="dni", naglowek="Dni"),
                KolumnaWyniku(nazwa="powod", naglowek="Powód"),
            ),
            filtry=(FiltrListy(klucz="braki", etykieta="Do sprawdzenia", warunek=_do_sprawdzenia),),
            pusto="Nie ma miesięcy do pokazania.",
        ),
        menu=Menu("Kontrola ksiąg", 10),
    ),
)
