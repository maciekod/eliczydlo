"""Składki do odliczenia: kwoty z wpłat ZUS, kwot wpisanych, oświadczeń i ksiąg, oraz zapisy tych kwot i odpowiedzi."""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.kpir import usluga_dochod
from eliczydlo.moduly.kpir.dane_dochod import PrzychodyIKoszty
from eliczydlo.moduly.ksiegi import usluga_podatek
from eliczydlo.moduly.pit.dane_skladki import (
    CofnijSkladke,
    CofnijWymiane,
    DaneSpolecznych,
    DaneZdrowotnej,
    KodSkladki,
    ZapiszSkladki,
    ZapiszWymiane,
)
from eliczydlo.moduly.rdzen import usluga_osoby, usluga_zapisy
from eliczydlo.moduly.rdzen.dane_zapisy import KwotaWpisana
from eliczydlo.moduly.zus.dane_kartoteka import RodzajSkladki
from eliczydlo.moduly.zus.dane_zdrowotna import PytanieWplat
from eliczydlo.moduly.zus.usluga_wplaty import skladki_zaplacone
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres

# Kwoty składek wpisuje się z tym rodzajem, a odpowiedź o wymianę informacji z tym oświadczeniem.
RODZAJ_KWOT = "pit.skladki"
RODZAJ_WYMIANY = "pit.skladki_wymiana"
KOD_WYMIANY = "ust_13c"
ZRODLO_WPISU = "pit"


def dane_skladek(k: Kontekst, okres: Okres, wspolnik_id: str | None) -> tuple[DaneSpolecznych, DaneZdrowotnej]:
    # Składki liczy się od 1 stycznia do dnia liczenia. Wpłata w grudniu za listopad wchodzi do roku zapłaty.
    od_poczatku_roku = Okres(Okres.rok(okres.do.year).od, okres.do)
    osoba_id = _osoba(k, wspolnik_id)
    wplaty = skladki_zaplacone(
        k, PytanieWplat(wspolnik_id=wspolnik_id, zaplacone=od_poczatku_roku, naleznosc=None)
    )
    wlasne = _suma(s.kwota for s in wplaty if s.rodzaj is RodzajSkladki.SPOLECZNE and s.osoba_id is None)
    wspolpracujace = _suma(
        s.kwota for s in wplaty if s.rodzaj is RodzajSkladki.SPOLECZNE and s.osoba_id is not None
    )
    zdrowotna = _suma(s.kwota for s in wplaty if s.rodzaj is RodzajSkladki.ZDROWOTNA)

    kwoty = usluga_zapisy.kwoty_wpisane(k, RODZAJ_KWOT, od_poczatku_roku, osoba_id)
    odpowiedz = usluga_zapisy.oswiadczenie(k, RODZAJ_WYMIANY, KOD_WYMIANY, Okres.rok(okres.do.year), osoba_id)

    licznik, mianownik = _udzial(k, wspolnik_id, okres.do)
    przychody = _przychody(k, od_poczatku_roku, k.firma.na_dzien(okres.do).ksiega)
    spoleczne_w_kosztach = _udzial_kwoty(przychody.w_tym_spoleczne_wlasciciela, licznik, mianownik)
    zdrowotna_w_kosztach = _udzial_kwoty(przychody.w_tym_zdrowotna_wlasciciela, licznik, mianownik)

    spoleczne = DaneSpolecznych(
        wlasne=wlasne,
        za_wspolpracujacych=wspolpracujace,
        zagraniczne=_kod(kwoty, KodSkladki.ZAGRANICZNE),
        zagraniczne_wylaczone=_kod(kwoty, KodSkladki.ZAGRANICZNE_WYLACZONE),
        wymiana_informacji=None if odpowiedz is None else odpowiedz.wartosc == "tak",
        od_dochodu_zwolnionego=_kod(kwoty, KodSkladki.OD_DOCHODU_ZWOLNIONEGO),
        juz_rozliczone=spoleczne_w_kosztach + _kod(kwoty, KodSkladki.SPOLECZNE_INNA_FORMA),
        zwrocone=_kod(kwoty, KodSkladki.SPOLECZNE_ZWROCONE),
    )
    zdrowotne = DaneZdrowotnej(
        zaplacone=zdrowotna + _kod(kwoty, KodSkladki.ZDROWOTNA_INNE_DZIALALNOSCI),
        w_kosztach=zdrowotna_w_kosztach + _kod(kwoty, KodSkladki.ZDROWOTNA_INNE_KOSZTY),
        odliczone_przy_innej_formie=_kod(kwoty, KodSkladki.ZDROWOTNA_INNA_FORMA),
        zwrocone=_kod(kwoty, KodSkladki.ZDROWOTNA_ZWROCONA),
    )
    return spoleczne, zdrowotne


