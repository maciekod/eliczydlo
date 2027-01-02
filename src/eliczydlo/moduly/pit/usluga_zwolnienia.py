"""Usługi prawa do zwolnienia z pkt 152 do 154: zwolnienie roku, limit pozostały i zapis tytułów.

Zapis i odczyt liczą tą samą regułą. Odmowa w trakcie zapisu cofa cały zapis, więc przy odmowie
w bazie nic nie zostaje.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import assert_never

from eliczydlo.moduly.pit.dane_zwolnienia import (
    KOD_BRAK_PLATNIKOW,
    KOD_BRAK_TYTULU,
    KOD_KSIEGI,
    CofnijTytul,
    DaneZwolnienia,
    PozostalyLimitZwolnienia,
    Powrot,
    PrzychodDnia,
    PytanieZwolnienia,
    Rodzina,
    Senior,
    TytulZwolnienia,
    ZapiszPlatnikow,
    ZapiszPowrot,
    ZapiszRodzine,
    ZapiszSenior,
)
from eliczydlo.moduly.pit.reguly_wspolne import brak_nie_osoba, brak_spolka
from eliczydlo.moduly.pit.reguly_zwolnienia import ZWOLNIENIE_PRZYCHODOW
from eliczydlo.moduly.pit.usluga_informacje import informacje_roku
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.moduly.rdzen.usluga_osoby import osoba_wspolnika
from eliczydlo.moduly.ryczalt.dane import ZrodloPrzychodu
from eliczydlo.moduly.ryczalt.dane_podatnik import PytaniePrzychodu
from eliczydlo.moduly.ryczalt.usluga_podatnik import czesci_wpisow
from eliczydlo.silnik import kodek
from eliczydlo.silnik.firma import Cechy, Ksiega, Opodatkowanie
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres, dzien_przed
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja
from eliczydlo.silnik.wybor import Brak

RODZAJ_PRAWA = "pit.zwolnienie_przychodow"
KOD_POWROT = "powrot"
KOD_RODZINA = "rodzina"
KOD_SENIOR = "senior"
RODZAJ_PLATNIKOW = "pit.zwolnione_u_platnikow"
KOD_PLATNIKOW = "rok"
KLUCZ_LIMITU = "rdzen.limit_przychodow_zwolnionych"
_POWOD_ZMIANY = "Zmiana prawa do zwolnienia."
_ZRODLO_UZYTKOWNIKA = "uzytkownik"


def zwolnienie_roku(k: Kontekst, p: PytanieZwolnienia) -> Obliczenie:
    _sprawdz_forme(k, p.wspolnik_id, p.na_dzien)
    osoba_id = osoba_wspolnika(k, p.wspolnik_id)
    cechy = _cechy(k, p.wspolnik_id, p.na_dzien)
    bez_przychodow = _dane_tytulow(k, p.rok, osoba_id)
    wstepny = policz(ZWOLNIENIE_PRZYCHODOW, bez_przychodow, cechy=cechy, na_dzien=p.na_dzien, przepisy=k.przepisy)
    if not _prawo(wstepny):
        # Bez prawa przychody i kwoty z płatników nie zmieniają wyniku, więc program o nie nie pyta.
        return wstepny
    pelne = replace(
        bez_przychodow,
        przychody=_przychody(k, Okres(date(p.rok, 1, 1), p.na_dzien), p.wspolnik_id),
        zwolnione_u_platnikow=_u_platnikow(k, p.rok, p.wspolnik_id, osoba_id),
    )
    return policz(ZWOLNIENIE_PRZYCHODOW, pelne, cechy=cechy, na_dzien=p.na_dzien, przepisy=k.przepisy)


def pozostaly_limit_zwolnienia(
    k: Kontekst, na_dzien: date, wspolnik_id: str | None
) -> PozostalyLimitZwolnienia:
    rok = na_dzien.year
    _sprawdz_forme(k, wspolnik_id, na_dzien)
    osoba_id = osoba_wspolnika(k, wspolnik_id)
    limit = k.przepisy.wartosc(KLUCZ_LIMITU, date(rok, 12, 31)).wartosc
    dane = _dane_tytulow(k, rok, osoba_id)
    # Prawo ustala się na koniec miesiąca, bo tytuł może się w nim zacząć.
    # Zużycie limitu liczy się do dnia przed miesiącem.
    koniec_miesiaca = Okres.miesiac(rok, na_dzien.month).do
    prawo_na_koniec = policz(
        ZWOLNIENIE_PRZYCHODOW,
        dane,
        cechy=_cechy(k, wspolnik_id, koniec_miesiaca),
        na_dzien=koniec_miesiaca,
        przepisy=k.przepisy,
    )
    if not _prawo(prawo_na_koniec):
        return PozostalyLimitZwolnienia(prawo=False, limit_roku=limit, wykorzystano=Decimal(0), pozostalo=Decimal(0))
    przed_miesiacem = dzien_przed(date(rok, na_dzien.month, 1))
    if przed_miesiacem.year == rok:
        dzien_stanu = przed_miesiacem
        przychody = _przychody(k, Okres(date(rok, 1, 1), przed_miesiacem), wspolnik_id)
    else:
        # Dla stycznia nie ma wcześniejszych miesięcy, więc stan to sam limit pomniejszony o płatników.
        dzien_stanu = date(rok, 1, 1)
        przychody = ()
    stan = policz(
        ZWOLNIENIE_PRZYCHODOW,
        replace(
            dane,
            przychody=przychody,
            zwolnione_u_platnikow=_u_platnikow(k, rok, wspolnik_id, osoba_id),
        ),
        cechy=_cechy(k, wspolnik_id, dzien_stanu),
        na_dzien=dzien_stanu,
        przepisy=k.przepisy,
    )
    pozostalo = stan.kwota("limit_pozostaly").wartosc
    return PozostalyLimitZwolnienia(
        prawo=True,
        limit_roku=limit,
        wykorzystano=limit - pozostalo,
        pozostalo=pozostalo,
    )


def zapisz_powrot(k: Kontekst, p: ZapiszPowrot) -> Obliczenie:
    osoba_id = _przed_zapisem(k, p.rok, p.wspolnik_id)
    wartosc = kodek.do_json(Powrot(p.rok_przeniesienia, p.od_nastepnego_roku, p.warunki))
    return _zapisz_oswiadczenie(k, p.rok, p.wspolnik_id, KOD_POWROT, wartosc, osoba_id)


def zapisz_rodzine(k: Kontekst, p: ZapiszRodzine) -> Obliczenie:
    osoba_id = _przed_zapisem(k, p.rok, p.wspolnik_id)
    wartosc = kodek.do_json(Rodzina(p.liczba_dzieci))
    return _zapisz_oswiadczenie(k, p.rok, p.wspolnik_id, KOD_RODZINA, wartosc, osoba_id)


def zapisz_seniora(k: Kontekst, p: ZapiszSenior) -> Obliczenie:
    osoba_id = _przed_zapisem(k, p.rok, p.wspolnik_id)
    wartosc = kodek.do_json(Senior(p.plec, p.data_urodzenia, p.ubezpieczony, p.pobiera_swiadczenie))
    return _zapisz_oswiadczenie(k, p.rok, p.wspolnik_id, KOD_SENIOR, wartosc, osoba_id)


def zapisz_platnikow(k: Kontekst, p: ZapiszPlatnikow) -> Obliczenie:
    osoba_id = _przed_zapisem(k, p.rok, p.wspolnik_id)
    okres = Okres.rok(p.rok)
    with transakcja(k.conn):
        # Kwota roku zastępuje poprzednią, więc stara cofa się przed zapisem nowej.
        for wpis in usluga_zapisy.kwoty_wpisane(k, RODZAJ_PLATNIKOW, okres, osoba_id):
            if wpis.kod == KOD_PLATNIKOW and wpis.okres == okres:
                usluga_zapisy.cofnij_kwote(k, wpis.id, _POWOD_ZMIANY)
        usluga_zapisy.wpisz_kwote(
            k, RODZAJ_PLATNIKOW, KOD_PLATNIKOW, okres, p.kwota, _ZRODLO_UZYTKOWNIKA, osoba_id
        )
        # Kwota większa od limitu to odmowa reguły. Ta odmowa nie potrzebuje reszty danych roku.
        return _stan_prawa(k, p.rok, p.wspolnik_id, osoba_id, p.kwota)


def cofnij_tytul(k: Kontekst, p: CofnijTytul) -> Obliczenie:
    osoba_id = _przed_zapisem(k, p.rok, p.wspolnik_id)
    okres = Okres.rok(p.rok)
    kod = _kod_prawa(p.tytul)
    with transakcja(k.conn):
        if kod is None:
            wpisy = tuple(
                wpis
                for wpis in usluga_zapisy.kwoty_wpisane(k, RODZAJ_PLATNIKOW, okres, osoba_id)
                if wpis.kod == KOD_PLATNIKOW and wpis.okres == okres
            )
            if not wpisy:
                raise _brak_tytulu()
            usluga_zapisy.cofnij_kwote(k, wpisy[0].id, p.powod)
        else:
            czynne = usluga_zapisy.oswiadczenie(k, RODZAJ_PRAWA, kod, okres, osoba_id)
            if czynne is None:
                raise _brak_tytulu()
            usluga_zapisy.cofnij_oswiadczenie(k, czynne.id, p.powod)
        return _stan_prawa(k, p.rok, p.wspolnik_id, osoba_id, Decimal(0))


def _zapisz_oswiadczenie(
    k: Kontekst, rok: int, wspolnik_id: str | None, kod: str, wartosc: str, osoba_id: int | None
) -> Obliczenie:
    okres = Okres.rok(rok)
    with transakcja(k.conn):
        # Dwie czynne odpowiedzi na ten sam tytuł dałyby niejednoznaczny odczyt, więc poprzednia cofa się tutaj.
        czynne = usluga_zapisy.oswiadczenie(k, RODZAJ_PRAWA, kod, okres, osoba_id)
        if czynne is not None:
            usluga_zapisy.cofnij_oswiadczenie(k, czynne.id, _POWOD_ZMIANY)
        usluga_zapisy.zapisz_oswiadczenie(k, RODZAJ_PRAWA, kod, okres, wartosc, None, osoba_id)
        return _stan_prawa(k, rok, wspolnik_id, osoba_id, Decimal(0))


def _stan_prawa(
    k: Kontekst, rok: int, wspolnik_id: str | None, osoba_id: int | None, u_platnikow: Decimal
) -> Obliczenie:
    # Zapis sprawdza tylko własną część: prawo z tytułów i kwotę z zapisu.
    # Pełny wynik roku potrzebuje przychodów i kwot z płatników, a zapis tytułu ich nie ma.
    dzien = date(rok, 12, 31)
    dane = replace(_dane_tytulow(k, rok, osoba_id), zwolnione_u_platnikow=u_platnikow)
    return policz(ZWOLNIENIE_PRZYCHODOW, dane, cechy=_cechy(k, wspolnik_id, dzien), na_dzien=dzien, przepisy=k.przepisy)


def _przed_zapisem(k: Kontekst, rok: int, wspolnik_id: str | None) -> int | None:
    _sprawdz_forme(k, wspolnik_id, date(rok, 12, 31))
    return osoba_wspolnika(k, wspolnik_id)


def _sprawdz_forme(k: Kontekst, wspolnik_id: str | None, dzien: date) -> None:
    match _cechy(k, wspolnik_id, dzien).opodatkowanie:
        case Opodatkowanie.SKALA | Opodatkowanie.LINIOWY | Opodatkowanie.RYCZALT:
            return
        case Opodatkowanie.U_WSPOLNIKOW:
            # Zwolnienie należy do wspólnika, więc bez wspólnika spółka cywilna nie ma czego liczyć.
            if wspolnik_id is None:
                raise _odmowa_z_brak(brak_spolka(dzien))
        case Opodatkowanie.CIT | Opodatkowanie.CIT_ESTONSKI:
            raise _odmowa_z_brak(brak_nie_osoba(dzien))
        case _ as nieznana:
            assert_never(nieznana)


def _cechy(k: Kontekst, wspolnik_id: str | None, dzien: date) -> Cechy:
    if wspolnik_id is None:
        return k.firma.na_dzien(dzien)
    return k.firma.cechy_wspolnika(wspolnik_id, dzien)


def _dane_tytulow(k: Kontekst, rok: int, osoba_id: int | None) -> DaneZwolnienia:
    # Tytuły są zapisane na osobę i rok, więc dwaj wspólnicy mają każdy swój zestaw.
    okres = Okres.rok(rok)
    return DaneZwolnienia(
        przychody=(),
        zwolnione_u_platnikow=Decimal(0),
        powrot=_czytaj(k, KOD_POWROT, Powrot, okres, osoba_id),
        rodzina=_czytaj(k, KOD_RODZINA, Rodzina, okres, osoba_id),
        senior=_czytaj(k, KOD_SENIOR, Senior, okres, osoba_id),
    )


def _czytaj[T](k: Kontekst, kod: str, typ: type[T], okres: Okres, osoba_id: int | None) -> T | None:
    wpis = usluga_zapisy.oswiadczenie(k, RODZAJ_PRAWA, kod, okres, osoba_id)
    return None if wpis is None else kodek.z_json(typ, wpis.wartosc)


def _prawo(obliczenie: Obliczenie) -> bool:
    return obliczenie.ustalenie("prawo").wartosc is True


def _u_platnikow(k: Kontekst, rok: int, wspolnik_id: str | None, osoba_id: int | None) -> Decimal:
    okres = Okres.rok(rok)
    # Rok, który trwa, nie ma jeszcze PIT-11, więc kwotę wpisuje się ręcznie.
    informacje = () if k.zegar.dzis() <= date(rok, 12, 31) else informacje_roku(k, rok, wspolnik_id)
    if not informacje:
        # Pusta lista nie odróżnia braku PIT-11 od PIT-11, którego jeszcze nie wpisano, więc zostaje wpis ręczny.
        kwota = usluga_zapisy.kwota_wpisana(k, RODZAJ_PLATNIKOW, KOD_PLATNIKOW, okres, osoba_id)
        if kwota is None:
            raise _brak_platnikow()
        return kwota
    suma = Decimal(0)
    for informacja in informacje:
        if informacja.zwolnione is None:
            raise _brak_platnikow()
        suma += informacja.zwolnione
    return suma


def _przychody(k: Kontekst, okres: Okres, wspolnik_id: str | None) -> tuple[PrzychodDnia, ...]:
    przychody: list[PrzychodDnia] = []
    ewidencja_ryczaltu = False
    for okres_cech in k.firma.okresy:
        czesc = okres.przytnij(okres_cech.okno)
        if czesc is None:
            continue
        match okres_cech.cechy.ksiega:
            case Ksiega.KPIR:
                # Księgi importuje się tutaj, bo usługi ksiąg wołają pit i import na górze zamknąłby cykl.
                from eliczydlo.moduly.kpir import usluga as usluga_kpir

                for przychod in usluga_kpir.przychody_dni(k, czesc):
                    udzial = _udzial(k, wspolnik_id, przychod.dzien)
                    if udzial is not None:
                        przychody.append(PrzychodDnia(przychod.dzien, przychod.kwota, *udzial))
            case Ksiega.KSIEGI_RACHUNKOWE:
                raise Odmowa(
                    KOD_KSIEGI,
                    "Program nie zna jeszcze przychodów z ksiąg rachunkowych według dni.",
                    "Policz zwolnienie z księgowym.",
                )
            case Ksiega.EWIDENCJA_RYCZALTU:
                ewidencja_ryczaltu = True
            case _ as nieznana:
                assert_never(nieznana)
    if ewidencja_ryczaltu:
        # Ewidencja już podaje kwoty po zmniejszeniach i po udziale, więc udział nie mnoży się drugi raz.
        for czesc_wpisu in czesci_wpisow(k, PytaniePrzychodu(okres, wspolnik_id)):
            if czesc_wpisu.zrodlo is ZrodloPrzychodu.DZIALALNOSC:
                przychody.append(PrzychodDnia(czesc_wpisu.data_uzyskania, czesc_wpisu.przychod, 1, 1))
    return tuple(przychody)


def _udzial(k: Kontekst, wspolnik_id: str | None, dzien: date) -> tuple[int, int] | None:
    # Dzień przed wejściem wspólnika do spółki nie ma jego udziału, więc nie wchodzi do jego przychodu.
    if wspolnik_id is None:
        return 1, 1
    wspolnik = next((w for w in k.firma.wspolnicy if w.id == wspolnik_id and w.okno.zawiera(dzien)), None)
    if wspolnik is None:
        return None
    return wspolnik.udzial_licznik, wspolnik.udzial_mianownik


def _kod_prawa(tytul: TytulZwolnienia) -> str | None:
    match tytul:
        case TytulZwolnienia.POWROT:
            return KOD_POWROT
        case TytulZwolnienia.RODZINA:
            return KOD_RODZINA
        case TytulZwolnienia.SENIOR:
            return KOD_SENIOR
        case TytulZwolnienia.PLATNICY:
            return None
        case _ as nieznany:
            assert_never(nieznany)


def _brak_platnikow() -> Odmowa:
    return Odmowa(
        KOD_BRAK_PLATNIKOW,
        "Nie wiadomo, ile przychodów zwolnili płatnicy.",
        "Wpisz kwotę z PIT-11 albo zero.",
        pole="zwolnione_u_platnikow",
    )


def _brak_tytulu() -> Odmowa:
    return Odmowa(
        KOD_BRAK_TYTULU,
        "Tego tytułu nie ma w tym roku.",
        "Wybierz tytuł, który jest zapisany.",
        pole="tytul",
    )


def _odmowa_z_brak(brak: Brak) -> Odmowa:
    return Odmowa(brak.kod, brak.komunikat, brak.co_dalej, przepisy=brak.przepisy)
