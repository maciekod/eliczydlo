"""Usługa remanentu likwidacyjnego VAT: pozycje ze spisu, podgląd i zapis rozliczenia w jednej transakcji.

Zapis stornuje dotychczasowe rozliczenie, a nowy wpis ewidencji powstaje w tej samej transakcji co obliczenie.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.kpir import usluga_dochod as kpir_dochod
from eliczydlo.moduly.kpir.dane_dochod import PozycjaZeSpisu
from eliczydlo.moduly.rdzen import usluga as rdzen_usluga
from eliczydlo.moduly.vat import baza_remanent as baza
from eliczydlo.moduly.vat import usluga_wpis
from eliczydlo.moduly.vat.dane_remanent import (
    DaneSpisu,
    PodgladRemanentu,
    PozycjaSpisu,
    RozliczonyRemanent,
    RozliczRemanent,
    StawkaTowaru,
)
from eliczydlo.moduly.vat.dane_wpis import KwotaPola, NowyWpis, RodzajWpisu
from eliczydlo.moduly.vat.reguly_remanent import KLUCZE_STAWEK, WYBOR_REMANENT
from eliczydlo.silnik import dziennik, potwierdzenie
from eliczydlo.silnik.baza.obliczenie import zapisz_obliczenie
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.transakcja import transakcja

KODY_ODMOW: tuple[str, ...] = (
    "vat.pozycje_niezgodne_ze_spisem",
    "vat.brak_stawki_pozycji",
)

# Kolumna ewidencji VAT dla podatku od towarów ze spisu z natury (art. 14 ust. 5).
_POLE_REMANENTU = "K_33"
_RODZAJ_OBLICZENIA = "vat_remanent"
_PREFIKS_DOWODU = "REMANENT-"
_POWOD_NOWEGO_ROZLICZENIA = "Rozliczono remanent ponownie."


def _stawka_z_spisu(k: Kontekst, dzien: date, stawka_vat: Decimal | None) -> StawkaTowaru | None:
    # Stawka ze spisu musi być dokładnie jedną z trzech stawek obowiązujących na dzień rozliczenia.
    if stawka_vat is None:
        return None
    for stawka, klucz in KLUCZE_STAWEK:
        if k.przepisy.wartosc(klucz, dzien).wartosc == stawka_vat:
            return stawka
    return None


def _pozycje(k: Kontekst, p: RozliczRemanent) -> tuple[PozycjaSpisu, ...]:
    spis: dict[str, PozycjaZeSpisu] | None = None
    if p.spis_id is not None:
        # Pozycje spisu i odpowiedzi muszą się zgadzać co do numeru, inaczej rozliczenie liczy inne towary niż spis.
        spis = {str(poz.id): poz for poz in kpir_dochod.spis_z_pozycjami(k, p.spis_id).pozycje}
        if sorted(str(s.pozycja_id) for s in p.stawki) != sorted(spis):
            raise Odmowa(
                kod="vat.pozycje_niezgodne_ze_spisem",
                komunikat="Lista towarów różni się od spisu z natury.",
                co_dalej="Uzupełnij odpowiedzi dla każdej pozycji spisu.",
                pole="stawki",
            )
    wynik: list[PozycjaSpisu] = []
    for numer, s in enumerate(p.stawki):
        stawka = s.stawka
        if stawka is None and spis is not None:
            stawka = _stawka_z_spisu(k, p.dzien, spis[str(s.pozycja_id)].stawka_vat)
        if stawka is None:
            raise Odmowa(
                kod="vat.brak_stawki_pozycji",
                komunikat="Pozycja spisu nie ma stawki VAT 23 %, 8 % ani 5 %.",
                co_dalej="Wybierz stawkę dla tego towaru.",
                pole=f"stawki.{numer}.stawka",
            )
        wynik.append(
            PozycjaSpisu(
                id=str(s.pozycja_id),
                wartosc_na_dzien_spisu=s.wartosc_na_dzien_spisu,
                stawka=stawka,
                bylo_odliczenie=s.bylo_odliczenie,
            )
        )
    return tuple(wynik)


def _zawieszona(k: Kontekst, dzien: date) -> bool:
    return any(okno.zawiera(dzien) for okno in rdzen_usluga.zawieszenia(k, Okres(dzien, dzien)))


def _dane(k: Kontekst, p: RozliczRemanent) -> DaneSpisu:
    return DaneSpisu(
        powod=p.powod,
        pozycje=_pozycje(k, p),
        wniosek_ceidg=p.wniosek_ceidg,
        zawieszona=_zawieszona(k, p.dzien),
        ostatnia_czynnosc=p.ostatnia_czynnosc,
    )


def _licz(k: Kontekst, p: RozliczRemanent) -> Obliczenie:
    return policz(WYBOR_REMANENT, _dane(k, p), cechy=k.firma.na_dzien(p.dzien), na_dzien=p.dzien, przepisy=k.przepisy)


def _bool(o: Obliczenie, klucz: str) -> bool:
    wartosc = o.ustalenie(klucz).wartosc
    if not isinstance(wartosc, bool):
        raise ValueError(f"Ustalenie {klucz} nie jest prawdą albo fałszem.")
    return wartosc


def _data(o: Obliczenie, klucz: str) -> date:
    wartosc = o.ustalenie(klucz).wartosc
    if not isinstance(wartosc, date):
        raise ValueError(f"Ustalenie {klucz} nie jest datą.")
    return wartosc


def _tekst(o: Obliczenie, klucz: str) -> str:
    wartosc = o.ustalenie(klucz).wartosc
    if not isinstance(wartosc, str):
        raise ValueError(f"Ustalenie {klucz} nie jest tekstem.")
    return wartosc


def _podglad(k: Kontekst, o: Obliczenie) -> PodgladRemanentu:
    stornowane = baza.czynne_remanenty(k.conn)
    podatek = o.kwota("podatek").wartosc
    if not _bool(o, "obowiazek"):
        return PodgladRemanentu(
            podstawa=Decimal(0),
            podatek=podatek,
            obowiazek=False,
            dzien_opodatkowania=None,
            miejsce=None,
            stornowane=stornowane,
        )
    return PodgladRemanentu(
        podstawa=o.kwota("podstawa").wartosc,
        podatek=podatek,
        obowiazek=True,
        dzien_opodatkowania=_data(o, "dzien_opodatkowania"),
        miejsce=_tekst(o, "miejsce_wykazania"),
        stornowane=stornowane,
    )


def podglad_rozlicz_remanent(k: Kontekst, p: RozliczRemanent) -> PodgladRemanentu:
    # Bez zapisu: doradca i spis liczą tą samą funkcją co zapis, więc pokazują dokładnie to, co trafi do ewidencji.
    return _podglad(k, _licz(k, p))


def _wpisz(k: Kontekst, dzien: date, podatek: Decimal) -> int:
    zapisany = usluga_wpis.dodaj_wpis(
        k,
        NowyWpis(
            rodzaj=RodzajWpisu.WEWNETRZNY,
            okres=Okres.miesiac(dzien.year, dzien.month),
            dowod=f"{_PREFIKS_DOWODU}{dzien:%Y-%m-%d}",
            data_wystawienia=dzien,
            data_sprzedazy=None,
            data_obowiazku=dzien,
            data_wplywu=None,
            nr_ksef=None,
            off=False,
            bfk=False,
            typ_dokumentu=None,
            faktura_sprzedazy_id=None,
            faktura_zakupu_id=None,
            kraj=None,
            nr_kontrahenta=None,
            nazwa_kontrahenta=None,
            waluta="PLN",
            kwota_wal=None,
            kurs=None,
            tabela_nbp=None,
            stawka=None,
            wartosc=None,
            ilosc=None,
            opis=None,
            prawo_do_odliczenia=None,
            proporcja=None,
            srodek_trwaly=None,
            podatek_dokumentu=None,
            udzial_pojazdu=None,
            kasowa=False,
            nabywca_czynny=None,
            tp=False,
            powod_braku_vat=None,
            data_powrotu=None,
            call_off_id=None,
            wylaczenie_id=None,
            kwoty=(KwotaPola(_POLE_REMANENTU, podatek),),
            oznaczenia=("WEW",),
        ),
    )
    return zapisany.id


def rozlicz_remanent(k: Kontekst, p: RozliczRemanent) -> RozliczonyRemanent:
    with transakcja(k.conn):
        o = _licz(k, p)
        podglad = _podglad(k, o)
        potwierdzenie.sprawdz(k, podglad)
        obliczenie_id = zapisz_obliczenie(
            k.conn, o, rodzaj=_RODZAJ_OBLICZENIA, okres=Okres(p.dzien, p.dzien), teraz=k.zegar.teraz()
        )
        for stare_id in podglad.stornowane:
            usluga_wpis.stornuj_wpis(k, stare_id, _POWOD_NOWEGO_ROZLICZENIA)
        dzien = podglad.dzien_opodatkowania
        wpis_id: int | None = None
        # Podatek zero nie daje wpisu do ewidencji, ale stare rozliczenie i tak zostaje wystornowane.
        if dzien is not None and podglad.podatek != 0:
            wpis_id = _wpisz(k, dzien, podglad.podatek)
        dziennik.zapisz(k, "vat.remanent_rozlicz", "obliczenie_zapisane", obliczenie_id, None, podglad)
    return RozliczonyRemanent(obliczenie_id=obliczenie_id, obliczenie=o, wpis_id=wpis_id)
