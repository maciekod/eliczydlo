"""Dekret zakupu i zaliczki dostawcy na prawdziwej bazie: przykłady 19.1 do 19.12 z opisu kroku N08-1-19.

Wartości oczekiwane przepisano z opisu kroku i z tabeli przykładów. Kod nie jest używany do ich wyliczenia.
Kwoty w bazie w groszach, w testach w złotych przez `Decimal`.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.ksiegi import usluga
from eliczydlo.moduly.ksiegi.dane_dekret import KursDekretu, ZrodloKursu
from eliczydlo.moduly.ksiegi.dane_dekret_zakupu import DekretZakupu, DekretZaliczkiZakupu, ZaliczkaZakupu
from eliczydlo.moduly.ksiegi.dane_dekretacja import KwotaKonta, PrawoOdliczenia
from eliczydlo.moduly.ksiegi.dane_konto import WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.transakcja import transakcja
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy
from tests.moduly.faktury import fabryka_faktur as fab

PRZEPISY = wczytaj()
NIP = "1234563218"
KONTO_DOSTAWCY = f"210.{NIP}"
KONTO_ZALICZEK = "240.Z"
_DZIEN = date(2027, 3, 10)
_TERMIN = date(2027, 4, 9)
_SPOLKA = Cechy(
    forma=Forma.SPOLKA_ZOO,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.CIT,
    vat=StatusVat.CZYNNY,
)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "firma.sqlite")
    try:
        firma = Firma(
            id="firma-testowa",
            nazwa="Firma testowa",
            okresy=(OkresCech(okno=Okno(date(2026, 1, 1), None), cechy=_SPOLKA),),
        )
        kontekst = dataclasses.replace(kontekst_testowy(conn), firma=firma, przepisy=PRZEPISY)
        usluga.otworz_okres(
            kontekst,
            OtworzOkres("2027", date(2027, 1, 1), date(2027, 12, 31), RodzajOkresu.ZWYKLY, None, None),
        )
        usluga.wczytaj_plan_wzorcowy(kontekst, WczytajPlanWzorcowy())
        yield kontekst
    finally:
        conn.close()


def _kontrahent(k: Kontekst) -> int:
    kursor = k.conn.execute(
        "INSERT INTO kontrahent (nip, identyfikator, nazwa, adres, utworzono) VALUES (?, ?, ?, ?, ?)",
        (NIP, f"PL{NIP}", "Dostawca Próbny", "ul. Testowa 2", "2026-12-30T09:00:00.000Z"),
    )
    return int(kursor.lastrowid or 0)


def _faktura(k: Kontekst, numer: str) -> int:
    # Faktura zakupu wstawiana jako robocza, bo trigger nie przyjmuje wstawienia już zatwierdzonej.
    return fab.zakup(k.conn, numer=numer, data_wystawienia=_DZIEN, zatwierdzony=False)


def _konto_zaliczek(k: Kontekst) -> None:
    with transakcja(k.conn):
        usluga.konto_analityczne_w_transakcji(k, "240", "Z", "Zaliczki dostawców")


def _zakup(
    faktura_id: int,
    kontrahent_id: int,
    *,
    koszty: tuple[KwotaKonta, ...] = (KwotaKonta("402", Decimal("1000.00")),),
    vat: Decimal = Decimal("230.00"),
    odliczony: Decimal | None = Decimal("230.00"),
    prawo: PrawoOdliczenia | None = PrawoOdliczenia.PELNE,
    proporcja: Decimal | None = None,
    termin: date | None = _TERMIN,
    zaliczki: tuple[int, ...] = (),
    vat_nalezny: Decimal = Decimal("0"),
    koryguje: int | None = None,
    kurs: KursDekretu | None = None,
    brutto_waluty: Decimal | None = None,
    data_operacji: date = _DZIEN,
    data_ujecia: date = _DZIEN,
) -> DekretZakupu:
    return DekretZakupu(
        faktura_id=faktura_id,
        dokument_id=None,
        numer=f"FZ {faktura_id}",
        data_operacji=data_operacji,
        data_ujecia=data_ujecia,
        data_dowodu=data_operacji,
        opis="Zakup usług",
        osoba_odpowiedzialna="Anna",
        kontrahent_id=kontrahent_id,
        termin=termin,
        koszty=koszty,
        vat=vat,
        vat_odliczony=odliczony,
        prawo=prawo,
        proporcja=proporcja,
        srodek_trwaly=False,
        brutto_waluty=brutto_waluty,
        kurs=kurs,
        zaliczki=zaliczki,
        koryguje_faktura_id=koryguje,
        vat_nalezny=vat_nalezny,
    )


def _zaliczka(
    faktura_id: int,
    kontrahent_id: int,
    *,
    netto: Decimal = Decimal("1000.00"),
    vat: Decimal = Decimal("230.00"),
    odliczony: Decimal | None = Decimal("230.00"),
    prawo: PrawoOdliczenia | None = PrawoOdliczenia.PELNE,
    konto: str | None = KONTO_ZALICZEK,
    proporcja: Decimal | None = None,
) -> DekretZaliczkiZakupu:
    return DekretZaliczkiZakupu(
        faktura_id=faktura_id,
        dokument_id=None,
        numer="ZAL 1",
        data_operacji=_DZIEN,
        data_ujecia=_DZIEN,
        data_dowodu=_DZIEN,
        opis="Zaliczka dla dostawcy",
        osoba_odpowiedzialna="Anna",
        kontrahent_id=kontrahent_id,
        termin=None,
        konto_zaliczek=konto,
        netto=netto,
        vat=vat,
        vat_odliczony=odliczony,
        prawo=prawo,
        proporcja=proporcja,
        srodek_trwaly=False,
    )


def _zapisy(k: Kontekst, dekret_id: int) -> list[tuple[str, str, int]]:
    wiersze = k.conn.execute(
        "SELECT konto.numer, zapis.strona, zapis.kwota_gr FROM zapis JOIN konto ON konto.id = zapis.konto_id "
        "WHERE zapis.dekret_id = ?",
        (dekret_id,),
    ).fetchall()
    return sorted((numer, strona, kwota) for numer, strona, kwota in wiersze)


def _saldo(k: Kontekst, numer: str) -> int:
    # Saldo Ma minus Wn w groszach po wszystkich zapisach konta. Storno odwraca zapis do zera.
    wiersz = k.conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN zapis.strona = 'MA' THEN zapis.kwota_gr ELSE -zapis.kwota_gr END), 0) "
        "FROM zapis JOIN konto ON konto.id = zapis.konto_id WHERE konto.numer = ?",
        (numer,),
    ).fetchone()
    return int(wiersz[0])


def _reszta_rozrachunku(k: Kontekst, rozrachunek_id: int | None) -> Decimal:
    for otwarty in usluga.otwarte_rozrachunki(k, date(2027, 12, 31)):
        if otwarty.id == rozrachunek_id:
            return otwarty.kwota
    return Decimal("0")


def _zaliczka_zaksiegowana(k: Kontekst, kontrahent: int) -> tuple[int, int]:
    # Zaliczka 1230,00 brutto z VAT 230,00 i netto 1000,00 na koncie 240.Z, tak jak w przykładzie 19.6.
    _konto_zaliczek(k)
    zal = _faktura(k, "ZAL 1")
    wynik = usluga.zadekretuj_zaliczke_zakupu(k, _zaliczka(zal, kontrahent))
    assert wynik.dekret_id is not None
    return zal, wynik.dekret_id


# Przykład 19.1: 402 1000,00, VAT 230,00, PELNE. Wn 402 1000, Wn 222 230, Ma 210 1230.
def test_19_1_koszt_z_pelnym_vat(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    wynik = usluga.zadekretuj_zakup(k, _zakup(_faktura(k, "FZ 1"), kontrahent))
    assert _zapisy(k, wynik.dekret_id) == sorted(
        [("402", "WN", 100000), ("222", "WN", 23000), (KONTO_DOSTAWCY, "MA", 123000)]
    )


# Przykład 19.2: CZESCIOWE 0,60, odliczony 138,00. 230 − 138 = 92 idzie do kosztu: 402 1092, 222 138, 210 1230.
def test_19_2_czesciowe_odliczenie_dolicza_vat_do_kosztu(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    wynik = usluga.zadekretuj_zakup(
        k,
        _zakup(
            _faktura(k, "FZ 1"),
            kontrahent,
            odliczony=Decimal("138.00"),
            prawo=PrawoOdliczenia.CZESCIOWE,
            proporcja=Decimal("0.60"),
        ),
    )
    assert _zapisy(k, wynik.dekret_id) == sorted(
        [("402", "WN", 109200), ("222", "WN", 13800), (KONTO_DOSTAWCY, "MA", 123000)]
    )


# Przykład 19.3: BRAK, odliczony 0. 402 1230,00 i bez konta 222.
def test_19_3_brak_prawa_pelny_vat_w_koszcie(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    wynik = usluga.zadekretuj_zakup(
        k,
        _zakup(_faktura(k, "FZ 1"), kontrahent, odliczony=Decimal("0"), prawo=PrawoOdliczenia.BRAK),
    )
    zapisy = _zapisy(k, wynik.dekret_id)
    assert zapisy == sorted([("402", "WN", 123000), (KONTO_DOSTAWCY, "MA", 123000)])
    assert all(numer != "222" for numer, _, _ in zapisy)


# Przykład 19.4: PELNE z odliczonym 229,99 i CZESCIOWE z odliczonym 230,00 nie pasują do prawa.
def test_19_4_kwota_nie_pasuje_do_prawa(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    with pytest.raises(Odmowa) as pelne:
        usluga.zadekretuj_zakup(k, _zakup(_faktura(k, "FZ 1"), kontrahent, odliczony=Decimal("229.99")))
    assert pelne.value.kod == "ksiegi.vat_odliczony_zly"
    with pytest.raises(Odmowa) as czesciowe:
        usluga.zadekretuj_zakup(
            k,
            _zakup(
                _faktura(k, "FZ 2"),
                kontrahent,
                odliczony=Decimal("230.00"),
                prawo=PrawoOdliczenia.CZESCIOWE,
                proporcja=Decimal("0.60"),
            ),
        )
    assert czesciowe.value.kod == "ksiegi.vat_odliczony_zly"


# Przykład 19.5: prawo brak, termin brak, bez konta. Każde z trzech pól ma własną odmowę.
def test_19_5_brak_prawa_terminu_i_konta(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    faktura = _faktura(k, "FZ 1")
    with pytest.raises(Odmowa) as prawo:
        usluga.zadekretuj_zakup(k, _zakup(faktura, kontrahent, prawo=None, odliczony=None))
    assert prawo.value.kod == "ksiegi.brak_prawa_odliczenia"
    with pytest.raises(Odmowa) as termin:
        usluga.zadekretuj_zakup(k, _zakup(faktura, kontrahent, termin=None))
    assert termin.value.kod == "ksiegi.brak_terminu"
    with pytest.raises(Odmowa) as konto:
        usluga.zadekretuj_zakup(
            k, _zakup(faktura, kontrahent, koszty=(KwotaKonta("", Decimal("1000.00")),))
        )
    assert konto.value.kod == "ksiegi.brak_konta_dokumentu"


# Przykład 19.6: zaliczka netto 1000,00, VAT 230,00, PELNE, konto 240.Z. Wn 240.Z 1000, Wn 222 230, Ma 210 1230.
def test_19_6_zaliczka_na_koncie_zaliczek(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    _konto_zaliczek(k)
    zal = _faktura(k, "ZAL 1")
    wynik = usluga.zadekretuj_zaliczke_zakupu(k, _zaliczka(zal, kontrahent))
    assert _zapisy(k, wynik.dekret_id) == sorted(
        [(KONTO_ZALICZEK, "WN", 100000), ("222", "WN", 23000), (KONTO_DOSTAWCY, "MA", 123000)]
    )
    assert wynik.rozrachunek_id is not None


# Przykład 19.7: końcowa 0,00 zł po 19.6, koszty 1000,00, VAT 0. Zaliczka zeruje 240.Z, rozrachunek końcowej
# faktury zamyka się do zera.
def test_19_7_koncowa_zero_rozlicza_zaliczke(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zal, _ = _zaliczka_zaksiegowana(k, kontrahent)
    koncowa = _faktura(k, "FZ 2")
    wynik = usluga.zadekretuj_zakup(
        k,
        _zakup(
            koncowa,
            kontrahent,
            koszty=(KwotaKonta("402", Decimal("1000.00")),),
            vat=Decimal("0"),
            odliczony=Decimal("0"),
            termin=None,
            zaliczki=(zal,),
        ),
    )
    assert _zapisy(k, wynik.dekret_id) == sorted([("402", "WN", 100000), (KONTO_DOSTAWCY, "MA", 100000)])
    assert len(wynik.pomocnicze) == 1
    assert _zapisy(k, wynik.pomocnicze[0]) == sorted(
        [(KONTO_DOSTAWCY, "WN", 100000), (KONTO_ZALICZEK, "MA", 100000)]
    )
    assert _saldo(k, KONTO_ZALICZEK) == 0
    assert _reszta_rozrachunku(k, wynik.rozrachunek_id) == Decimal("0")


# Przykład 19.8: końcowa, gdy zaliczka nie ma dekretu; i gdy zaliczka ma inne prawo do odliczenia.
def test_19_8_zaliczka_bez_dekretu_i_inne_zasady(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    _konto_zaliczek(k)
    zal_bez_dekretu = _faktura(k, "ZAL 1")
    with pytest.raises(Odmowa) as bez_dekretu:
        usluga.zadekretuj_zakup(k, _zakup(_faktura(k, "FZ 1"), kontrahent, zaliczki=(zal_bez_dekretu,)))
    assert bez_dekretu.value.kod == "ksiegi.zaliczka_bez_dekretu"
    zal = _faktura(k, "ZAL 2")
    usluga.zadekretuj_zaliczke_zakupu(k, _zaliczka(zal, kontrahent))
    with pytest.raises(Odmowa) as inne:
        usluga.zadekretuj_zakup(
            k,
            _zakup(
                _faktura(k, "FZ 2"),
                kontrahent,
                odliczony=Decimal("138.00"),
                prawo=PrawoOdliczenia.CZESCIOWE,
                proporcja=Decimal("0.60"),
                zaliczki=(zal,),
            ),
        )
    assert inne.value.kod == "ksiegi.zaliczka_inne_zasady"


# Przykład 19.9: wystawiona 10.02, usługa 20.02, 100 EUR po 4,25. Operacja 10.02, 210 Ma 425,00.
def test_19_9_zakup_w_walucie(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    kurs = KursDekretu(
        waluta="EUR",
        kurs=Decimal("4.2500"),
        dzien=date(2027, 2, 10),
        tabela=None,
        zrodlo=ZrodloKursu.DOWOD,
    )
    wynik = usluga.zadekretuj_zakup(
        k,
        _zakup(
            _faktura(k, "FZ 1"),
            kontrahent,
            koszty=(KwotaKonta("402", Decimal("350.00")),),
            vat=Decimal("75.00"),
            odliczony=Decimal("75.00"),
            kurs=kurs,
            brutto_waluty=Decimal("100.00"),
            data_operacji=date(2027, 2, 10),
            data_ujecia=date(2027, 2, 20),
        ),
    )
    assert (KONTO_DOSTAWCY, "MA", 42500) in _zapisy(k, wynik.dekret_id)
    assert wynik.rozrachunek_id is not None


# Przykład 19.10: cofnięcie 19.7, potem 19.6. Po obu cofnięciach 240.Z i 210 nie mają czynnych sald.
def test_19_10_cofniecie_w_kolejnosci_zeruje_salda(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zal, _ = _zaliczka_zaksiegowana(k, kontrahent)
    koncowa = _faktura(k, "FZ 2")
    usluga.zadekretuj_zakup(
        k,
        _zakup(
            koncowa,
            kontrahent,
            koszty=(KwotaKonta("402", Decimal("1000.00")),),
            vat=Decimal("0"),
            odliczony=Decimal("0"),
            termin=None,
            zaliczki=(zal,),
        ),
    )
    usluga.cofnij_dekret_zakupu(k, koncowa, _DZIEN, "Pomyłka w kwocie")
    usluga.cofnij_dekret_zakupu(k, zal, _DZIEN, "Pomyłka w kwocie")
    assert _saldo(k, KONTO_ZALICZEK) == 0
    assert _saldo(k, KONTO_DOSTAWCY) == 0


# Przykład 19.10, odwrotna kolejność: zaliczka rozliczona fakturą końcową nie cofa się sama.
def test_19_10_odwrotna_kolejnosc_odmawia(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zal, _ = _zaliczka_zaksiegowana(k, kontrahent)
    usluga.zadekretuj_zakup(
        k,
        _zakup(
            _faktura(k, "FZ 2"),
            kontrahent,
            koszty=(KwotaKonta("402", Decimal("1000.00")),),
            vat=Decimal("0"),
            odliczony=Decimal("0"),
            termin=None,
            zaliczki=(zal,),
        ),
    )
    with pytest.raises(Odmowa) as blad:
        usluga.cofnij_dekret_zakupu(k, zal, _DZIEN, "Pomyłka w kwocie")
    assert blad.value.kod == "ksiegi.zaliczka_rozliczona"


# Przykład 19.11: import usługi, netto 1000,00, VAT i VAT należny 230,00. PELNE: 402 1000, 222 230, Ma 221 230,
# Ma 210 1000. BRAK: 402 1230, Ma 221 230, Ma 210 1000.
def test_19_11_import_uslugi_z_vat_naleznym(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    pelne = usluga.zadekretuj_zakup(
        k,
        _zakup(_faktura(k, "FZ 1"), kontrahent, vat_nalezny=Decimal("230.00")),
    )
    assert _zapisy(k, pelne.dekret_id) == sorted(
        [
            ("402", "WN", 100000),
            ("222", "WN", 23000),
            ("221", "MA", 23000),
            (KONTO_DOSTAWCY, "MA", 100000),
        ]
    )
    brak = usluga.zadekretuj_zakup(
        k,
        _zakup(
            _faktura(k, "FZ 2"),
            kontrahent,
            odliczony=Decimal("0"),
            prawo=PrawoOdliczenia.BRAK,
            vat_nalezny=Decimal("230.00"),
        ),
    )
    assert _zapisy(k, brak.dekret_id) == sorted(
        [("402", "WN", 123000), ("221", "MA", 23000), (KONTO_DOSTAWCY, "MA", 100000)]
    )


# Przykład 19.12: otwarte_zaliczki_zakupu po 19.6 zwraca jedną zaliczkę netto 1000,00, a po 19.7 pustą listę.
def test_19_12_otwarte_zaliczki_po_zaksiegowaniu_i_rozliczeniu(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zal, _ = _zaliczka_zaksiegowana(k, kontrahent)
    assert usluga.otwarte_zaliczki_zakupu(k, kontrahent) == (
        ZaliczkaZakupu(faktura_id=zal, numer="ZAL 1", netto=Decimal("1000.00")),
    )
    usluga.zadekretuj_zakup(
        k,
        _zakup(
            _faktura(k, "FZ 2"),
            kontrahent,
            koszty=(KwotaKonta("402", Decimal("1000.00")),),
            vat=Decimal("0"),
            odliczony=Decimal("0"),
            termin=None,
            zaliczki=(zal,),
        ),
    )
    assert usluga.otwarte_zaliczki_zakupu(k, kontrahent) == ()


# Cofnięty zakup daje się zaksięgować ponownie: nowy dekret, nowy numer storna i ta sama zaliczka znów rozliczona.
def test_cofniety_zakup_zaksiegowany_ponownie(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zal, _ = _zaliczka_zaksiegowana(k, kontrahent)
    koncowa = _faktura(k, "FZ 2")
    polecenie = _zakup(
        koncowa,
        kontrahent,
        koszty=(KwotaKonta("402", Decimal("1000.00")),),
        vat=Decimal("0"),
        odliczony=Decimal("0"),
        termin=None,
        zaliczki=(zal,),
    )
    pierwszy = usluga.zadekretuj_zakup(k, polecenie)
    usluga.cofnij_dekret_zakupu(k, koncowa, _DZIEN, "Pomyłka w kwocie")
    drugi = usluga.zadekretuj_zakup(k, polecenie)
    assert pierwszy.dekret_id is not None and drugi.dekret_id is not None
    assert drugi.dekret_id != pierwszy.dekret_id
    assert usluga.dekrety_zakupow(k, (koncowa,)) == ((koncowa, drugi.dekret_id),)
    assert usluga.otwarte_zaliczki_zakupu(k, kontrahent) == ()
    assert _saldo(k, KONTO_ZALICZEK) == 0


# Zakup bez zaliczek i bez korekty: dekret zakupu pojawia się w odczycie tylko, gdy jest czynny.
def test_dekrety_zakupow_oddaje_pare_tylko_dla_zaksiegowanej(k: Kontekst) -> None:
    kontrahent = _kontrahent(k)
    zaksiegowana = _faktura(k, "FZ 1")
    niezaksiegowana = _faktura(k, "FZ 2")
    wynik = usluga.zadekretuj_zakup(k, _zakup(zaksiegowana, kontrahent))
    assert wynik.dekret_id is not None
    assert usluga.dekrety_zakupow(k, (zaksiegowana, niezaksiegowana)) == ((zaksiegowana, wynik.dekret_id),)
