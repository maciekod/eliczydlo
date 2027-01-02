"""Zwolnienie lekarskie jednym zapisem: składa chorobę, listę, ewidencję i nieobecność z usług, które już zapisują.

Podgląd i zapis liczą to samo, a wiersze zasiłku i wynagrodzenia zapisuje `zapisz_chorobe`, bez własnej drogi zapisu.
Zapis idzie w jednej transakcji, więc odmowa w dowolnym kroku nie zostawia pustej listy.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from eliczydlo.moduly.place import baza_lista as baza
from eliczydlo.moduly.place.dane_ekwiwalent import ListaDlaZapisu
from eliczydlo.moduly.place.dane_lista import ZapiszEwidencje
from eliczydlo.moduly.place.dane_platnik import Wyplacajacy
from eliczydlo.moduly.place.dane_zwolnienie import PodgladZwolnienia, WynikZwolnienia, ZapiszZwolnienie
from eliczydlo.moduly.place.usluga_choroba import licz_chorobe
from eliczydlo.moduly.place.usluga_lista_robocza import lista_dla_zapisu, zaloz_liste
from eliczydlo.moduly.place.usluga_lista_wejscia import ustaw_nieobecnosci, zapisz_ewidencje
from eliczydlo.moduly.place.usluga_nieobecnosci import ZapiszChorobe, zapisz_chorobe
from eliczydlo.moduly.place.usluga_platnik import kto_wyplaca
from eliczydlo.moduly.place.usluga_umowy import umowa
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja

__all__ = ["podglad_zapisz_zwolnienie", "zapisz_zwolnienie"]


@dataclass(frozen=True, slots=True)
class _Przygotowane:
    """Wynik odczytów i odmów, bez zapisu. Zapis i podgląd biorą go z tej samej drogi."""

    miesiac: Okres
    osoba_id: int
    lista: ListaDlaZapisu
    wyplaca: Wyplacajacy
    obliczenia: tuple[Obliczenie, ...]


def podglad_zapisz_zwolnienie(k: Kontekst, p: ZapiszZwolnienie) -> PodgladZwolnienia:
    return _podglad(_przygotuj(k, p))


def zapisz_zwolnienie(k: Kontekst, p: ZapiszZwolnienie) -> WynikZwolnienia:
    with transakcja(k.conn):
        w = _przygotuj(k, p)
        lista_id = _lista_do_zapisu(k, w)
        wynik = zapisz_chorobe(
            k, ZapiszChorobe(polecenie=p.choroba, wyplacajacy=p.wyplacajacy, lista_id=lista_id)
        )
        zapisz_ewidencje(
            k,
            ZapiszEwidencje(
                lista_id=lista_id,
                umowa_id=p.choroba.umowa_id,
                godziny_przepracowane=p.godziny_przepracowane,
                godziny_wymiaru=p.godziny_wymiaru,
                dni_przepracowane=p.dni_przepracowane,
                dni_wymiaru=p.dni_wymiaru,
            ),
        )
        ustaw_nieobecnosci(k, lista_id, True)
    return WynikZwolnienia(
        lista_id=lista_id,
        nowa_lista=w.lista.nowa,
        nieobecnosci=wynik.wiersze,
        wynagrodzenia_331=wynik.wynagrodzenia_331,
    )


def _przygotuj(k: Kontekst, p: ZapiszZwolnienie) -> _Przygotowane:
    # Najpierw czyste sprawdzenia, potem liczenie i płatnik, a listę wybiera się dopiero po nich.
    # Dzięki temu odmowa nie zostawia listy, która by powstała tylko po to, żeby ją cofnąć.
    miesiac = _miesiac(p.choroba.okres)
    _sprawdz_liczby(p)
    osoba_id = umowa(k, p.choroba.umowa_id, p.choroba.okres.od).osoba_id
    obliczenia = licz_chorobe(k, p.choroba)
    wyplaca = Wyplacajacy(
        str(kto_wyplaca(k, p.choroba.umowa_id, p.choroba.okres.od, p.wyplacajacy).ustalenie("wyplaca").wartosc)
    )
    lista = lista_dla_zapisu(k, osoba_id, miesiac, p.lista_id, p.data_wyplaty)
    if lista.lista_id is not None and _osoba_na_liscie(k, lista.lista_id, osoba_id):
        raise Odmowa(
            "place.osoba_juz_na_liscie",
            "Osoba ma już pozycję na tej liście.",
            "Usuń tę osobę z listy i zapisz zwolnienie jeszcze raz.",
            pole="choroba.umowa_id",
        )
    return _Przygotowane(miesiac=miesiac, osoba_id=osoba_id, lista=lista, wyplaca=wyplaca, obliczenia=obliczenia)


def _miesiac(okres: Okres) -> Okres:
    # Jeden miesiąc daje jedną listę. Dłuższą niezdolność zapisuje się osobno za każdy miesiąc.
    miesiac = Okres.miesiac(okres.od.year, okres.od.month)
    if okres.do > miesiac.do:
        raise Odmowa(
            "place.okres_poza_miesiacem",
            "Okres musi mieścić się w jednym miesiącu.",
            "Podziel okres.",
            pole="okres",
        )
    return miesiac


def _sprawdz_liczby(p: ZapiszZwolnienie) -> None:
    liczby = (
        ("godziny_przepracowane", p.godziny_przepracowane),
        ("godziny_wymiaru", p.godziny_wymiaru),
        ("dni_przepracowane", Decimal(p.dni_przepracowane)),
        ("dni_wymiaru", Decimal(p.dni_wymiaru)),
    )
    for nazwa, wartosc in liczby:
        if wartosc < 0:
            raise Odmowa(
                "place.godziny_ujemne",
                "Godziny i dni pracy nie mogą być ujemne.",
                "Popraw czas pracy.",
                pole=nazwa,
            )


def _osoba_na_liscie(k: Kontekst, lista_id: int, osoba_id: int) -> bool:
    return any(pozycja["osoba_id"] == osoba_id for pozycja in baza.wiersze(k.conn, baza.POZYCJA, "lista_plac_id", lista_id))


def _lista_do_zapisu(k: Kontekst, w: _Przygotowane) -> int:
    if w.lista.lista_id is not None:
        return w.lista.lista_id
    return zaloz_liste(k, w.lista, w.miesiac)


def _podglad(w: _Przygotowane) -> PodgladZwolnienia:
    # Na liście jest tylko zasiłek płatnika. Zasiłek z ZUS nie ma kwoty na liście, więc zostaje zero.
    platnik = w.wyplaca is Wyplacajacy.PLATNIK
    wynagrodzenie = _suma(w.obliczenia, "wynagrodzenie_chorobowe", "dni_wynagrodzenia")
    zasilek = _suma(w.obliczenia, "zasilek_chorobowy", "dni_zasilku") if platnik else Decimal(0)
    return PodgladZwolnienia(
        lista_id=w.lista.lista_id,
        nowa_lista=w.lista.nowa,
        data_wyplaty=w.lista.data_wyplaty,
        wynagrodzenie=wynagrodzenie,
        zasilek=zasilek,
        wyplaca=w.wyplaca,
        uwagi=(),
    )


def _suma(obliczenia: tuple[Obliczenie, ...], kwota: str, dni: str) -> Decimal:
    return sum((o.kwota(kwota).wartosc for o in obliczenia if _dni(o, dni) > 0), Decimal(0))


def _dni(o: Obliczenie, klucz: str) -> int:
    return int(o.kwota(klucz).wartosc)
