"""Usługa „Miesiące bez wpisów” i rozpoznanie nowej firmy. Czyta księgi i faktury, niczego nie zapisuje.

Każdy miesiąc dzieli się na części według cech firmy. Część bez cech dostaje własny wiersz, żeby dni bez formy
opodatkowania nie znikały z listy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import assert_never

from eliczydlo.moduly.doradca.dane_kompletnosc import (
    PokazKompletnosc,
    StanMiesiaca,
    WierszKompletnosci,
    WynikKompletnosci,
)
from eliczydlo.moduly.faktury import usluga_odczyt as faktury_odczyt
from eliczydlo.moduly.kpir import usluga as kpir_usluga
from eliczydlo.moduly.ksiegi import usluga as ksiegi_usluga
from eliczydlo.moduly.rdzen import usluga as rdzen_usluga
from eliczydlo.moduly.ryczalt import usluga as ryczalt_usluga
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres, dzien_po, dzien_przed

KODY_ODMOW: tuple[str, ...] = (
    "doradca.rok_przyszly",
    "doradca.rok_przed_poczatkiem",
    "doradca.rok_po_zakonczeniu",
)

# Brak roku obrotowego w księgach znaczy dla tej usługi brak wpisów, a nie błąd
_KOD_BRAK_OKRESU = "ksiegi.brak_okresu_obrotowego"
_POWOD_BEZ_FORMY = "Nie ma formy opodatkowania dla tych dni."


@dataclass(frozen=True, slots=True)
class _Czesc:
    # Część miesiąca: dni bez cech mają `ksiega` równe None
    okres: Okres
    ksiega: Ksiega | None


def kompletnosc(k: Kontekst, p: PokazKompletnosc) -> WynikKompletnosci:
    dzis = k.zegar.dzis()
    rok = p.miesiac.od.year
    poczatek, zaprzestanie = _granice_roku(k, rok, dzis)
    zakres = _zakres(rok, dzis, poczatek, zaprzestanie)
    wiersze: list[WierszKompletnosci] = []
    if zakres is not None:
        for miesiac in zakres.miesiace():
            wiersze.extend(_wiersze_miesiaca(k, dzis, miesiac))
    brakuje = sum(1 for w in wiersze if w.stan is StanMiesiaca.BRAK_WPISOW)
    niesprawdzone = sum(1 for w in wiersze if w.stan is StanMiesiaca.NIE_SPRAWDZONO)
    uwagi: list[str] = []
    if brakuje > 0:
        uwagi.append(f"Miesiące bez wpisów: {brakuje}. Sprawdź, czy niczego nie pominięto.")
    if niesprawdzone > 0:
        uwagi.append(f"Nie sprawdzono: {niesprawdzone}. Powód stoi w panelu.")
    return WynikKompletnosci(
        rok=rok,
        wiersze=tuple(wiersze),
        brakuje=brakuje,
        niesprawdzone=niesprawdzone,
        uwagi=tuple(uwagi),
    )


def nowa_firma(k: Kontekst) -> bool:
    dzis = k.zegar.dzis()
    poczatek = rdzen_usluga.poczatek_dzialalnosci(k)
    # Działalność jeszcze się nie zaczęła, więc nie ma w niej żadnego wpisu ani faktury
    if poczatek > dzis:
        return True
    okres = Okres(poczatek, dzis)
    for czesc in k.firma.podziel(okres):
        try:
            wpisy = _liczba_wpisow(k, czesc.cechy.ksiega, Okres(czesc.okno.od, _koniec(czesc.okno, okres)))
        except Odmowa as odmowa:
            if odmowa.kod == _KOD_BRAK_OKRESU:
                continue
            return False
        if wpisy > 0:
            return False
    try:
        return not (faktury_odczyt.sprzedaz_wystawiona(k, okres) or faktury_odczyt.zakupy(k, okres))
    except Odmowa:
        return False


def _granice_roku(k: Kontekst, rok: int, dzis: date) -> tuple[date, date | None]:
    # Kolejność ma znaczenie, bo zły rok może być zły na kilka sposobów, a odmowa pokazuje pierwszy
    if rok > dzis.year:
        raise Odmowa(
            "doradca.rok_przyszly",
            "Ten rok jeszcze się nie zaczął.",
            "Wybierz rok bieżący albo wcześniejszy.",
            pole="miesiac",
        )
    poczatek = rdzen_usluga.poczatek_dzialalnosci(k)
    if rok < poczatek.year:
        raise Odmowa(
            "doradca.rok_przed_poczatkiem",
            "Firma jeszcze wtedy nie działała.",
            f"Wybierz rok od {poczatek.year}.",
            pole="miesiac",
        )
    zaprzestanie = rdzen_usluga.dzien_zaprzestania(k)
    if zaprzestanie is not None and rok > zaprzestanie.year:
        raise Odmowa(
            "doradca.rok_po_zakonczeniu",
            "Działalność była już wtedy zakończona.",
            f"Wybierz rok do {zaprzestanie.year}.",
            pole="miesiac",
        )
    return poczatek, zaprzestanie


def _zakres(rok: int, dzis: date, poczatek: date, zaprzestanie: date | None) -> Okres | None:
    # Po końcu bieżącego miesiąca program nie ocenia miesięcy, które jeszcze nie przyszły
    od = max(date(rok, 1, 1), poczatek)
    do = min(date(rok, 12, 31), Okres.miesiac(dzis.year, dzis.month).do)
    if zaprzestanie is not None:
        do = min(do, zaprzestanie)
    if od > do:
        return None
    return Okres(od, do)


def _wiersze_miesiaca(k: Kontekst, dzis: date, miesiac: Okres) -> tuple[WierszKompletnosci, ...]:
    pelny = Okres.miesiac(miesiac.od.year, miesiac.od.month)
    wiersze: list[WierszKompletnosci] = []
    for indeks, czesc in enumerate(_czesci(k, miesiac)):
        stan, powod = _stan(k, dzis, czesc)
        wiersze.append(
            WierszKompletnosci(
                id=miesiac.od.month * 10 + indeks,
                miesiac=pelny,
                dni=f"{czesc.okres.od:%d.%m.%Y} do {czesc.okres.do:%d.%m.%Y}",
                ksiega=czesc.ksiega,
                stan=stan,
                powod=powod,
            )
        )
    return tuple(wiersze)


def _czesci(k: Kontekst, miesiac: Okres) -> tuple[_Czesc, ...]:
    czesci: list[_Czesc] = []
    kursor = miesiac.od
    for cechy_okresu in sorted(k.firma.podziel(miesiac), key=lambda c: c.okno.od):
        od = cechy_okresu.okno.od
        if od > kursor:
            # Dni bez cech między częściami tworzą własną część bez księgi
            czesci.append(_Czesc(Okres(kursor, dzien_przed(od)), None))
        do = _koniec(cechy_okresu.okno, miesiac)
        czesci.append(_Czesc(Okres(od, do), cechy_okresu.cechy.ksiega))
        kursor = dzien_po(do)
    if kursor <= miesiac.do:
        czesci.append(_Czesc(Okres(kursor, miesiac.do), None))
    return tuple(czesci)


def _stan(k: Kontekst, dzis: date, czesc: _Czesc) -> tuple[StanMiesiaca, str]:
    if czesc.ksiega is None:
        return StanMiesiaca.NIE_SPRAWDZONO, _POWOD_BEZ_FORMY
    try:
        wpisy = _liczba_wpisow(k, czesc.ksiega, czesc.okres)
    except Odmowa as odmowa:
        # Odmowę modułu księgi pokazuje wiersz z jej własnym komunikatem, a zera nie wpisuje
        return StanMiesiaca.NIE_SPRAWDZONO, odmowa.komunikat
    if wpisy > 0:
        return StanMiesiaca.SA_WPISY, ""
    if _zawieszona_cala(k, czesc.okres):
        return StanMiesiaca.ZAWIESZONY, ""
    # Miesiąc, którego dni jeszcze nie minęły, nie jest jeszcze pusty, więc nie zgłasza braku
    if dzis <= czesc.okres.do:
        return StanMiesiaca.TRWA, ""
    return StanMiesiaca.BRAK_WPISOW, ""


def _zawieszona_cala(k: Kontekst, okres: Okres) -> bool:
    # Okna sąsiednie łączą się, więc dzień objęty dwoma oknami też jest zawieszony
    kursor = okres.od
    for okno in sorted(rdzen_usluga.zawieszenia(k, okres), key=lambda o: o.od):
        if okno.od > kursor:
            return False
        if okno.do is None:
            return True
        kursor = max(kursor, dzien_po(okno.do))
        if kursor > okres.do:
            return True
    return False


def _liczba_wpisow(k: Kontekst, ksiega: Ksiega, okres: Okres) -> int:
    match ksiega:
        case Ksiega.KPIR:
            return kpir_usluga.liczba_wpisow(k, okres)
        case Ksiega.EWIDENCJA_RYCZALTU:
            return ryczalt_usluga.liczba_wpisow(k, okres)
        case Ksiega.KSIEGI_RACHUNKOWE:
            return ksiegi_usluga.liczba_wpisow(k, okres)
        case _ as nieznana:
            assert_never(nieznana)


def _koniec(okno: Okno, okres: Okres) -> date:
    # Okno bez końca, przycięte do okresu, kończy się na końcu okresu
    return okres.do if okno.do is None else okno.do
