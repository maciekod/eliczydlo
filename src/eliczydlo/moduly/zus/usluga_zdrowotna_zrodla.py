"""Dane roku osoby do składki zdrowotnej: zwolnienie miesiąca z art. 82 ust. 8 do 9b.

Czyta świadczenie, stopień niepełnosprawności, zasiłek i etat z zapisanych wartości i niczego nie zapisuje.
Przychód z działalności podaje wywołujący, bo on wie, czy liczy ryczałt, skalę czy podatek liniowy.
Miesiące dochodu i przychody ryczałtu tego pliku jeszcze nie mają, patrz raport kroku N07-3-10.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.place import usluga_osoba
from eliczydlo.moduly.place.dane_osoba import RodzajStatusu
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.moduly.zus import usluga_kartoteka, usluga_zasilek
from eliczydlo.moduly.zus.dane_zdrowotna import (
    RODZAJ_WPISOW,
    DaneZwolnienia,
    KodKwoty,
    StopienNiepelnosprawnosci,
)
from eliczydlo.moduly.zus.reguly_zdrowotna import ZDROWOTNA_ZWOLNIENIE, ZDROWOTNA_ZWOLNIENIE_KWOTOWE
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie

# Wartości orzeczenia z `place` na stopnie zwolnienia. Stopień lekki nie daje zwolnienia z ust. 9, więc mapa go ma.
_STOPNIE: dict[str, StopienNiepelnosprawnosci] = {
    "lekki": StopienNiepelnosprawnosci.LEKKI,
    "umiarkowany": StopienNiepelnosprawnosci.UMIARKOWANY,
    "znaczny": StopienNiepelnosprawnosci.ZNACZNY,
}


def _pokrywa(od: date, do: date | None, miesiac: Okres) -> bool:
    # Okno działa w miesiącu, gdy obejmuje każdy dzień miesiąca. Przerwa w jednym dniu tego nie spełnia.
    return od <= miesiac.od and (do is None or do >= miesiac.do)


def _swiadczenie(k: Kontekst, osoba_id: int, miesiac: Okres) -> Decimal | None:
    statusy = [
        s
        for s in usluga_osoba.statusy_osoby(k, osoba_id, miesiac)
        if s.rodzaj is RodzajStatusu.EMERYTURA_RENTA and _pokrywa(s.od, s.do, miesiac)
    ]
    if not statusy or statusy[0].wartosc == "0":
        return None
    kwota = usluga_zapisy.kwota_wpisana(k, RODZAJ_WPISOW, KodKwoty.SWIADCZENIE.name.lower(), miesiac, osoba_id)
    if kwota is None:
        raise Odmowa(
            "zus.zdrowotna_brak_swiadczenia",
            f"Zapisano emeryturę lub rentę, ale nie ma jej kwoty za {miesiac.od:%m.%Y}.",
            "Wpisz kwotę świadczenia.",
            pole="osoba_id",
        )
    return kwota


def _stopien(k: Kontekst, osoba_id: int, miesiac: Okres) -> StopienNiepelnosprawnosci:
    for s in usluga_osoba.statusy_osoby(k, osoba_id, miesiac):
        if s.rodzaj is RodzajStatusu.NIEPELNOSPRAWNOSC_ORZECZENIE and _pokrywa(s.od, s.do, miesiac):
            if s.wartosc not in _STOPNIE:
                raise ValueError(f"Stopień orzeczenia {s.wartosc} nie jest w wykazie to błąd programu.")
            return _STOPNIE[s.wartosc]
    return StopienNiepelnosprawnosci.BRAK


def _zasilek(k: Kontekst, osoba_id: int, miesiac: Okres) -> Decimal | None:
    for zasilek in usluga_zasilek.zasilek_macierzynski(k, osoba_id, miesiac):
        if _pokrywa(zasilek.od, zasilek.do, miesiac):
            return zasilek.kwota_miesieczna
    return None


def zwolnienie_miesiaca(
    k: Kontekst, osoba_id: int, miesiac: Okres, przychod: Decimal | None, *, kwotowe: bool
) -> Obliczenie:
    # Zwolnienie kwotowe ocenia tylko zasiłek, więc świadczenie i etat czyta się dopiero dla pełnej oceny.
    dane = DaneZwolnienia(
        miesiac=miesiac,
        swiadczenie=None if kwotowe else _swiadczenie(k, osoba_id, miesiac),
        stopien=StopienNiepelnosprawnosci.BRAK if kwotowe else _stopien(k, osoba_id, miesiac),
        zasilek=_zasilek(k, osoba_id, miesiac),
        podstawa_etatu=None if kwotowe else usluga_kartoteka.podstawa_etatu(k, osoba_id, miesiac),
        przychod=przychod,
    )
    wybor = ZDROWOTNA_ZWOLNIENIE_KWOTOWE if kwotowe else ZDROWOTNA_ZWOLNIENIE
    return policz(wybor, dane, cechy=k.firma.na_dzien(miesiac.do), na_dzien=miesiac.do, przepisy=k.przepisy)
