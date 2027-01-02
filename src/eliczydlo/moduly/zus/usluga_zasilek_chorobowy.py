"""Usługa zasiłku chorobowego właściciela: zbiera dane z ubezpieczeń i składek, odmawia, gdy czegoś brakuje, i liczy regułą.

Niczego nie zapisuje.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from eliczydlo.moduly.zus import usluga_niezdolnosc, usluga_spoleczne, usluga_tytul
from eliczydlo.moduly.zus.dane_spoleczne import SkladkiMiesiaca
from eliczydlo.moduly.zus.dane_zasilek_chorobowy import DaneZasilkuWlasciciela, MiesiacZasilku, OdpowiedziZasilku
from eliczydlo.moduly.zus.reguly_zasilek_chorobowy import (
    KOD_BEZ_CHOROBOWEGO,
    KOD_BRAK_PODSTAWY,
    KOD_POZA_UBEZPIECZENIEM,
    PELNYCH_MIESIECY,
    WYBOR_ZASILKU_CHOROBOWEGO,
)
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie

# Dłużej niż 12 pełnych miesięcy, żeby nieprzerwane chorobowe było widać co najmniej tyle wstecz.
_WSTECZ_DNI = 400


def zasilek_chorobowy_wlasciciela(
    k: Kontekst, osoba_id: int, od: date, do: date, odpowiedzi: OdpowiedziZasilku,
) -> Obliczenie:
    dane = _zbierz(k, osoba_id, od, do, odpowiedzi)
    return policz(WYBOR_ZASILKU_CHOROBOWEGO, dane, cechy=k.firma.na_dzien(od), na_dzien=od, przepisy=k.przepisy)


def _zbierz(k: Kontekst, osoba_id: int, od: date, do: date, odpowiedzi: OdpowiedziZasilku) -> DaneZasilkuWlasciciela:
    chorobowe_od = _chorobowe_od(k, osoba_id, od, do)
    pelne = _pelne_miesiace_przed(chorobowe_od, od)
    skladki = _skladki(k, osoba_id, od, pelne)
    miesiace = tuple(_miesiac(k, osoba_id, skladki[m.od]) for m in pelne)
    najnizsza = _miesiac(k, osoba_id, skladki[date(od.year, od.month, 1)]).najnizsza_podstawa
    return DaneZasilkuWlasciciela(
        od=od,
        do=do,
        chorobowe_od=chorobowe_od,
        miesiace=miesiace,
        najnizsza_miesiaca_prawa=najnizsza,
        zawsze_od_pelnej=_zawsze_od_pelnej(k, od, miesiace),
        odpowiedzi=odpowiedzi,
    )


def _chorobowe_od(k: Kontekst, osoba_id: int, od: date, do: date) -> date:
    # Sklejamy okna chorobowego, które stykają się co najmniej dniem, bo przerwa dzieli ciąg ubezpieczenia.
    okresy = sorted(
        (
            w.okres
            for w in usluga_tytul.podleganie(k, osoba_id, Okres(od - timedelta(days=_WSTECZ_DNI), max(od, do)))
            if w.chorobowe
        ),
        key=lambda o: o.od,
    )
    ciagi: list[Okres] = []
    for okres in okresy:
        if ciagi and okres.od <= ciagi[-1].do + timedelta(days=1):
            ciagi[-1] = Okres(ciagi[-1].od, max(ciagi[-1].do, okres.do))
        else:
            ciagi.append(okres)
    ciag = next((c for c in ciagi if c.od <= od <= c.do), None)
    if ciag is None:
        raise Odmowa(
            KOD_BEZ_CHOROBOWEGO,
            "W tym dniu ta osoba nie ma ubezpieczenia chorobowego.",
            "Sprawdź zgłoszenie do ubezpieczeń.",
            pole="od",
        )
    if ciag.do < do:
        raise Odmowa(
            KOD_POZA_UBEZPIECZENIEM,
            "Ubezpieczenie chorobowe kończy się przed końcem tego okresu.",
            "Podaj koniec nie późniejszy niż koniec ubezpieczenia.",
            pole="do",
        )
    return ciag.od


def _pelne_miesiace_przed(chorobowe_od: date, od: date) -> tuple[Okres, ...]:
    # Wstecz od miesiąca dnia od, tylko miesiące w całości po początku chorobowego.
    wynik: list[Okres] = []
    poczatek = date(od.year, od.month, 1)
    for _ in range(PELNYCH_MIESIECY):
        poczatek = _poprzedni_miesiac(poczatek)
        if poczatek < chorobowe_od:
            break
        wynik.append(Okres(poczatek, _koniec_miesiaca(poczatek)))
    return tuple(reversed(wynik))


def _skladki(k: Kontekst, osoba_id: int, od: date, pelne: tuple[Okres, ...]) -> dict[date, SkladkiMiesiaca]:
    # Jeden przebieg obejmuje miesiące przed niezdolnością i miesiąc dnia od, bo składka tego miesiąca daje najniższą podstawę.
    poczatek = pelne[0].od if pelne else date(od.year, od.month, 1)
    okres = Okres(poczatek, _koniec_miesiaca(date(od.year, od.month, 1)))
    return {s.miesiac.od: s for s in usluga_spoleczne.skladki_spoleczne_okresu(k, osoba_id, okres)}


def _miesiac(k: Kontekst, osoba_id: int, s: SkladkiMiesiaca) -> MiesiacZasilku:
    if s.reczna is not None or s.obliczenie is None:
        raise Odmowa(
            KOD_BRAK_PODSTAWY,
            f"Za {s.miesiac.od:%m.%Y} nie jest znana podstawa składki chorobowej.",
            "Kwotę ustali ZUS.",
            pole="od",
        )
    return MiesiacZasilku(
        miesiac=s.miesiac,
        podstawa_chorobowa=s.obliczenie.kwota("podstawa_chorobowa").wartosc,
        najnizsza_podstawa=s.obliczenie.kwota("najnizsza_podstawa").wartosc,
        dni_niezdolnosci=usluga_niezdolnosc.dni_niezdolnosci(k, osoba_id, s.miesiac),
    )


def _zawsze_od_pelnej(k: Kontekst, od: date, miesiace: tuple[MiesiacZasilku, ...]) -> bool:
    if not miesiace:
        return False
    progu = k.przepisy.wartosc("rdzen.prognozowane_wynagrodzenie", od).wartosc * k.przepisy.wartosc(
        "zus.pelna_podstawa_udzial", od,
    ).wartosc
    return all(m.podstawa_chorobowa >= progu for m in miesiace)


def _poprzedni_miesiac(dzien: date) -> date:
    if dzien.month == 1:
        return date(dzien.year - 1, 12, 1)
    return date(dzien.year, dzien.month - 1, 1)


def _koniec_miesiaca(dzien: date) -> date:
    return date(dzien.year, dzien.month, calendar.monthrange(dzien.year, dzien.month)[1])
