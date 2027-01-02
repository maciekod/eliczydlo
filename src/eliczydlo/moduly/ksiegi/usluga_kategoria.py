"""Kategoria jednostki i dane sprawozdania: odczyt z programu i zapisy danych użytkownika. Reguły są w reguly_kategoria."""

from __future__ import annotations

from eliczydlo.moduly.ksiegi import baza_kategoria, usluga_okres, usluga_uklad
from eliczydlo.moduly.ksiegi.dane_kategoria import (
    DaneKategorii,
    DaneSprawozdania,
    PodpisSprawozdania,
    StatusPoprzedni,
    WielkosciPoprzednie,
    ZapiszPoprzedniRok,
    ZapiszZatrudnienie,
)
from eliczydlo.moduly.ksiegi.dane_okres import OkresObrotowy
from eliczydlo.moduly.ksiegi.reguly_kategoria import KODY_ODMOW as KODY_REGUL
from eliczydlo.moduly.ksiegi.reguly_kategoria import WYBOR_KATEGORIA
from eliczydlo.moduly.ksiegi.usluga_okres import wymagaj_ksiag
from eliczydlo.silnik import dziennik
from eliczydlo.silnik.baza.chwila import chwila_utc
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import na_grosze
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import dzien_przed
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja

KODY_ODMOW: tuple[str, ...] = (*KODY_REGUL, "ksiegi.brak_zatrudnienia", "ksiegi.wielkosci_razem")

_TABELA = "sprawozdanie_dane"


def sprawozdanie_dane(k: Kontekst, okres_obrotowy_id: int) -> DaneSprawozdania | None:
    usluga_okres.okres_obrotowy(k, okres_obrotowy_id)
    return baza_kategoria.odczytaj(k.conn, okres_obrotowy_id)


def _poprzedni_okres(k: Kontekst, okres: OkresObrotowy) -> OkresObrotowy | None:
    dzien = dzien_przed(okres.okres.od)
    return next((o for o in usluga_okres.okresy_obrotowe(k) if o.okres.do == dzien), None)


def _wielkosci_poprzednie(
    k: Kontekst, okres: OkresObrotowy, dane: DaneSprawozdania | None
) -> WielkosciPoprzednie | None:
    # Wpisane ręcznie mają pierwszeństwo, bo dotyczą też roku, którego nie ma w programie.
    if dane is not None and dane.wielkosci_poprzednie is not None:
        return dane.wielkosci_poprzednie
    poprzedni = _poprzedni_okres(k, okres)
    if poprzedni is None:
        return None
    dane_poprzedniego = baza_kategoria.odczytaj(k.conn, poprzedni.id)
    if dane_poprzedniego is None or dane_poprzedniego.zatrudnienie is None:
        return None
    zatrudnienie = dane_poprzedniego.zatrudnienie.srednioroczne
    bilans = usluga_uklad.wielkosci_bilansowe(k, poprzedni.id)
    return WielkosciPoprzednie(
        aktywa=bilans.suma_aktywow, przychody=bilans.przychody_netto, zatrudnienie=zatrudnienie
    )


def _dane(k: Kontekst, okres_obrotowy_id: int) -> DaneKategorii:
    okres = usluga_okres.okres_obrotowy(k, okres_obrotowy_id)
    dane = baza_kategoria.odczytaj(k.conn, okres_obrotowy_id)
    if dane is None or dane.zatrudnienie is None:
        raise Odmowa(
            "ksiegi.brak_zatrudnienia",
            f"Nie podano średniorocznego zatrudnienia za rok {okres.nazwa}.",
            "Wpisz zatrudnienie w przeliczeniu na pełne etaty.",
        )
    zatrudnienie = dane.zatrudnienie.srednioroczne
    bilans = usluga_uklad.wielkosci_bilansowe(k, okres_obrotowy_id)
    poprzednie = _wielkosci_poprzednie(k, okres, dane)
    return DaneKategorii(
        okres=okres.okres,
        poczatek=usluga_okres.poczatek_okresu(k, okres_obrotowy_id),
        aktywa=bilans.suma_aktywow,
        przychody=bilans.przychody_netto,
        zatrudnienie=zatrudnienie,
        aktywa_poprzednie=None if poprzednie is None else poprzednie.aktywa,
        przychody_poprzednie=None if poprzednie is None else poprzednie.przychody,
        zatrudnienie_poprzednie=None if poprzednie is None else poprzednie.zatrudnienie,
        status_poprzedni=None if dane.poprzedni_rok is None else dane.poprzedni_rok.status,
    )


