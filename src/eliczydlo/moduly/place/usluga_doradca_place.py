"""Funkcje doradcy dla płac: koszt podwyżki, potrącenie z pensji i składki z powołania w roku. Bez zapisu do bazy."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_DOWN, Decimal

from eliczydlo.moduly.place.dane_doradca_place import (
    DaneKosztuPodwyzki,
    DanePotracenia,
    MiesiacePowolania,
    PowolanieRoczne,
)
from eliczydlo.moduly.place.dane_przychod import DaneKosztow
from eliczydlo.moduly.place.dane_umowa import Kup, RodzajUmowy
from eliczydlo.moduly.place.dane_zdrowotna import BezObnizenia, DaneSkladkiZdrowotnej
from eliczydlo.moduly.place.reguly_doradca_place import (
    WYBOR_KOSZT_PODWYZKI,
    WYBOR_POTRACENIA,
    WYBOR_POWOLANIE_KOSZTY_ROCZNE,
    WYBOR_POWOLANIE_ZDROWOTNA_ROCZNA,
)
from eliczydlo.moduly.place.reguly_przychod import WYBOR_KOSZTOW
from eliczydlo.moduly.place.reguly_zdrowotna import WYBOR_SKLADKI_ZDROWOTNEJ
from eliczydlo.moduly.zus.usluga_stopa import stopa_firmy
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie


def stopa_wypadkowa(k: Kontekst, dzien: date) -> Decimal:
    # Stopa płatnika z odczytu ZUS; brak stopy kończy się odmową z reguły stopy, nie tutaj.
    return stopa_firmy(k, dzien).kwota("stopa").wartosc


def koszt_podwyzki(k: Kontekst, stare: Decimal, nowe: Decimal, dzien: date) -> Obliczenie:
    dane = DaneKosztuPodwyzki(
        stare=stare,
        nowe=nowe,
        stopa_wypadkowa=stopa_wypadkowa(k, dzien),
        dni_miesiaca=calendar.monthrange(dzien.year, dzien.month)[1],
    )
    return policz(WYBOR_KOSZT_PODWYZKI, dane, cechy=k.firma.na_dzien(dzien), na_dzien=dzien, przepisy=k.przepisy)


def potracenie_z_pensji(
    k: Kontekst, netto: Decimal, minimalne_netto: Decimal, alimenty: bool, dzien: date,
) -> Obliczenie:
    dane = DanePotracenia(netto=netto, minimalne_netto=minimalne_netto, alimenty=alimenty)
    return policz(WYBOR_POTRACENIA, dane, cechy=k.firma.na_dzien(dzien), na_dzien=dzien, przepisy=k.przepisy)


def powolanie_roczne(k: Kontekst, kwota: Decimal, rok: int) -> PowolanieRoczne:
    # Jedenaście równych miesięcy obcięte do grosza, a dwunasty dostaje resztę, żeby suma roku była kwotą z umowy.
    rowna = (kwota / Decimal(12)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    zdrowotna: list[Obliczenie] = []
    koszty: list[Obliczenie] = []
    kup_w_roku = Decimal(0)
    for miesiac in range(1, 13):
        okres = Okres.miesiac(rok, miesiac)
        przychod = kwota - rowna * 11 if miesiac == 12 else rowna
        cechy = k.firma.na_dzien(okres.do)
        zdrowotna.append(
            policz(
                WYBOR_SKLADKI_ZDROWOTNEJ,
                DaneSkladkiZdrowotnej(
                    przychod=przychod,
                    skladki_ubezpieczonego=Decimal(0),
                    zaliczka=BezObnizenia.POWOLANIE,
                    potracono_wczesniej=Decimal(0),
                ),
                cechy=cechy,
                na_dzien=okres.do,
                przepisy=k.przepisy,
            )
        )
        koszt = policz(
            WYBOR_KOSZTOW,
            DaneKosztow(
                rodzaj=RodzajUmowy.POWOLANIE,
                kup=Kup.PODSTAWOWE,
                podwyzszone=False,
                przychod=przychod,
                przychod_zwolniony=Decimal(0),
                przychod_autorski=Decimal(0),
                skladki_ubezpieczonego=Decimal(0),
                wiele_stosunkow=False,
                kup_w_miesiacu=Decimal(0),
                kup_w_roku=kup_w_roku,
                kup_autorskie_w_roku=Decimal(0),
                zwolnione_etat_w_roku=Decimal(0),
            ),
            cechy=cechy,
            na_dzien=okres.do,
            przepisy=k.przepisy,
        )
        koszty.append(koszt)
        kup_w_roku += koszt.kwota("kup").wartosc
    koniec_roku = date(rok, 12, 31)
    cechy_roku = k.firma.na_dzien(koniec_roku)
    skladka = policz(
        WYBOR_POWOLANIE_ZDROWOTNA_ROCZNA,
        MiesiacePowolania(miesiace=tuple(zdrowotna)),
        cechy=cechy_roku,
        na_dzien=koniec_roku,
        przepisy=k.przepisy,
    )
    koszt_roku = policz(
        WYBOR_POWOLANIE_KOSZTY_ROCZNE,
        MiesiacePowolania(miesiace=tuple(koszty)),
        cechy=cechy_roku,
        na_dzien=koniec_roku,
        przepisy=k.przepisy,
    )
    return PowolanieRoczne(zdrowotna=skladka, koszty=koszt_roku)
