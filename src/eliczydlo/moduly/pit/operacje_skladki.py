"""Operacje składek do odliczenia w PIT: wpis składki za miesiąc, odpowiedź o wymianę informacji (art. 26 ust. 13c) i ich cofnięcie."""

from __future__ import annotations

from datetime import date
from typing import Never

from eliczydlo.moduly.pit import usluga_skladki
from eliczydlo.moduly.pit.dane_skladki import (
    CofnijSkladke,
    CofnijWymiane,
    KodSkladki,
    WynikSkladki,
    ZapiszSkladki,
    ZapiszWymiane,
)
from eliczydlo.operacje.deklaracja import CofaOperacja, Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.firma import Opodatkowanie
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.wybor import Gdy

# Wspólnik wybiera się tylko w spółce cywilnej, bo tylko tam składki należą do wspólnika.
_GDY_WSPOLNIK = Gdy(opodatkowanie=(Opodatkowanie.U_WSPOLNIKOW,))

_NAZWY_KODOW: tuple[tuple[KodSkladki, str], ...] = (
    (KodSkladki.ZAGRANICZNE, "Obowiązkowe składki w UE, EOG i Szwajcarii"),
    (KodSkladki.ZAGRANICZNE_WYLACZONE, "Część składek zagranicznych wyłączona z odliczenia"),
    (KodSkladki.OD_DOCHODU_ZWOLNIONEGO, "Składki od dochodu zwolnionego"),
    (KodSkladki.SPOLECZNE_INNA_FORMA, "Składki społeczne odliczone przy innej formie"),
    (KodSkladki.SPOLECZNE_ZWROCONE, "Składki społeczne zwrócone"),
    (KodSkladki.ZDROWOTNA_INNE_DZIALALNOSCI, "Składka zdrowotna z innych działalności"),
    (KodSkladki.ZDROWOTNA_INNE_KOSZTY, "Składka zdrowotna w kosztach z innych źródeł"),
    (KodSkladki.ZDROWOTNA_INNA_FORMA, "Składka zdrowotna odliczona przy innej formie"),
    (KodSkladki.ZDROWOTNA_ZWROCONA, "Składka zdrowotna zwrócona"),
)

_COFNIECIE_SKLADKI = "Zapisz składkę ponownie."
_COFNIECIE_WYMIANY = "Zapisz odpowiedź ponownie."


def _zapisz(k: Kontekst, p: ZapiszSkladki) -> WynikSkladki:
    wpis_id = usluga_skladki.zapisz_skladke(k, p)
    return WynikSkladki(wpis_id, f"Zapisano składkę za {p.miesiac}.")


def _zapisz_wymiane(k: Kontekst, p: ZapiszWymiane) -> WynikSkladki:
    wpis_id = usluga_skladki.zapisz_wymiane(k, p)
    odpowiedz = "tak" if p.odpowiedz else "nie"
    return WynikSkladki(wpis_id, f"Zapisano odpowiedź o wymianę informacji za {p.rok}: {odpowiedz}.")


def _cofnij_skladke(k: Kontekst, p: CofnijSkladke) -> WynikSkladki:
    usluga_skladki.cofnij_skladke(k, p)
    return WynikSkladki(p.id, "Cofnięto składkę.")


def _cofnij_wymiane(k: Kontekst, p: CofnijWymiane) -> WynikSkladki:
    usluga_skladki.cofnij_wymiane(k, p)
    return WynikSkladki(p.id, "Cofnięto odpowiedź o wymianę informacji.")


def _zdanie(w: WynikSkladki) -> str:
    return w.zdanie


def _dzien_skladki(p: ZapiszSkladki) -> date:
    return usluga_skladki.miesiac_okres(p.miesiac).do


def _dzien_wymiany(p: ZapiszWymiane) -> date:
    return date(min(max(p.rok, 1), 9999), 12, 31)


type OperacjaSkladek = (
    Operacja[ZapiszSkladki, WynikSkladki, Never, Never]
    | Operacja[ZapiszWymiane, WynikSkladki, Never, Never]
    | Operacja[CofnijSkladke, WynikSkladki, Never, Never]
    | Operacja[CofnijWymiane, WynikSkladki, Never, Never]
)

OPERACJE_SKLADEK: tuple[OperacjaSkladek, ...] = (
    Operacja(
        klucz="pit.skladki_zapisz",
        nazwa="Zapisz składkę do odliczenia",
        opis="Kwota składki za miesiąc. Odliczenie i limit liczy zeznanie i zaliczka",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszSkladki,
        wykonaj=_zapisz,
        pola=(
            PoleWejscia(nazwa="kod", etykieta="Rodzaj składki", nazwy=_NAZWY_KODOW),
            PoleWejscia(
                nazwa="miesiac",
                etykieta="Miesiąc zapłaty składki, RRRR-MM",
                podpowiedz="Wpisz miesiąc w formacie RRRR-MM, np. 2026-03.",
            ),
            PoleWejscia(nazwa="kwota", etykieta="Kwota składki w złotych z groszami"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", nieobowiazkowe=True, gdy=_GDY_WSPOLNIK),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofniecie=_COFNIECIE_SKLADKI,
        cofa_operacja=CofaOperacja(operacja="pit.skladki_cofnij", pole_polecenia="id", pole_wyniku="id"),
        dzien=_dzien_skladki,
    ),
    Operacja(
        klucz="pit.skladki_wymiana_zapisz",
        nazwa="Zapisz odpowiedź o wymianę informacji",
        opis="Czy umowa z państwem pozwala urzędowi uzyskać informacje o składkach zagranicznych (art. 26 ust. 13c)",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszWymiane,
        wykonaj=_zapisz_wymiane,
        pola=(
            PoleWejscia(nazwa="rok", etykieta="Rok podatkowy"),
            PoleWejscia(nazwa="odpowiedz", etykieta="Umowa pozwala uzyskać informacje od urzędu tego państwa"),
            PoleWejscia(nazwa="wspolnik_id", etykieta="Wspólnik", nieobowiazkowe=True, gdy=_GDY_WSPOLNIK),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofniecie=_COFNIECIE_WYMIANY,
        cofa_operacja=CofaOperacja(operacja="pit.skladki_wymiana_cofnij", pole_polecenia="id", pole_wyniku="id"),
        dzien=_dzien_wymiany,
    ),
    Operacja(
        klucz="pit.skladki_cofnij",
        nazwa="Cofnij składkę do odliczenia",
        opis="Cofnięcie zdejmuje wpis składki z roku, a wpis zostaje w dzienniku",
        skutek=Skutek.ZAPIS,
        polecenie=CofnijSkladke,
        wykonaj=_cofnij_skladke,
        pola=(
            PoleWejscia(nazwa="id", etykieta="Numer wpisu składki"),
            PoleWejscia(nazwa="powod", etykieta="Powód cofnięcia"),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofniecie=_COFNIECIE_SKLADKI,
    ),
    Operacja(
        klucz="pit.skladki_wymiana_cofnij",
        nazwa="Cofnij odpowiedź o wymianę informacji",
        opis="Cofnięcie zdejmuje odpowiedź z roku, a wpis zostaje w dzienniku",
        skutek=Skutek.ZAPIS,
        polecenie=CofnijWymiane,
        wykonaj=_cofnij_wymiane,
        pola=(
            PoleWejscia(nazwa="id", etykieta="Numer odpowiedzi"),
            PoleWejscia(nazwa="powod", etykieta="Powód cofnięcia"),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofniecie=_COFNIECIE_WYMIANY,
    ),
)
