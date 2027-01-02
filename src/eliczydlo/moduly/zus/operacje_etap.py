"""Operacje zmiany etapu składek i odczytu okresów z ulgami: ekran Okresy i ulgi ZUS."""

from __future__ import annotations

from datetime import date
from typing import Never

from eliczydlo.moduly.rdzen import usluga_osoby
from eliczydlo.moduly.rdzen.dane_osoby import Rola
from eliczydlo.moduly.zus import usluga_etap
from eliczydlo.moduly.zus.dane_etap import (
    Etap,
    HistoriaPodlegania,
    PodgladEtapu,
    PokazPodleganie,
    WierszPodlegania,
    ZmienEtap,
)
from eliczydlo.moduly.zus.dane_kartoteka import PodstawaZdrowotnej, WynikZapisu
from eliczydlo.moduly.zus.dane_tytul import RodzajRenty
from eliczydlo.operacje.deklaracja import (
    CzynnoscWiersza,
    KolumnaWyniku,
    KrokPotwierdzenia,
    Menu,
    Operacja,
    PoleWejscia,
    Skutek,
    WynikKarta,
    WynikLista,
)
from eliczydlo.silnik.kontekst import Kontekst

# Właściciel i osoba współpracująca mają okresy ubezpieczenia, wspólnik spółki ma swoją kartotekę.
_ROLE_ETAPU = (Rola.WLASCICIEL, Rola.OSOBA_WSPOLPRACUJACA)

_NAZWY_ETAPU = (
    (Etap.ULGA_NA_START, "Ulga na start"),
    (Etap.PREFERENCYJNE, "Składki preferencyjne"),
    (Etap.MZP, "Mały ZUS Plus"),
    (Etap.PELNE, "Pełne składki"),
)
_NAZWY_PODSTAWY_ZDROWOTNEJ = (
    (PodstawaZdrowotnej.DOCHOD, "Dochód"),
    (PodstawaZdrowotnej.PRZYCHOD, "Przychód"),
    (PodstawaZdrowotnej.RYCZALT, "Ryczałt"),
)
_NAZWY_STATUSU_RENTY = (
    ("0", "Bez emerytury i renty"),
    ("1", "Emerytura"),
    ("2", "Renta"),
)
_NAZWY_RODZAJU_RENTY = (
    (RodzajRenty.NIEZDOLNOSC, "Niezdolność do pracy"),
    (RodzajRenty.INNA, "Inna"),
)
_DANE_POTWIERDZENIA = (
    KolumnaWyniku(nazwa="kod_tytulu", naglowek="Kod tytułu"),
    KolumnaWyniku(nazwa="etap", naglowek="Etap"),
    KolumnaWyniku(nazwa="podstawa", naglowek="Podstawa"),
    KolumnaWyniku(nazwa="koniec_ulgi", naglowek="Koniec ulgi"),
    KolumnaWyniku(nazwa="poprzedni_do", naglowek="Poprzedni okres do"),
    KolumnaWyniku(nazwa="uwagi", naglowek="Uwagi"),
)


def _wybory_osob(k: Kontekst, dzien: date) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(o.id), f"{o.imie} {o.nazwisko}") for o in usluga_osoby.osoby(k, None) if o.rola in _ROLE_ETAPU
    )


def _wybory_platnikow(k: Kontekst, dzien: date) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(o.id), f"{o.imie} {o.nazwisko}")
        for o in usluga_osoby.osoby(k, None)
        if o.rola in (Rola.WLASCICIEL, Rola.WSPOLNIK)
    )


def _zdanie_zmiany(w: WynikZapisu) -> str:
    return f"Zapisano okres od nowego etapu (numer {w.id})."


def _pytanie_zmiany(p: PodgladEtapu) -> str:
    termin = "" if p.termin_zgloszenia is None else f" Zgłoszenie do {p.termin_zgloszenia:%d.%m.%Y}."
    return f"Zmienić etap na {p.etap}? Kod tytułu {p.kod_tytulu}.{termin}"


def _bez_blokady(_: WierszPodlegania) -> str:
    return ""


type OperacjaEtapu = (
    Operacja[ZmienEtap, WynikZapisu, Never, PodgladEtapu]
    | Operacja[PokazPodleganie, HistoriaPodlegania, WierszPodlegania, Never]
)