def miesiac_okres(miesiac: str) -> Okres:
    try:
        poczatek = date.fromisoformat(f"{miesiac}-01")
    except ValueError as blad:
        raise Odmowa(
            kod="pit.miesiac_zly",
            komunikat="Miesiąc wpisz w formacie RRRR-MM.",
            co_dalej="Wpisz miesiąc, np. 2026-03.",
            pole="miesiac",
        ) from blad
    koniec = calendar.monthrange(poczatek.year, poczatek.month)[1]
    return Okres(poczatek, date(poczatek.year, poczatek.month, koniec))


def zapisz_skladke(k: Kontekst, p: ZapiszSkladki) -> int:
    if p.kwota < 0:
        raise Odmowa(
            kod="pit.skladki_ujemne",
            komunikat="Kwota składki nie może być ujemna.",
            co_dalej="Popraw kwotę.",
            pole="kwota",
        )
    return usluga_zapisy.wpisz_kwote(
        k, RODZAJ_KWOT, p.kod.value, miesiac_okres(p.miesiac), p.kwota, ZRODLO_WPISU, _osoba(k, p.wspolnik_id)
    )


def cofnij_skladke(k: Kontekst, p: CofnijSkladke) -> None:
    usluga_zapisy.cofnij_kwote(k, p.id, p.powod)


def cofnij_wymiane(k: Kontekst, p: CofnijWymiane) -> None:
    usluga_zapisy.cofnij_oswiadczenie(k, p.id, p.powod)


def zapisz_wymiane(k: Kontekst, p: ZapiszWymiane) -> int:
    wartosc = "tak" if p.odpowiedz else "nie"
    return usluga_zapisy.zapisz_oswiadczenie(
        k, RODZAJ_WYMIANY, KOD_WYMIANY, Okres.rok(p.rok), wartosc, k.zegar.dzis(), _osoba(k, p.wspolnik_id)
    )


def _osoba(k: Kontekst, wspolnik_id: str | None) -> int | None:
    if wspolnik_id is None:
        return None
    osoba_id = usluga_osoby.osoba_wspolnika(k, wspolnik_id)
    if osoba_id is None:
        raise Odmowa(
            kod="firma.brak_wspolnika",
            komunikat="Nie ma wspólnika o tym numerze.",
            co_dalej="Wybierz wspólnika z listy.",
            pole="wspolnik_id",
        )
    return osoba_id


def _udzial(k: Kontekst, wspolnik_id: str | None, dzien: date) -> tuple[int, int]:
    if wspolnik_id is None:
        return 1, 1
    for wspolnik in k.firma.wspolnicy:
        if wspolnik.id == wspolnik_id and wspolnik.okno.zawiera(dzien):
            return wspolnik.udzial_licznik, wspolnik.udzial_mianownik
    raise Odmowa(
        kod="firma.brak_wspolnika",
        komunikat="Wspólnik nie ma udziału na ten dzień.",
        co_dalej="Dopisz wspólnika, którego okres obejmuje ten dzień.",
        pole="wspolnik_id",
    )


def _przychody(k: Kontekst, okres: Okres, ksiega: Ksiega) -> PrzychodyIKoszty:
    if ksiega is Ksiega.KPIR:
        return usluga_dochod.przychody_i_koszty(k, okres)
    return usluga_podatek.przychody_i_koszty(k, okres)


def _udzial_kwoty(kwota: Decimal | None, licznik: int, mianownik: int) -> Decimal:
    if kwota is None:
        # Wpis bez oznaczenia nie mówi, czy to składka społeczna, czy zdrowotna, więc nie da się go odliczyć.
        raise Odmowa(
            kod="kpir.wpis_bez_oznaczenia",
            komunikat="Jest wpis bez oznaczenia, więc nie wiadomo, które składki były w kosztach.",
            co_dalej="Zaznacz, czy wpis to składka społeczna albo zdrowotna właściciela.",
            pole="wpis_id",
        )
    # Udział liczy się bez zaokrąglenia, bo przepis nie określa końcówek przy tym odliczeniu.
    return kwota * Decimal(licznik) / Decimal(mianownik)


def _kod(kwoty: tuple[KwotaWpisana, ...], kod: KodSkladki) -> Decimal:
    return _suma(w.kwota for w in kwoty if w.kod == kod.value)


def _suma(kwoty: Iterable[Decimal]) -> Decimal:
    return sum(kwoty, Decimal(0))
