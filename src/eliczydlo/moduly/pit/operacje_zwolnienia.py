"""Operacje prawa do zwolnienia przychodów: zapis tytułów i kwoty u płatników, cofnięcie tytułu i odczyt roku."""

from __future__ import annotations

from datetime import date
from typing import Never

from eliczydlo.moduly.pit import usluga_zwolnienia
from eliczydlo.moduly.pit.dane_zwolnienia import (
    CofnijTytul,
    PokazZwolnienieRoku,
    PytanieZwolnienia,
    Plec,
    TytulZwolnienia,
    ZapiszPlatnikow,
    ZapiszPowrot,
    ZapiszRodzine,
    ZapiszSenior,
)
from eliczydlo.moduly.pit.reguly_zwolnienia import ZWOLNIENIE_PRZYCHODOW
from eliczydlo.operacje.deklaracja import Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.firma import Opodatkowanie
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import Jednostka, wartosc_tekst
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Dostepnosc, Gdy, Stan

# Wspólnika wybiera się tylko w spółce cywilnej, bo tylko tam podatek płaci wspólnik.
_GDY_WSPOLNIK = Gdy(opodatkowanie=(Opodatkowanie.U_WSPOLNIKOW,))
_COFNIECIE_PRAWA = "Cofnij prawo na ekranie zwolnień."
_NAZWY_PLCI = ((Plec.KOBIETA, "Kobieta"), (Plec.MEZCZYZNA, "Mężczyzna"))
_NAZWY_TYTULU = (
    (TytulZwolnienia.POWROT, "Zwolnienie po powrocie"),
    (TytulZwolnienia.RODZINA, "Zwolnienie rodziny wielodzietnej"),
    (TytulZwolnienia.SENIOR, "Zwolnienie seniora"),
    (TytulZwolnienia.PLATNICY, "Kwota zwolniona u płatników"),
)


def dostepnosc_zwolnienia(k: Kontekst, dzien: date) -> Dostepnosc:
    cechy = k.firma.na_dzien(dzien)
    if cechy.opodatkowanie is Opodatkowanie.U_WSPOLNIKOW:
        # Spółka cywilna liczy przez wspólnika, którego operacja wskazuje, więc sama spółka nie jest brakiem.
        return Dostepnosc(Stan.LICZY, None)
    return ZWOLNIENIE_PRZYCHODOW.dostepnosc(cechy, dzien)


def _zdanie(o: Obliczenie) -> str:
    if o.ustalenie("prawo").wartosc is not True:
        return "Zwolnienie nie przysługuje."
    zwolniono = wartosc_tekst(o.kwota("zwolnione_dzialalnosc").wartosc, Jednostka.ZL)
    pozostalo = wartosc_tekst(o.kwota("limit_pozostaly").wartosc, Jednostka.ZL)
    return f"Zwolnienie przysługuje: zwolniono {zwolniono}, limit pozostały {pozostalo}."


_WYNIK = WynikKarta(zdanie=_zdanie)


def _zdanie_prawa(o: Obliczenie) -> str:
    if o.ustalenie("prawo").wartosc is True:
        return "Prawo do zwolnienia przysługuje."
    return "Prawo do zwolnienia nie przysługuje."


# Zapis pokazuje tylko prawo, bo pozostałych danych roku jeszcze może nie być.
_WYNIK_PRAWA = WynikKarta(zdanie=_zdanie_prawa)


def _zdanie_platnikow(o: Obliczenie) -> str:
    # Za rok zakończony liczy się suma z PIT-11, więc kwota wpisana tutaj tylko do roku, który trwa.
    return f"{_zdanie_prawa(o)} Za rok zakończony liczy się kwota z PIT-11."


_WYNIK_PLATNIKOW = WynikKarta(zdanie=_zdanie_platnikow)


def _dzien_roku(rok: int) -> date:
    # Zwolnienie dotyczy całego roku, więc operacja liczy się na jego ostatni dzień.
    return date(rok, 12, 31)


def _dzien_powrotu(p: ZapiszPowrot) -> date:
    return _dzien_roku(p.rok)


def _dzien_rodziny(p: ZapiszRodzine) -> date:
    return _dzien_roku(p.rok)


def _dzien_seniora(p: ZapiszSenior) -> date:
    return _dzien_roku(p.rok)


def _dzien_platnikow(p: ZapiszPlatnikow) -> date:
    return _dzien_roku(p.rok)


def _dzien_cofniecia(p: CofnijTytul) -> date:
    return _dzien_roku(p.rok)


def _dzien_odczytu(p: PokazZwolnienieRoku) -> date:
    return _dzien_roku(p.rok)


def _pokaz(k: Kontekst, p: PokazZwolnienieRoku) -> Obliczenie:
    return usluga_zwolnienia.zwolnienie_roku(k, PytanieZwolnienia(p.rok, _dzien_roku(p.rok), p.wspolnik_id))


