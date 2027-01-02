"""Odczyty podatkowe z ksiąg na prawdziwej bazie: przykłady 16.7 do 16.12 z opisu kroku N08-1-16.

Wartości oczekiwane przepisano z opisu. Kod nie jest używany do ich wyliczenia.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.ksiegi import usluga, usluga_podatek
from eliczydlo.moduly.ksiegi.dane_dekret import PozycjaDekretu, RodzajDowodu, StornujDekret, Strona, ZapiszDekret
from eliczydlo.moduly.ksiegi.dane_dekretacja import DekretSprzedazy, DekretZaliczki, KwotaKonta
from eliczydlo.moduly.ksiegi.dane_konto import WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_podatek import RozniceKsiag, ZalozKontaPrawaIp, ZapiszRozniceKsiag
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy
from tests.moduly.faktury import fabryka_faktur as fab

PRZEPISY = wczytaj()
_ZEGAR = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)
_DZIEN = date(2027, 3, 10)
NIP = "1234563218"
KONTO_KONTRAHENTA = f"200.{NIP}"
KONTO_ZALICZEK = f"201.{NIP}"
_JDG = Cechy(
    forma=Forma.JDG,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.SKALA,
    vat=StatusVat.CZYNNY,
)


@pytest.fixture
def firma(tmp_path: Path) -> Iterator[Callable[..., Kontekst]]:
    conn = baza_testowa(tmp_path / "firma.sqlite")

    def otworz(*lata: int) -> Kontekst:
        f = Firma(
            id="firma-jdg",
            nazwa="Firma testowa",
            okresy=(OkresCech(okno=Okno(date(2026, 1, 1), None), cechy=_JDG),),
        )
        k = dataclasses.replace(kontekst_testowy(conn), firma=f, przepisy=PRZEPISY, zegar=Zegar(_ZEGAR))
        usluga.wczytaj_plan_wzorcowy(k, WczytajPlanWzorcowy())
        for rok in lata:
            usluga.otworz_okres(
                k, OtworzOkres(str(rok), date(rok, 1, 1), date(rok, 12, 31), RodzajOkresu.ZWYKLY, None, None)
            )
        return k

    yield otworz
    conn.close()


def _poz(konto: str, strona: Strona, kwota: str) -> PozycjaDekretu:
    return PozycjaDekretu(konto=konto, strona=strona, kwota=Decimal(kwota))


def _zapisz(k: Kontekst, data: date, numer: str, pozycje: tuple[PozycjaDekretu, ...]) -> int:
    p = ZapiszDekret(
        data_operacji=data,
        data_ujecia=data,
        rodzaj_dowodu=RodzajDowodu.ZEWNETRZNY_OBCY,
        numer_dowodu=numer,
        data_dowodu=None,
        opis=f"Dekret {numer}",
        osoba_odpowiedzialna="Anna",
        pozycje=pozycje,
    )
    return usluga.zapisz_dekret(k, p).id


def _roznice(**zmiany: Decimal) -> RozniceKsiag:
    zero = Decimal(0)
    bazowe = RozniceKsiag(zero, zero, zero, zero, zero, zero, zero, zero)
    return dataclasses.replace(bazowe, **zmiany)


def _wpis(miesiac: Okres, roznice: RozniceKsiag, spoleczne: str = "0", zdrowotna: str = "0") -> ZapiszRozniceKsiag:
    return ZapiszRozniceKsiag(
        miesiac=miesiac,
        roznice=roznice,
        zbycie_przychod=Decimal(0),
        zbycie_koszt=Decimal(0),
        spoleczne_wlasciciela=Decimal(spoleczne),
        zdrowotna_wlasciciela=Decimal(zdrowotna),
    )


def _dane_161(k: Kontekst, spoleczne: str = "0", zdrowotna: str = "0") -> None:
    """Dane przykładu 16.1: przychód ksiąg 100 000, koszty ksiąg 60 000 i różnice z opisu, styczeń 2027."""
    _zapisz(k, date(2027, 1, 10), "FV 1", (_poz("130", Strona.WN, "100000"), _poz("700", Strona.MA, "100000")))
    _zapisz(k, date(2027, 1, 15), "KP 1", (_poz("402", Strona.WN, "60000"), _poz("130", Strona.MA, "60000")))
    usluga_podatek.zapisz_roznice(
        k,
        _wpis(
            Okres.miesiac(2027, 1),
            _roznice(
                przychody_zwolnione=Decimal("1000"),
                przychody_nieopodatkowane_w_roku=Decimal("2000"),
                przychody_z_ksiag_lat_ubieglych=Decimal("500"),
                przychody_spoza_ksiag=Decimal("300"),
                koszty_trwale_nkup=Decimal("4000"),
                koszty_nkup_w_roku=Decimal("1500"),
                koszty_z_ksiag_lat_ubieglych=Decimal("700"),
                koszty_spoza_ksiag=Decimal("200"),
            ),
            spoleczne=spoleczne,
            zdrowotna=zdrowotna,
        ),
    )


def _kontrahent(k: Kontekst) -> int:
    kursor = k.conn.execute(
        "INSERT INTO kontrahent (nip, identyfikator, nazwa, adres, utworzono) VALUES (?, ?, ?, ?, ?)",
        (NIP, f"PL{NIP}", "Kontrahent Próbny", "ul. Testowa 1", "2026-12-30T09:00:00.000Z"),
    )
    return int(kursor.lastrowid or 0)


def _faktura(k: Kontekst, numer: str, nr: int, *, seria: str = "FV", rodzaj: str = "VAT") -> int:
    return fab.faktura(
        k.conn,
        numer=numer,
        nr=nr,
        data_wystawienia=_DZIEN,
        sposob="KSEF",
        seria=seria,
        rodzaj=rodzaj,
        koryguje_id=None,
    )


def _zaliczka_z_faktura(k: Kontekst, kontrahent: int) -> int:
    # Zaliczka 1230,00 brutto z VAT 230,00 wpłacona na konto 130, jak w przykładzie 15.3.
    zal = _faktura(k, "ZAL 1", 1, seria="ZAL", rodzaj="ZAL")
    usluga.zadekretuj_zaliczke(
        k,
        DekretZaliczki(
            faktura_id=zal,
            dokument_id=None,
            numer=f"ZAL {zal}",
            data_operacji=_DZIEN,
            data_ujecia=_DZIEN,
            data_dowodu=_DZIEN,
            opis="Zaliczka",
            osoba_odpowiedzialna="Anna",
            kontrahent_id=kontrahent,
            brutto=Decimal("1230.00"),
            vat=Decimal("230.00"),
            konta_srodkow=(KwotaKonta("130", Decimal("1230.00")),),
        ),
    )
    return zal


# Przykład 16.7: styczeń i luty, różnice tylko za styczeń. Brak lutego odmawia, po wpisie zer suma dwóch miesięcy.
def test_16_7_brak_wpisu_za_luty_odmawia_a_po_wpisie_sumuje(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    usluga_podatek.zapisz_roznice(
        k, _wpis(Okres.miesiac(2027, 1), _roznice(przychody_zwolnione=Decimal("1000")))
    )
    dwa_miesiace = Okres(date(2027, 1, 1), date(2027, 2, 28))
    with pytest.raises(Odmowa) as blad:
        usluga_podatek.dochod_podatkowy(k, dwa_miesiace)
    assert blad.value.kod == "ksiegi.brak_roznic_podatkowych"
    assert blad.value.pole == "okres"
    assert "2027-02" in blad.value.komunikat

    usluga_podatek.zapisz_roznice(k, _wpis(Okres.miesiac(2027, 2), _roznice()))
    wynik = usluga_podatek.dochod_podatkowy(k, dwa_miesiace)
    assert wynik.kwota("przychody_zwolnione").wartosc == Decimal("1000")


# Przykład 16.8: przychody i koszty odcinka po 16.1, składki właściciela 1100 i 400.
def test_16_8_przychody_i_koszty_po_przykladzie_161(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    _dane_161(k, spoleczne="1100", zdrowotna="400")
    p = usluga_podatek.przychody_i_koszty(k, Okres.miesiac(2027, 1))
    assert (p.przychod, p.koszty) == (Decimal("97800"), Decimal("55400"))
    assert (p.w_tym_spoleczne_wlasciciela, p.w_tym_zdrowotna_wlasciciela) == (Decimal("1100"), Decimal("400"))
    assert (p.roznica_remanentu, p.w_tym_przychody_kasowe, p.w_tym_koszty_kasowe) == (
        Decimal(0),
        Decimal(0),
        Decimal(0),
    )


# Przykład 16.9: zaliczka 15.3 i faktura końcowa 15.4 w jednym roku: 10 000 + 230 + 2070 = 12 300.
def test_16_9_zaliczka_i_koncowa_w_roku(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    kontrahent = _kontrahent(k)
    zal = _zaliczka_z_faktura(k, kontrahent)
    koncowa = _faktura(k, "FV 2", 2)
    usluga.zadekretuj_sprzedaz(
        k,
        DekretSprzedazy(
            faktura_id=koncowa,
            dokument_id=None,
            numer=f"FV {koncowa}",
            data_operacji=_DZIEN,
            data_ujecia=_DZIEN,
            data_dowodu=_DZIEN,
            opis="Sprzedaż usług",
            osoba_odpowiedzialna="Anna",
            kontrahent_id=kontrahent,
            termin=date(2027, 4, 9),
            przychody=(KwotaKonta("700", Decimal("10000.00")),),
            vat=Decimal("2070.00"),
            brutto_waluty=None,
            kurs=None,
            zaliczki=(zal,),
            koryguje_faktura_id=None,
        ),
    )
    assert usluga_podatek.przychody_z_vat(k, Okres.rok(2027)) == Decimal("12300")


# Przykład 16.9, drugi wariant: sama zaliczka daje VAT 230 w roku wpłaty.
def test_16_9_sama_zaliczka_to_vat_230(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    _zaliczka_z_faktura(k, _kontrahent(k))
    assert usluga_podatek.przychody_z_vat(k, Okres.rok(2027)) == Decimal("230")


# Przykład 16.10: konto 700.IP3 ma przychód 4000 i 1000 z dekretu, który stornowano, koszt 402.IP3 800.
def test_16_10_prawo_ip_przychod_po_stornie_i_koszt(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    usluga_podatek.zaloz_konta_prawa_ip(
        k, ZalozKontaPrawaIp(prawo_id=3, nazwa="Prawo 3", syntetyki=("700", "402"))
    )
    _zapisz(k, date(2027, 1, 10), "FV 1", (_poz("130", Strona.WN, "4000"), _poz("700.IP3", Strona.MA, "4000")))
    stornowany = _zapisz(
        k, date(2027, 1, 11), "FV 2", (_poz("130", Strona.WN, "1000"), _poz("700.IP3", Strona.MA, "1000"))
    )
    usluga.stornuj_dekret(k, StornujDekret(dekret_id=stornowany, data_ujecia=date(2027, 1, 12), powod="Pomyłka"))
    _zapisz(k, date(2027, 1, 13), "KP 1", (_poz("402.IP3", Strona.WN, "800"), _poz("130", Strona.MA, "800")))
    (obroty,) = usluga_podatek.obroty_praw_ip(k, Okres.miesiac(2027, 1))
    assert (obroty.prawo_id, obroty.przychody, obroty.koszty) == (3, Decimal("4000"), Decimal("800"))


# Przykład 16.11: przychód 1000 z 10.01 i 2000 z 20.01, różnica spoza ksiąg 300 w styczniu.
# Odcinek 1 do 15.01 ma 1000, a odcinek 16 do 31.01 ma 2000 + 300, bo różnica należy do miesiąca kończącego się 31.01.
def test_16_11_odcinki_dni_sumuja_sie_do_miesiaca(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    _zapisz(k, date(2027, 1, 10), "FV 1", (_poz("130", Strona.WN, "1000"), _poz("700", Strona.MA, "1000")))
    _zapisz(k, date(2027, 1, 20), "FV 2", (_poz("130", Strona.WN, "2000"), _poz("700", Strona.MA, "2000")))
    usluga_podatek.zapisz_roznice(
        k, _wpis(Okres.miesiac(2027, 1), _roznice(przychody_spoza_ksiag=Decimal("300")))
    )
    pierwszy = usluga_podatek.przychody_i_koszty(k, Okres(date(2027, 1, 1), date(2027, 1, 15)))
    drugi = usluga_podatek.przychody_i_koszty(k, Okres(date(2027, 1, 16), date(2027, 1, 31)))
    assert (pierwszy.przychod, drugi.przychod) == (Decimal("1000"), Decimal("2300"))
    assert pierwszy.przychod + drugi.przychod == Decimal("3300")


# Przykład 16.12: obliczenie 16.1 niesie osiem kluczy różnic o nazwach pól RozniceKsiag.
def test_16_12_klucze_roznic_w_obliczeniu(firma: Callable[..., Kontekst]) -> None:
    k = firma(2027)
    _dane_161(k)
    wynik = usluga_podatek.dochod_podatkowy(k, Okres.miesiac(2027, 1))
    oczekiwane = {
        "przychody_zwolnione": Decimal("1000"),
        "przychody_nieopodatkowane_w_roku": Decimal("2000"),
        "przychody_z_ksiag_lat_ubieglych": Decimal("500"),
        "przychody_spoza_ksiag": Decimal("300"),
        "koszty_trwale_nkup": Decimal("4000"),
        "koszty_nkup_w_roku": Decimal("1500"),
        "koszty_z_ksiag_lat_ubieglych": Decimal("700"),
        "koszty_spoza_ksiag": Decimal("200"),
    }
    assert {klucz: wynik.kwota(klucz).wartosc for klucz in oczekiwane} == oczekiwane
