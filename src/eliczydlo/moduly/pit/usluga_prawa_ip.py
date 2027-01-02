"""Ewidencja IP Box: kartoteka praw, zapisy przychodów, kosztów i wskaźnika nexus, wyniki roku i uwagi wobec ksiąg."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.ksiegi.usluga_podatek import obroty_praw_ip
from eliczydlo.moduly.pit import baza
from eliczydlo.moduly.pit.dane_ipbox import (
    CzescPrawa,
    DodajPrawo,
    DodajZapisIp,
    EwidencjaIp,
    KwotyPrawa,
    PokazEwidencjeIp,
    PowodUtraty,
    PrawoIp,
    RodzajPrawa,
    RodzajZapisuIp,
    StornujZapisIp,
    TytulPrawa,
    Ujecie,
    WierszIp,
    ZakonczPrawo,
)
from eliczydlo.moduly.pit.dane_ulgi import OknoUdzialu
from eliczydlo.moduly.pit.reguly_ipbox import IP_BOX
from eliczydlo.silnik import dziennik
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import kwota_tekst, na_grosze, z_groszy
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.transakcja import transakcja, wymagaj_aktywnej

KODY_ODMOW: tuple[str, ...] = (
    "pit.ip_prawo_bez_br",
    "pit.ip_koszt_posredni",
    "pit.ip_brak_zrodla",
    "pit.ip_zrodlo_bez_przychodu",
    "pit.ip_przed_poczatkiem",
    "pit.ip_bez_zwiazku",
    "pit.ip_brak_prawa",
    "pit.ip_prawo_zakonczone",
    "pit.ip_kwota_niedodatnia",
    "pit.ip_brak_zapisu",
)

_BEZ_BR = (
    "pit.ip_prawo_bez_br",
    "Prawo musi pochodzić z własnych prac badawczo-rozwojowych.",
    "Bez tych prac dochód rozlicza się na zwykłych zasadach.",
)
_KOSZT_POSREDNI = (
    "pit.ip_koszt_posredni",
    "Do wskaźnika wchodzą tylko koszty związane bezpośrednio z prawem.",
    "Odsetki, opłaty finansowe i koszty nieruchomości zapisz jako zwykły koszt.",
)
_BRAK_ZRODLA = (
    "pit.ip_brak_zrodla",
    "Wybierz, skąd pochodzi przychód.",
    "To licencja, sprzedaż prawa, cena produktu albo odszkodowanie.",
)
_ZRODLO_BEZ_PRZYCHODU = (
    "pit.ip_zrodlo_bez_przychodu",
    "Źródło podaje się tylko przy przychodzie.",
    "Usuń źródło albo zmień rodzaj zapisu na przychód.",
)
_PRZED_POCZATKIEM = (
    "pit.ip_przed_poczatkiem",
    "Przychód jest sprzed początku prawa.",
    "Sprawdź datę przychodu albo datę początku prawa.",
)
_BEZ_ZWIAZKU = (
    "pit.ip_bez_zwiazku",
    "Tylko zgłoszone prawo można zakończyć odmową albo wycofaniem.",
    "Dla uzyskanego prawa zostaw ewidencję bez zmian.",
)
_BRAK_PRAWA = (
    "pit.ip_brak_prawa",
    "Tego prawa nie ma w ewidencji albo jest wycofane.",
    "Wybierz prawo z listy.",
)
_PRAWO_ZAKONCZONE = (
    "pit.ip_prawo_zakonczone",
    "Prawo ma już dzień utraty.",
    "Zakończenie wpisano wcześniej, nie zmienia się go.",
)
_KWOTA_NIEDODATNIA = (
    "pit.ip_kwota_niedodatnia",
    "Kwota zapisu musi być większa od zera.",
    "Wpisz kwotę z dokumentu. Zwrot zapisz stornem.",
)
_BRAK_ZAPISU = (
    "pit.ip_brak_zapisu",
    "Tego zapisu nie ma albo już go stornowano.",
    "Wybierz zapis z ewidencji.",
)

_NEXUS = (RodzajZapisuIp.NEXUS_A, RodzajZapisuIp.NEXUS_B, RodzajZapisuIp.NEXUS_C, RodzajZapisuIp.NEXUS_D)


def _prawo(w: baza.WierszPrawaIp) -> PrawoIp:
    id_, nazwa, rodzaj, tytul, ujecie, poczatek, utrata = w
    return PrawoIp(
        id=id_,
        nazwa=nazwa,
        rodzaj=RodzajPrawa[rodzaj.upper()],
        tytul=TytulPrawa[tytul.upper()],
        ujecie=Ujecie[ujecie.upper()],
        dzien_poczatku=date.fromisoformat(poczatek),
        dzien_utraty=None if utrata is None else date.fromisoformat(utrata),
    )


def _sprawdz_forme(k: Kontekst, dzien: date) -> None:
    # Formę firmy ocenia tabela IP Box, żeby ekran, CLI i ta usługa dostawały tę samą odmowę.
    dostepnosc = IP_BOX.dostepnosc(k.firma.na_dzien(dzien), dzien)
    if dostepnosc.odmowa is not None:
        o = dostepnosc.odmowa
        raise Odmowa(o.kod, o.komunikat, o.co_dalej, przepisy=o.przepisy)


def prawa_ip(k: Kontekst) -> tuple[PrawoIp, ...]:
    return tuple(_prawo(w) for w in baza.prawa_ip(k.conn))


def dodaj_prawo(k: Kontekst, p: DodajPrawo) -> int:
    if not p.wytworzone_w_br:
        raise Odmowa(*_BEZ_BR)
    _sprawdz_forme(k, p.dzien_poczatku)
    with transakcja(k.conn):
        wymagaj_aktywnej(k.conn, "pit.ip_prawo_dodaj")
        prawo_id = baza.dodaj_prawo_ip(
            k.conn,
            nazwa=p.nazwa,
            rodzaj=p.rodzaj.name.lower(),
            tytul=p.tytul.name.lower(),
            ujecie=p.ujecie.name.lower(),
            wytworzone_w_br=p.wytworzone_w_br,
            dzien_poczatku=p.dzien_poczatku,
            teraz=k.zegar.teraz(),
        )
        dziennik.zapisz(k, "pit.ip_prawo_dodaj", "ip_prawo", prawo_id, None, p)
    return prawo_id


def zakoncz_prawo(k: Kontekst, p: ZakonczPrawo) -> None:
    prawo = baza.czynne_prawo_ip(k.conn, p.prawo_id)
    if prawo is None:
        raise Odmowa(*_BRAK_PRAWA)
    if prawo[6] is not None:
        raise Odmowa(*_PRAWO_ZAKONCZONE)
    # Wycofanie i odmowa dotyczą tylko zgłoszenia, bo uzyskane prawo nie ma już czego zgłaszać.
    zgloszone = prawo[3] == TytulPrawa.EKSPEKTATYWA.name.lower()
    if p.powod in (PowodUtraty.WYCOFANIE, PowodUtraty.ODMOWA) and not zgloszone:
        raise Odmowa(*_BEZ_ZWIAZKU)
    with transakcja(k.conn):
        wymagaj_aktywnej(k.conn, "pit.ip_prawo_zakoncz")
        baza.zakoncz_prawo_ip(k.conn, p.prawo_id, p.dzien, p.powod.name.lower())
        dziennik.zapisz(k, "pit.ip_prawo_zakoncz", "ip_prawo", p.prawo_id, None, p)


def dodaj_zapis(k: Kontekst, p: DodajZapisIp) -> int:
    prawo = baza.czynne_prawo_ip(k.conn, p.prawo_id)
    if prawo is None:
        raise Odmowa(*_BRAK_PRAWA)
    if p.kwota <= 0:
        raise Odmowa(*_KWOTA_NIEDODATNIA)
    if p.rodzaj in _NEXUS and p.bezposredni is not True:
        raise Odmowa(*_KOSZT_POSREDNI)
    if p.rodzaj is RodzajZapisuIp.PRZYCHOD:
        if p.zrodlo is None:
            raise Odmowa(*_BRAK_ZRODLA)
        if p.data < date.fromisoformat(prawo[5]):
            raise Odmowa(*_PRZED_POCZATKIEM)
    elif p.zrodlo is not None:
        raise Odmowa(*_ZRODLO_BEZ_PRZYCHODU)
    with transakcja(k.conn):
        wymagaj_aktywnej(k.conn, "pit.ip_zapis_dodaj")
        zapis_id = baza.dodaj_zapis_ip(
            k.conn,
            prawo_id=p.prawo_id,
            data=p.data,
            rodzaj=p.rodzaj.name.lower(),
            zrodlo=None if p.zrodlo is None else p.zrodlo.name.lower(),
            kwota_gr=na_grosze(p.kwota),
            opis=p.opis,
            teraz=k.zegar.teraz(),
        )
        dziennik.zapisz(k, "pit.ip_zapis_dodaj", "ip_zapis", zapis_id, None, p)
    return zapis_id


def storno_zapisu(k: Kontekst, p: StornujZapisIp) -> int:
    if not baza.zapis_ip_czynny(k.conn, p.zapis_id):
        raise Odmowa(*_BRAK_ZAPISU)
    with transakcja(k.conn):
        wymagaj_aktywnej(k.conn, "pit.ip_zapis_stornuj")
        storno_id = baza.storno_zapis_ip(k.conn, p.zapis_id, p.powod, k.zegar.teraz())
        dziennik.zapisz(k, "pit.ip_zapis_stornuj", "ip_zapis", storno_id, None, p, powod=p.powod)
    return storno_id


def kwoty_prawa(k: Kontekst, prawo_id: int, rok: int, okna: tuple[OknoUdzialu, ...]) -> KwotyPrawa:
    koniec = date(rok, 12, 31)
    # Wskaźnik nexus liczy od początku prac do końca roku, a przychód i koszt tylko w oknach udziału.
    zapisy = [z for z in baza.czynne_zapisy_ip(k.conn, koniec) if z[1] == prawo_id]

    def suma(rodzaj: str, okno: Okno | None) -> Decimal:
        gr = sum(
            z[5]
            for z in zapisy
            if z[3] == rodzaj and (okno is None or okno.zawiera(date.fromisoformat(z[2])))
        )
        return z_groszy(gr)

    czesci = tuple(
        CzescPrawa(
            przychod=suma("przychod", o.okno),
            koszt=suma("koszt", o.okno),
            udzial_licznik=o.licznik,
            udzial_mianownik=o.mianownik,
        )
        for o in okna
    )
    return KwotyPrawa(
        czesci=czesci,
        nexus_a=suma("nexus_a", None),
        nexus_b=suma("nexus_b", None),
        nexus_c=suma("nexus_c", None),
        nexus_d=suma("nexus_d", None),
    )


def _ksiegi_rachunkowe(k: Kontekst, rok: int) -> bool:
    return k.firma.na_dzien(date(rok, 12, 31)).ksiega is Ksiega.KSIEGI_RACHUNKOWE


def ewidencja_ip(k: Kontekst, p: PokazEwidencjeIp) -> EwidencjaIp:
    okno = OknoUdzialu(Okno(date(p.rok, 1, 1), date(p.rok, 12, 31)), 1, 1)
    konta = {o.prawo_id: o for o in obroty_praw_ip(k, Okres.rok(p.rok))} if _ksiegi_rachunkowe(k, p.rok) else None
    wiersze: list[WierszIp] = []
    uwagi: list[str] = []
    for prawo in prawa_ip(k):
        kwoty = kwoty_prawa(k, prawo.id, p.rok, (okno,))
        przychod = sum((c.przychod for c in kwoty.czesci), Decimal(0))
        koszt = sum((c.koszt for c in kwoty.czesci), Decimal(0))
        nexus = kwoty.nexus_a + kwoty.nexus_b + kwoty.nexus_c + kwoty.nexus_d
        wiersze.append(
            WierszIp(id=prawo.id, nazwa=prawo.nazwa, przychod=przychod, koszt=koszt, dochod=przychod - koszt, nexus=nexus)
        )
        if konta is None:
            continue
        o = konta.get(prawo.id)
        if o is None:
            uwagi.append(f"{prawo.nazwa} nie ma kont w księgach. Załóż je operacją Konta prawa IP.")
        elif (o.przychody, o.koszty) != (przychod, koszt):
            uwagi.append(
                f"{prawo.nazwa}: w ewidencji przychody {kwota_tekst(przychod)} zł i koszty {kwota_tekst(koszt)} zł, "
                f"a na kontach {kwota_tekst(o.przychody)} zł i {kwota_tekst(o.koszty)} zł. "
                "Popraw zapis, w którym jest błąd."
            )
    return EwidencjaIp(wiersze=tuple(wiersze), uwagi=tuple(uwagi))