type OperacjaPrawaZwolnienia = (
    Operacja[ZapiszPowrot, Obliczenie, Never, Never]
    | Operacja[ZapiszRodzine, Obliczenie, Never, Never]
    | Operacja[ZapiszSenior, Obliczenie, Never, Never]
    | Operacja[ZapiszPlatnikow, Obliczenie, Never, Never]
    | Operacja[CofnijTytul, Obliczenie, Never, Never]
    | Operacja[PokazZwolnienieRoku, Obliczenie, Never, Never]
)

OPERACJE_PRAWA_ZWOLNIENIA: tuple[OperacjaPrawaZwolnienia, ...] = (
    Operacja(
        klucz="pit.zwolnienie_powrot",
        nazwa="Zwolnienie po powrocie",
        opis="Zapisuje tytuł zwolnienia po powrocie do Polski i liczy zwolnienie za rok.",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszPowrot,
        wykonaj=usluga_zwolnienia.zapisz_powrot,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
            PoleWejscia(nazwa="rok_przeniesienia", etykieta="Rok przeniesienia miejsca zamieszkania"),
            PoleWejscia(nazwa="od_nastepnego_roku", etykieta="Cztery lata liczą się od roku następnego"),
            PoleWejscia(nazwa="warunki", etykieta="Czy spełnione są warunki zwolnienia po powrocie"),
        ),
        wynik=_WYNIK_PRAWA,
        cofniecie=_COFNIECIE_PRAWA,
        dzien=_dzien_powrotu,
        dostepnosc=dostepnosc_zwolnienia,
    ),
    Operacja(
        klucz="pit.zwolnienie_rodzina",
        nazwa="Zwolnienie rodziny wielodzietnej",
        opis="Zapisuje liczbę dzieci dla zwolnienia rodziny wielodzietnej i liczy zwolnienie za rok.",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszRodzine,
        wykonaj=usluga_zwolnienia.zapisz_rodzine,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
            PoleWejscia(nazwa="liczba_dzieci", etykieta="Liczba dzieci po wyłączeniach"),
        ),
        wynik=_WYNIK_PRAWA,
        cofniecie=_COFNIECIE_PRAWA,
        dzien=_dzien_rodziny,
        dostepnosc=dostepnosc_zwolnienia,
    ),
    Operacja(
        klucz="pit.zwolnienie_senior",
        nazwa="Zwolnienie seniora",
        opis=(
            "Zapisuje dane seniora do zwolnienia i liczy zwolnienie za rok. "
            "Przychody po dniu ukończenia wieku są zwolnione."
        ),
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszSenior,
        wykonaj=usluga_zwolnienia.zapisz_seniora,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
            PoleWejscia(nazwa="plec", etykieta="Płeć", nazwy=_NAZWY_PLCI),
            PoleWejscia(nazwa="data_urodzenia", etykieta="Data urodzenia"),
            PoleWejscia(nazwa="ubezpieczony", etykieta="Czy podlega ubezpieczeniom społecznym"),
            PoleWejscia(nazwa="pobiera_swiadczenie", etykieta="Czy pobiera emeryturę albo rentę"),
        ),
        wynik=_WYNIK_PRAWA,
        cofniecie=_COFNIECIE_PRAWA,
        dzien=_dzien_seniora,
        dostepnosc=dostepnosc_zwolnienia,
    ),
    Operacja(
        klucz="pit.zwolnienie_platnicy",
        nazwa="Zwolnienie u płatników",
        opis=(
            "Zapisuje kwotę przychodów zwolnionych u płatników w roku, który trwa. "
            "Za zakończony rok kwota bierze się z PIT-11."
        ),
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszPlatnikow,
        wykonaj=usluga_zwolnienia.zapisz_platnikow,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
            PoleWejscia(nazwa="kwota", etykieta="Kwota zwolniona u płatników w roku"),
        ),
        wynik=_WYNIK_PLATNIKOW,
        cofniecie=_COFNIECIE_PRAWA,
        dzien=_dzien_platnikow,
        dostepnosc=dostepnosc_zwolnienia,
    ),
    Operacja(
        klucz="pit.zwolnienie_cofnij",
        nazwa="Cofnięcie tytułu zwolnienia",
        opis="Cofa zapisany tytuł zwolnienia albo kwotę u płatników i liczy zwolnienie bez niego.",
        skutek=Skutek.ZAPIS,
        polecenie=CofnijTytul,
        wykonaj=usluga_zwolnienia.cofnij_tytul,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
            PoleWejscia(nazwa="tytul", etykieta="Tytuł", nazwy=_NAZWY_TYTULU),
            PoleWejscia(nazwa="powod", etykieta="Powód cofnięcia"),
        ),
        wynik=_WYNIK_PRAWA,
        cofniecie="Zapisz tytuł ponownie.",
        dzien=_dzien_cofniecia,
        dostepnosc=dostepnosc_zwolnienia,
    ),
    Operacja(
        klucz="pit.zwolnienie",
        nazwa="Zwolnienie przychodów za rok",
        opis="Czy za rok przysługuje zwolnienie przychodów i ile z limitu zostaje. Nic nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PokazZwolnienieRoku,
        wykonaj=_pokaz,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", gdy=_GDY_WSPOLNIK),
        ),
        wynik=_WYNIK,
        dzien=_dzien_odczytu,
        dostepnosc=dostepnosc_zwolnienia,
    ),
)
