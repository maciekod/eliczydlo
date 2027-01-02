"""Operacje odczytów podatkowych z ksiąg: dochód z ksiąg, różnice miesięczne i konta praw IP.

Żadnych reguł, SQL ani sieci. Usługa liczy i zapisuje, a tu tylko opis formularza i zdania wyniku.
"""

from __future__ import annotations

from datetime import date
from typing import Never

from eliczydlo.moduly.ksiegi import usluga_podatek
from eliczydlo.moduly.ksiegi.dane_podatek import PokazDochodPodatkowy, ZalozKontaPrawaIp, ZapiszRozniceKsiag
from eliczydlo.moduly.ksiegi.reguly_podatek import FORMY_ROZNIC, KOD_ROZNICE_NIE_DOTYCZA, PODSTAWY
from eliczydlo.operacje.deklaracja import Menu, Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import kwota_tekst
from eliczydlo.silnik.odmowa import OpisOdmowy
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Dostepnosc, Stan


def _miesiac_dzis(k: Kontekst) -> str:
    return f"{k.zegar.dzis():%Y-%m}"


def _dochod(k: Kontekst, p: PokazDochodPodatkowy) -> Obliczenie:
    return usluga_podatek.dochod_podatkowy(k, p.okres)


def _zdanie_dochodu(obliczenie: Obliczenie) -> str:
    return f"Dochód z ksiąg: {kwota_tekst(obliczenie.kwota('dochod').wartosc)} zł."


def _zapisz_roznice(k: Kontekst, p: ZapiszRozniceKsiag) -> str:
    usluga_podatek.zapisz_roznice(k, p)
    return f"Zapisano różnice podatkowe za {p.miesiac.od:%m.%Y}."


def _zaloz_konta(k: Kontekst, p: ZalozKontaPrawaIp) -> str:
    konta = usluga_podatek.zaloz_konta_prawa_ip(k, p)
    return f"Założono konta praw IP{p.prawo_id}: {', '.join(konto.numer for konto in konta)}."


def _zdanie_tekstu(tekst: str) -> str:
    return tekst


def _dzien_roznic(p: ZapiszRozniceKsiag) -> date:
    return p.miesiac.do


def _dostepnosc_roznic(k: Kontekst, dzien: date) -> Dostepnosc:
    if k.firma.na_dzien(dzien).forma in FORMY_ROZNIC:
        return Dostepnosc(Stan.LICZY, None)
    return Dostepnosc(
        Stan.NIE_DOTYCZY,
        OpisOdmowy(
            kod=KOD_ROZNICE_NIE_DOTYCZA,
            komunikat="Różnice podatkowe wpisuje się w JDG i spółce cywilnej.",
            co_dalej="Dla spółki z o.o. dochód liczy rozliczenie CIT.",
            pole=None,
            przepisy=PODSTAWY,
        ),
    )


_OKRES = PoleWejscia(nazwa="okres", etykieta="Miesiąc albo rok", podstaw=_miesiac_dzis)
_MIESIAC = PoleWejscia(nazwa="miesiac", etykieta="Miesiąc", podstaw=_miesiac_dzis)

_ROZNICE = PoleWejscia(
    nazwa="roznice",
    etykieta="Różnice między wynikiem ksiąg a podatkiem",
    pozycje=(
        PoleWejscia(nazwa="przychody_zwolnione", etykieta="Przychody wolne od podatku"),
        PoleWejscia(nazwa="przychody_nieopodatkowane_w_roku", etykieta="Przychody nieopodatkowane w roku"),
        PoleWejscia(nazwa="przychody_z_ksiag_lat_ubieglych", etykieta="Przychody z ksiąg lat ubiegłych"),
        PoleWejscia(nazwa="przychody_spoza_ksiag", etykieta="Przychody spoza ksiąg"),
        PoleWejscia(nazwa="koszty_trwale_nkup", etykieta="Trwałe wydatki niestanowiące kosztów"),
        PoleWejscia(nazwa="koszty_nkup_w_roku", etykieta="Wydatki niestanowiące kosztów w roku"),
        PoleWejscia(nazwa="koszty_z_ksiag_lat_ubieglych", etykieta="Koszty z ksiąg lat ubiegłych"),
        PoleWejscia(nazwa="koszty_spoza_ksiag", etykieta="Koszty spoza ksiąg"),
    ),
)

# Bez jawnego typu mypy nie wnioskuje typu operacji, której R albo P zostaje Never.
type OperacjaPodatku = (
    Operacja[PokazDochodPodatkowy, Obliczenie, Never, Never]
    | Operacja[ZapiszRozniceKsiag, str, Never, Never]
    | Operacja[ZalozKontaPrawaIp, str, Never, Never]
)

OPERACJE: tuple[OperacjaPodatku, ...] = (
    Operacja(
        klucz="ksiegi.dochod_podatkowy",
        nazwa="Dochód z ksiąg",
        opis="Dochód z ksiąg za pełne miesiące roku obrotowego z przychodami, kosztami i różnicami podatkowymi",
        skutek=Skutek.ODCZYT,
        polecenie=PokazDochodPodatkowy,
        wykonaj=_dochod,
        pola=(_OKRES,),
        wynik=WynikKarta(zdanie=_zdanie_dochodu),
        menu=Menu("Księgi", 80),
    ),
    Operacja(
        klucz="ksiegi.roznice_wpisz",
        nazwa="Różnice podatkowe miesiąca",
        opis="Różnice między wynikiem ksiąg a podatkiem za miesiąc, także gdy wynoszą 0. Poprawka zastępuje poprzednie",
        skutek=Skutek.ZAPIS,
        polecenie=ZapiszRozniceKsiag,
        wykonaj=_zapisz_roznice,
        pola=(
            _MIESIAC,
            _ROZNICE,
            PoleWejscia(nazwa="zbycie_przychod", etykieta="Przychód ze zbycia środków trwałych"),
            PoleWejscia(nazwa="zbycie_koszt", etykieta="Koszt zbycia środków trwałych"),
            PoleWejscia(nazwa="spoleczne_wlasciciela", etykieta="Składki społeczne właściciela"),
            PoleWejscia(nazwa="zdrowotna_wlasciciela", etykieta="Składka zdrowotna właściciela"),
        ),
        wynik=WynikKarta(zdanie=_zdanie_tekstu),
        dostepnosc=_dostepnosc_roznic,
        dzien=_dzien_roznic,
    ),
    Operacja(
        klucz="ksiegi.konta_prawa_ip",
        nazwa="Konta prawa IP",
        opis="Zakłada konto analityczne IP dla prawa na kontach wynikowych, żeby jego przychody i koszty były widoczne",
        skutek=Skutek.ZAPIS,
        polecenie=ZalozKontaPrawaIp,
        wykonaj=_zaloz_konta,
        pola=(
            PoleWejscia(nazwa="prawo_id", etykieta="Numer prawa"),
            PoleWejscia(nazwa="nazwa", etykieta="Nazwa konta"),
            PoleWejscia(nazwa="syntetyki", etykieta="Konta wynikowe, np. 700 i 402"),
        ),
        wynik=WynikKarta(zdanie=_zdanie_tekstu),
    ),
)
