"""Operacje kategorii jednostki: karta kategorii i zapisy zatrudnienia oraz poprzedniego roku. Żadnych reguł, SQL ani sieci."""

from __future__ import annotations

from typing import Never

from eliczydlo.moduly.ksiegi import usluga
from eliczydlo.moduly.ksiegi.dane_kategoria import PokazKategorie, StatusPoprzedni, ZapiszPoprzedniRok, ZapiszZatrudnienie
from eliczydlo.operacje.deklaracja import Menu, Nazwy, Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.slad import Obliczenie

_NAZWY_STATUSU: Nazwy = (
    (StatusPoprzedni.MIKRO, "Mikro"),
    (StatusPoprzedni.MALA, "Mała"),
    (StatusPoprzedni.SREDNIA, "Średnia"),
    (StatusPoprzedni.DUZA, "Duża"),
    (StatusPoprzedni.POZOSTALA, "Pozostała"),
    # Formularz tej wartości nie przyjmuje, usługa odrzuca ją z kodem niejednoznacznego statusu.
    (StatusPoprzedni.INNA, "Przeniesiona bez dokładnej kategorii"),
)


def _zdanie_kategorii(obliczenie: Obliczenie) -> str:
    return f"Kategoria jednostki: {obliczenie.ustalenie('kategoria').wartosc}."


def _zdanie_zatrudnienia(p: ZapiszZatrudnienie) -> str:
    return f"Zapisano zatrudnienie: {p.srednioroczne} etatów."


def _zdanie_poprzedniego(p: ZapiszPoprzedniRok) -> str:
    return f"Zapisano kategorię poprzedniego roku: {p.status.name}."


type OperacjaKategorii = (
    Operacja[PokazKategorie, Obliczenie, Never, Never]
    | Operacja[ZapiszZatrudnienie, ZapiszZatrudnienie, Never, Never]
    | Operacja[ZapiszPoprzedniRok, ZapiszPoprzedniRok, Never, Never]
)

OPERACJE: tuple[OperacjaKategorii, ...] = (
    Operacja(
        klucz="ksiegi.kategoria",
        nazwa="Kategoria jednostki",
        opis="Kategoria według progów mikro, małej, średniej i dużej jednostki, z rokiem poprzednim",
        skutek=Skutek.ODCZYT,
        polecenie=PokazKategorie,
        wykonaj=usluga.kategoria_jednostki,
        pola=(PoleWejscia(nazwa="okres_obrotowy_id", etykieta="Rok obrotowy"),),
        wynik=WynikKarta(zdanie=_zdanie_kategorii),
        menu=Menu("Księgi", 40),
    ),
    Operacja(
        klucz="ksiegi.zatrudnienie_zapisz",
        nazwa="Średnioroczne zatrudnienie",
        opis="Zatrudnienie roku obrotowego w przeliczeniu na pełne etaty, potrzebne do kategorii jednostki",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszZatrudnienie,
        wykonaj=usluga.zapisz_zatrudnienie,
        pola=(
            PoleWejscia(nazwa="okres_obrotowy_id", etykieta="Rok obrotowy"),
            PoleWejscia(nazwa="srednioroczne", etykieta="Średnioroczne zatrudnienie w etatach"),
            PoleWejscia(nazwa="osoba", etykieta="Osoba odpowiedzialna"),
            PoleWejscia(nazwa="dzien", etykieta="Dzień wpisu"),
        ),
        wynik=WynikKarta(zdanie=_zdanie_zatrudnienia),
        cofniecie="Cofnięcie to ponowny zapis poprzedniej wartości.",
    ),
    Operacja(
        klucz="ksiegi.poprzedni_rok_zapisz",
        nazwa="Kategoria i wielkości poprzedniego roku",
        opis="Kategoria poprzedniego roku oraz suma aktywów, przychody i zatrudnienie z tamtego roku, wszystkie razem",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszPoprzedniRok,
        wykonaj=usluga.zapisz_poprzedni_rok,
        pola=(
            PoleWejscia(nazwa="okres_obrotowy_id", etykieta="Rok obrotowy"),
            PoleWejscia(nazwa="status", etykieta="Kategoria w poprzednim roku", nazwy=_NAZWY_STATUSU),
            PoleWejscia(nazwa="osoba", etykieta="Osoba odpowiedzialna"),
            PoleWejscia(nazwa="dzien", etykieta="Dzień wpisu"),
            PoleWejscia(nazwa="aktywa", etykieta="Suma aktywów poprzedniego roku", nieobowiazkowe=True),
            PoleWejscia(nazwa="przychody", etykieta="Przychody netto poprzedniego roku", nieobowiazkowe=True),
            PoleWejscia(nazwa="zatrudnienie", etykieta="Zatrudnienie poprzedniego roku w etatach", nieobowiazkowe=True),
        ),
        wynik=WynikKarta(zdanie=_zdanie_poprzedniego),
        cofniecie="Cofnięcie to ponowny zapis poprzednich wartości.",
    ),
)