def kategoria_jednostki(k: Kontekst, okres_obrotowy_id: int) -> Obliczenie:
    dane = _dane(k, okres_obrotowy_id)
    cechy = k.firma.na_dzien(dane.okres.do)
    return policz(WYBOR_KATEGORIA, dane, cechy=cechy, na_dzien=dane.okres.do, przepisy=k.przepisy)


def zapisz_zatrudnienie(k: Kontekst, p: ZapiszZatrudnienie) -> ZapiszZatrudnienie:
    with transakcja(k.conn):
        okres = usluga_okres.okres_obrotowy(k, p.okres_obrotowy_id)
        wymagaj_ksiag(k, okres.okres.do)
        przed = baza_kategoria.odczytaj(k.conn, okres.id)
        baza_kategoria.zapisz_zatrudnienie(k.conn, okres.id, p.srednioroczne, p.osoba, p.dzien, _teraz(k))
        dziennik.zapisz(k, "ksiegi.zatrudnienie_zapisz", _TABELA, okres.id, przed, p)
    return p


def _wielkosci_razem(p: ZapiszPoprzedniRok) -> tuple[int, int, str] | None:
    # Trzy wielkości podaje się razem albo wcale. Częściowa trójka to odmowa przy pierwszym brakującym polu.
    pola = (("aktywa", p.aktywa), ("przychody", p.przychody), ("zatrudnienie", p.zatrudnienie))
    if all(wartosc is None for _, wartosc in pola):
        return None
    if p.aktywa is None or p.przychody is None or p.zatrudnienie is None:
        pole = next(nazwa for nazwa, wartosc in pola if wartosc is None)
        raise Odmowa(
            "ksiegi.wielkosci_razem",
            "Trzy wielkości poprzedniego roku podaje się razem.",
            "Uzupełnij brakującą.",
            pole=pole,
        )
    return na_grosze(p.aktywa), na_grosze(p.przychody), str(p.zatrudnienie)


def zapisz_poprzedni_rok(k: Kontekst, p: ZapiszPoprzedniRok) -> ZapiszPoprzedniRok:
    if p.status is StatusPoprzedni.INNA:
        raise Odmowa(
            "ksiegi.status_niejednoznaczny",
            "Przeniesiona kategoria poprzedniego roku nie mówi, czy jednostka była duża.",
            "Wybierz dokładną kategorię.",
            pole="status",
        )
    wielkosci = _wielkosci_razem(p)
    with transakcja(k.conn):
        okres = usluga_okres.okres_obrotowy(k, p.okres_obrotowy_id)
        wymagaj_ksiag(k, okres.okres.do)
        przed = baza_kategoria.odczytaj(k.conn, okres.id)
        baza_kategoria.zapisz_poprzedni(k.conn, okres.id, p.status, p.osoba, p.dzien, wielkosci, _teraz(k))
        dziennik.zapisz(k, "ksiegi.poprzedni_rok_zapisz", _TABELA, okres.id, przed, p)
    return p


def zapisz_podpis_w_transakcji(k: Kontekst, okres_obrotowy_id: int, podpis: PodpisSprawozdania) -> None:
    # Wywołujący otwiera transakcję, bo podpis zapisuje się razem z resztą sprawozdania.
    okres = usluga_okres.okres_obrotowy(k, okres_obrotowy_id)
    wymagaj_ksiag(k, okres.okres.do)
    przed = baza_kategoria.odczytaj(k.conn, okres.id)
    baza_kategoria.zapisz_podpis(k.conn, okres.id, podpis, _teraz(k))
    dziennik.zapisz(k, "ksiegi.podpis_zapisz", _TABELA, okres.id, przed, podpis)


def _teraz(k: Kontekst) -> str:
    return chwila_utc(k.zegar.teraz())