OPERACJE: tuple[OperacjaEtapu, ...] = (
    Operacja(
        klucz="zus.etap_zmien",
        nazwa="Zmiana etapu składek",
        opis="Zamyka poprzedni okres, otwiera nowy etap i jego ulgę w jednej transakcji. Podgląd pokazuje skutki.",
        skutek=Skutek.ZAPIS,
        polecenie=ZmienEtap,
        wykonaj=usluga_etap.zmien_etap,
        pola=(
            PoleWejscia(nazwa="osoba_id", etykieta="Osoba", wybory=_wybory_osob),
            PoleWejscia(nazwa="etap", etykieta="Etap", nazwy=_NAZWY_ETAPU),
            PoleWejscia(nazwa="od", etykieta="Od", podpowiedz="Pierwszy dzień nowego etapu."),
            PoleWejscia(nazwa="zgloszono", etykieta="Zgłoszono", nieobowiazkowe=True),
            PoleWejscia(nazwa="chorobowe", etykieta="Chorobowe"),
            PoleWejscia(
                nazwa="podstawa_zdrowotnej",
                etykieta="Podstawa zdrowotnej",
                nazwy=_NAZWY_PODSTAWY_ZDROWOTNEJ,
                nieobowiazkowe=True,
                podpowiedz="Puste bierze wartość z poprzedniego okresu.",
            ),
            PoleWejscia(nazwa="poczatek_dzialalnosci", etykieta="Początek działalności"),
            PoleWejscia(nazwa="pierwsza_dzialalnosc", etykieta="Pierwsza działalność", nieobowiazkowe=True),
            PoleWejscia(nazwa="koniec_poprzedniej", etykieta="Koniec poprzedniej", nieobowiazkowe=True),
            PoleWejscia(nazwa="byly_pracodawca", etykieta="Praca dla byłego pracodawcy", nieobowiazkowe=True),
            PoleWejscia(nazwa="rolnik_art_5a", etykieta="Rolnik z art. 5a", nieobowiazkowe=True),
            PoleWejscia(
                nazwa="emerytura_renta",
                etykieta="Emerytura albo renta",
                nazwy=_NAZWY_STATUSU_RENTY,
                nieobowiazkowe=True,
                podpowiedz="Potrzebne tylko wtedy, gdy osoba nie ma zapisanego statusu.",
            ),
            PoleWejscia(
                nazwa="rodzaj_renty",
                etykieta="Rodzaj renty",
                nazwy=_NAZWY_RODZAJU_RENTY,
                nieobowiazkowe=True,
            ),
            PoleWejscia(
                nazwa="niepelnosprawnosc",
                etykieta="Stopień niepełnosprawności (0 do 4)",
                nieobowiazkowe=True,
                podpowiedz="Potrzebne tylko wtedy, gdy osoba nie ma zapisanego statusu.",
            ),
            PoleWejscia(nazwa="wspolpracuje_z", etykieta="Współpracuje z", wybory=_wybory_platnikow, nieobowiazkowe=True),
        ),
        wynik=WynikKarta(zdanie=_zdanie_zmiany),
        cofniecie="Wycofaj nowy okres i popraw koniec poprzedniego.",
        potwierdzenie=KrokPotwierdzenia(
            podglad=usluga_etap.podglad_zmien_etap,
            pytanie=_pytanie_zmiany,
            dane=_DANE_POTWIERDZENIA,
            przycisk="Zmień etap",
        ),
    ),
    Operacja(
        klucz="zus.podleganie_pokaz",
        nazwa="Okresy i ulgi ZUS",
        opis="Okresy ubezpieczenia z etapem, kodem tytułu, ubezpieczeniami i podstawą z etatu. Niczego nie zapisuje.",
        skutek=Skutek.ODCZYT,
        polecenie=PokazPodleganie,
        wykonaj=usluga_etap.historia_podlegania,
        pola=(
            PoleWejscia(nazwa="osoba_id", etykieta="Osoba", wybory=_wybory_osob, nieobowiazkowe=True),
            PoleWejscia(nazwa="okres", etykieta="Okres", podpowiedz="Miesiąc, kilka miesięcy albo rok."),
        ),
        wynik=WynikLista(
            kolumny=(
                KolumnaWyniku(nazwa="osoba", naglowek="Osoba"),
                KolumnaWyniku(nazwa="od", naglowek="Od"),
                KolumnaWyniku(nazwa="do", naglowek="Do"),
                KolumnaWyniku(nazwa="etap", naglowek="Etap"),
                KolumnaWyniku(nazwa="ubezpieczenia", naglowek="Ubezpieczenia"),
                KolumnaWyniku(nazwa="etat", naglowek="Podstawa z etatu"),
            ),
            panel=(KolumnaWyniku(nazwa="kod_tytulu", naglowek="Kod tytułu"),),
            pusto="Nie ma zapisanych okresów ubezpieczenia.",
            dodaj="zus.okres_zapisz",
            czynnosci=(
                CzynnoscWiersza(operacja="zus.etap_zmien", z_wiersza=(("osoba_id", "osoba_id"),), blokada=_bez_blokady),
                CzynnoscWiersza(operacja="zus.okres_zakoncz", z_wiersza=(("okres_id", "id"),), blokada=_bez_blokady),
                CzynnoscWiersza(operacja="zus.ulga_zapisz", z_wiersza=(("okres_id", "id"),), blokada=_bez_blokady),
                CzynnoscWiersza(operacja="zus.etat_zapisz", z_wiersza=(("osoba_id", "osoba_id"),), blokada=_bez_blokady),
                CzynnoscWiersza(operacja="zus.okno_wycofaj", z_wiersza=(("wiersz_id", "id"),), blokada=_bez_blokady),
            ),
        ),
        menu=Menu("ZUS", 20, widoczne=usluga_etap.ma_kartoteke),
    ),
)
