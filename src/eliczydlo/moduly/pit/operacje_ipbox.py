"""Operacje ewidencji IP Box: prawa, zakończenia, zapisy i ich storna oraz odczyt ewidencji za rok."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Never

from eliczydlo.moduly.pit import usluga_prawa_ip
from eliczydlo.moduly.pit.dane_ipbox import (
    DodajPrawo,
    DodajZapisIp,
    EwidencjaIp,
    PokazEwidencjeIp,
    PowodUtraty,
    RodzajPrawa,
    RodzajZapisuIp,
    StornujZapisIp,
    TytulPrawa,
    Ujecie,
    WierszIp,
    ZakonczPrawo,
    ZrodloIp,
)
from eliczydlo.moduly.pit.usluga_ulgi import dostepnosc_br
from eliczydlo.operacje.deklaracja import (
    CofaOperacja,
    KolumnaWyniku,
    Menu,
    Operacja,
    PoleWejscia,
    Skutek,
    WynikKarta,
    WynikLista,
)
from eliczydlo.silnik.firma import Ksiega, Opodatkowanie
from eliczydlo.silnik.kontekst import Kontekst

_NAZWY_RODZAJU_PRAWA = (
    (RodzajPrawa.PATENT, "Patent"),
    (RodzajPrawa.WZOR_UZYTKOWY, "Wzór użytkowy"),
    (RodzajPrawa.WZOR_PRZEMYSLOWY, "Wzór przemysłowy"),
    (RodzajPrawa.TOPOGRAFIA, "Topografia układu scalonego"),
    (RodzajPrawa.DODATKOWE_OCHRONNE, "Dodatkowe prawo ochronne"),
    (RodzajPrawa.REJESTRACJA_LEKU, "Rejestracja leku"),
    (RodzajPrawa.ODMIANA_ROSLIN, "Odmiana roślin"),
    (RodzajPrawa.PROGRAM, "Program komputerowy"),
)
_NAZWY_TYTULU = (
    (TytulPrawa.PRAWO, "Prawo uzyskane"),
    (TytulPrawa.EKSPEKTATYWA, "Zgłoszenie do urzędu"),
    (TytulPrawa.LICENCJA_WYLACZNA, "Licencja wyłączna"),
)
_NAZWY_UJECIA = (
    (Ujecie.PRAWO, "Całe prawo"),
    (Ujecie.PRODUKT, "Produkt"),
    (Ujecie.GRUPA, "Grupa produktów"),
)
_NAZWY_RODZAJU_ZAPISU = (
    (RodzajZapisuIp.PRZYCHOD, "Przychód"),
    (RodzajZapisuIp.KOSZT, "Koszt"),
    (RodzajZapisuIp.NEXUS_A, "Koszt nexus A"),
    (RodzajZapisuIp.NEXUS_B, "Koszt nexus B"),
    (RodzajZapisuIp.NEXUS_C, "Koszt nexus C"),
    (RodzajZapisuIp.NEXUS_D, "Koszt nexus D"),
)
_NAZWY_ZRODLA = (
    (ZrodloIp.LICENCJA, "Licencja"),
    (ZrodloIp.SPRZEDAZ, "Sprzedaż prawa"),
    (ZrodloIp.CENA_PRODUKTU, "Cena produktu"),
    (ZrodloIp.ODSZKODOWANIE, "Odszkodowanie"),
)
_NAZWY_POWODU = (
    (PowodUtraty.WYCOFANIE, "Wycofanie zgłoszenia"),
    (PowodUtraty.ODMOWA, "Odmowa prawa"),
    (PowodUtraty.ODRZUCENIE, "Odrzucenie zgłoszenia"),
)


@dataclass(frozen=True, slots=True)
class WynikIp:
    id: int
    zdanie: str


def _zdanie(w: WynikIp) -> str:
    return w.zdanie


def _dzien_roku(rok: int) -> date:
    # Zły rok odmawia usługa, a formularz dostaje dzień, który da się zbudować.
    return date(min(max(rok, 1), 9999), 12, 31)


def _dodaj_prawo(k: Kontekst, p: DodajPrawo) -> WynikIp:
    prawo_id = usluga_prawa_ip.dodaj_prawo(k, p)
    return WynikIp(prawo_id, "Dodano prawo do ewidencji IP.")


def _zakoncz_prawo(k: Kontekst, p: ZakonczPrawo) -> WynikIp:
    usluga_prawa_ip.zakoncz_prawo(k, p)
    cechy = k.firma.na_dzien(p.dzien)
    if cechy.opodatkowanie is Opodatkowanie.RYCZALT or cechy.ksiega is Ksiega.EWIDENCJA_RYCZALTU:
        # Na ryczałcie program nie liczy podatku z wcześniejszych lat, więc mówi, co zrobić dalej.
        zdanie = "Zapisano koniec prawa. Podatek 5 % z wcześniejszych lat trzeba rozliczyć z doradcą."
    else:
        zdanie = "Zapisano koniec prawa."
    return WynikIp(p.prawo_id, zdanie)


def _dodaj_zapis(k: Kontekst, p: DodajZapisIp) -> WynikIp:
    zapis_id = usluga_prawa_ip.dodaj_zapis(k, p)
    return WynikIp(zapis_id, "Zapisano pozycję ewidencji IP.")


def _storno_zapisu(k: Kontekst, p: StornujZapisIp) -> WynikIp:
    storno_id = usluga_prawa_ip.storno_zapisu(k, p)
    return WynikIp(storno_id, "Storno zapisu zapisano.")


def _ewidencja(k: Kontekst, p: PokazEwidencjeIp) -> EwidencjaIp:
    return usluga_prawa_ip.ewidencja_ip(k, p)


# Bez jawnego typu mypy nie wnioskuje typu operacji, której R albo P zostaje Never.
type OperacjaIpBox = (
    Operacja[DodajPrawo, WynikIp, Never, Never]
    | Operacja[ZakonczPrawo, WynikIp, Never, Never]
    | Operacja[DodajZapisIp, WynikIp, Never, Never]
    | Operacja[StornujZapisIp, WynikIp, Never, Never]
    | Operacja[PokazEwidencjeIp, EwidencjaIp, WierszIp, Never]
)

OPERACJE_IPBOX: tuple[OperacjaIpBox, ...] = (
    Operacja(
        klucz="pit.ip_prawo_dodaj",
        nazwa="Dodaj prawo IP",
        opis="Prawo własności intelektualnej, którego dochód liczy się w IP Box. Wymaga własnych prac badawczo-rozwojowych.",
        skutek=Skutek.ZAPIS,
        polecenie=DodajPrawo,
        wykonaj=_dodaj_prawo,
        dzien=lambda p: p.dzien_poczatku,
        pola=(
            PoleWejscia(nazwa="nazwa", etykieta="Nazwa prawa"),
            PoleWejscia(nazwa="rodzaj", etykieta="Rodzaj prawa", nazwy=_NAZWY_RODZAJU_PRAWA),
            PoleWejscia(nazwa="tytul", etykieta="Tytuł", nazwy=_NAZWY_TYTULU),
            PoleWejscia(nazwa="ujecie", etykieta="Ujęcie", nazwy=_NAZWY_UJECIA),
            PoleWejscia(
                nazwa="wytworzone_w_br",
                etykieta="Wytworzone we własnych pracach badawczo-rozwojowych",
                podpowiedz="Bez tych prac dochód rozlicza się na zwykłych zasadach.",
            ),
            PoleWejscia(
                nazwa="dzien_poczatku",
                etykieta="Dzień powstania prawa, zgłoszenia albo umowy licencyjnej",
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
    ),
    Operacja(
        klucz="pit.ip_prawo_zakoncz",
        nazwa="Zakończ prawo IP",
        opis="Koniec prawa: wycofanie zgłoszenia, odmowa albo odrzucenie. Nie zmienia wpisów z wcześniejszych lat.",
        skutek=Skutek.ZAPIS,
        polecenie=ZakonczPrawo,
        wykonaj=_zakoncz_prawo,
        dzien=lambda p: p.dzien,
        pola=(
            PoleWejscia(nazwa="prawo_id", etykieta="Prawo"),
            PoleWejscia(nazwa="dzien", etykieta="Dzień zakończenia"),
            PoleWejscia(nazwa="powod", etykieta="Powód", nazwy=_NAZWY_POWODU),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
    ),
    Operacja(
        klucz="pit.ip_zapis_dodaj",
        nazwa="Dodaj zapis IP",
        opis="Przychód, koszt albo koszt wskaźnika nexus prawa. Przychód ma źródło, a koszt nexus wpisuje się jako bezpośredni.",
        skutek=Skutek.ZAPIS,
        polecenie=DodajZapisIp,
        wykonaj=_dodaj_zapis,
        dzien=lambda p: p.data,
        pola=(
            PoleWejscia(nazwa="prawo_id", etykieta="Prawo"),
            PoleWejscia(nazwa="data", etykieta="Data zapisu"),
            PoleWejscia(nazwa="rodzaj", etykieta="Rodzaj zapisu", nazwy=_NAZWY_RODZAJU_ZAPISU),
            PoleWejscia(
                nazwa="zrodlo",
                etykieta="Źródło przychodu",
                nazwy=_NAZWY_ZRODLA,
                nieobowiazkowe=True,
                podpowiedz="Tylko przy przychodzie: licencja, sprzedaż prawa, cena produktu albo odszkodowanie.",
            ),
            PoleWejscia(nazwa="kwota", etykieta="Kwota w złotych z groszami"),
            PoleWejscia(nazwa="opis", etykieta="Opis"),
            PoleWejscia(
                nazwa="bezposredni",
                etykieta="Koszt związany bezpośrednio z prawem",
                nieobowiazkowe=True,
                podpowiedz="Wymagane przy kosztach nexus. Odsetki, opłaty finansowe i koszty nieruchomości zapisz jako zwykły koszt.",
            ),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofa_operacja=CofaOperacja(operacja="pit.ip_zapis_stornuj", pole_polecenia="zapis_id", pole_wyniku="id"),
    ),
    Operacja(
        klucz="pit.ip_zapis_stornuj",
        nazwa="Storno zapisu IP",
        opis="Poprawka zapisu: storno zdejmuje go z sumy, a potem wpisuje się nowy zapis.",
        skutek=Skutek.ZAPIS,
        polecenie=StornujZapisIp,
        wykonaj=_storno_zapisu,
        pola=(
            PoleWejscia(nazwa="zapis_id", etykieta="Numer zapisu"),
            PoleWejscia(nazwa="powod", etykieta="Powód storna"),
        ),
        wynik=WynikKarta(zdanie=_zdanie),
        cofniecie="Dodaj zapis ponownie.",
    ),
    Operacja(
        klucz="pit.ip_ewidencja",
        nazwa="Ewidencja IP Box",
        opis="Przychody, koszty, dochód i wskaźnik nexus każdego prawa za rok, z uwagami wobec ksiąg.",
        skutek=Skutek.ODCZYT,
        polecenie=PokazEwidencjeIp,
        wykonaj=_ewidencja,
        pola=(PoleWejscia(nazwa="rok", etykieta="Rok", podpowiedz="Program nie wybiera roku sam, wpisz go."),),
        wynik=WynikLista(
            kolumny=(
                KolumnaWyniku(nazwa="nazwa", naglowek="Prawo"),
                KolumnaWyniku(nazwa="przychod", naglowek="Przychód"),
                KolumnaWyniku(nazwa="koszt", naglowek="Koszt"),
                KolumnaWyniku(nazwa="dochod", naglowek="Dochód"),
                KolumnaWyniku(nazwa="nexus", naglowek="Wskaźnik nexus"),
            ),
            pusto="Nie ma jeszcze praw IP. Dodaj pierwsze.",
        ),
        menu=Menu("Podatki", 63),
        dzien=lambda p: _dzien_roku(p.rok),
        dostepnosc=dostepnosc_br,
    ),
)
