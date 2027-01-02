"""Szukanie wpisu księgi do przypięcia dokumentu: przykłady SZ-01 do SZ-09 z opisu kroku.

Oczekiwane wartości są przepisane z tabeli przykładów, a nie z kodu. Dane są fikcyjne. Wpisy KPiR i dekrety
zapisuje się usługami księgi, a wiersze ewidencji ryczałtu wstawia się wprost, jak w testach tej ewidencji.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.kpir import usluga_reczny
from eliczydlo.moduly.kpir import usluga_szukanie as kpir_szukanie
from eliczydlo.moduly.kpir.dane_reczny import WpisReczny
from eliczydlo.moduly.kpir.dane_wpis import KolumnaKpir, OznaczenieWpisu
from eliczydlo.moduly.kpir.dane_wpis import RodzajDowodu as RodzajDowoduKpir
from eliczydlo.moduly.ksiegi import usluga
from eliczydlo.moduly.ksiegi.dane_dekret import PozycjaDekretu, Strona, ZapiszDekret
from eliczydlo.moduly.ksiegi.dane_dekret import RodzajDowodu as RodzajDowoduDekretu
from eliczydlo.moduly.ksiegi.dane_konto import WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_polityka import MetodaZapasow, UstalPolityke, WariantRzis, ZalacznikSprawozdania
from eliczydlo.moduly.rdzen import usluga_dokument_szukaj, usluga_dokumenty
from eliczydlo.moduly.rdzen.dane_dokumenty import (
    CelDokumentu,
    DodajDokument,
    PrzypnijDokument,
    RodzajDokumentu,
    SzukajWpisu,
    TrafienieWpisu,
)
from eliczydlo.moduly.rdzen.operacje_dokumenty import OPERACJE_DOKUMENTOW
from eliczydlo.moduly.ryczalt import usluga_szukanie as ryczalt_szukanie
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.pliki import Plik
from eliczydlo.silnik.transakcja import transakcja
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

PRZEPISY = wczytaj()
CECHY_KPIR = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
CECHY_SPOLKI = Cechy(
    forma=Forma.SPOLKA_ZOO,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.CIT,
    vat=StatusVat.CZYNNY,
)
KPIR = CelDokumentu.KPIR_WPIS
RYCZALT = CelDokumentu.RYCZALT_PRZYCHOD
DEKRET = CelDokumentu.DEKRET
WIERSZE_ZBYT_DUZO = "Pokazuję pierwsze 20. Doprecyzuj numer, kwotę albo datę."


def _firma(cechy: Cechy, od: date) -> Firma:
    return Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=od, do=None), cechy=cechy),),
    )


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "wskazania.sqlite")
    try:
        yield replace(kontekst_testowy(conn), firma=_firma(CECHY_KPIR, date(2025, 1, 1)), przepisy=PRZEPISY)
    finally:
        conn.close()


def _ustal_polityke(k: Kontekst, od: date, prog: str) -> None:
    # Dane fikcyjne. Polityka jest potrzebna, żeby zatwierdzenie dekretu w spółce miało podstawę w firmie.
    usluga.ustal_polityke(
        k,
        UstalPolityke(
            od=od,
            uchwala_data=date(od.year - 1, 12, 15),
            uchwala_oznaczenie=f"Uchwała testowa {od.year}",
            zalacznik_sprawozdania=ZalacznikSprawozdania.ZAL_1,
            wariant_rzis=WariantRzis.POROWNAWCZY,
            odroczony_podatek=False,
            amortyzacja_podatkowa=False,
            prog_rmk=Decimal(prog),
            leasing_podatkowy=False,
            rachunek_przeplywow=False,
            bez_sprawozdania_z_dzialalnosci=False,
            konto_emerytalne=None,
            metoda_wyceny="Wycena według wartości godziwej",
            metoda_zapasow=MetodaZapasow.WARTOSCIOWA,
            rezygnacja_z_ostroznosci=False,
            eksploatacja_od=date(2026, 7, 14),
            ochrona_danych="Dane chronione zgodnie z zasadami testowymi",
        ),
    )


@pytest.fixture
def ksiegi(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "dekrety.sqlite")
    try:
        kontekst = replace(
            kontekst_testowy(conn),
            firma=_firma(CECHY_SPOLKI, date(2026, 1, 1)),
            przepisy=PRZEPISY,
            zegar=Zegar(datetime(2027, 1, 2, 12, 0, tzinfo=UTC)),
        )
        usluga.wczytaj_plan_wzorcowy(kontekst, WczytajPlanWzorcowy())
        for rok in (2026, 2027):
            usluga.otworz_okres(
                kontekst,
                OtworzOkres(str(rok), date(rok, 1, 1), date(rok, 12, 31), RodzajOkresu.ZWYKLY, None, None),
            )
        _ustal_polityke(kontekst, date(2026, 1, 1), "500.00")
        _ustal_polityke(kontekst, date(2027, 1, 1), "1000.00")
        yield kontekst
    finally:
        conn.close()


def _kpir(k: Kontekst, data: date, numer: str, kwota: str) -> int:
    wpis = WpisReczny(
        data_ujecia=data,
        opis="Sprzedaż usług",
        kolumna=KolumnaKpir.SPRZEDAZ,
        kwota=Decimal(kwota),
        w_tym_natura=None,
        oznaczenie=OznaczenieWpisu.ZWYKLY,
        rodzaj_dowodu=RodzajDowoduKpir.FAKTURA,
        kod_dowodu_wewnetrznego=None,
        numer_ksef=None,
        numer_dowodu=numer,
        kontrahent_identyfikator=None,
        kontrahent_nazwa=None,
        kontrahent_adres=None,
        uwagi=None,
        potwierdzono_pracodawce=False,
    )
    with transakcja(k.conn):
        return usluga_reczny.zapisz_reczny(k, wpis).wpis_id


def _przychod(k: Kontekst, data: str, numer: str, kwota: str, uwagi: str | None = None) -> int:
    kursor = k.conn.execute(
        "INSERT INTO ryczalt_przychod (data_wpisu, data_uzyskania, numer_dowodu, rodzaj_wpisu, zrodlo, punkt, "
        "kwota_gr, podmiot_powiazany, dotyczy_id, punkt_reszty, stawka_przeniesiona, rodzaj_zapisu, koryguje_id, "
        "powod_korekty, uwagi, utworzono) VALUES (?, ?, ?, 'przychod', 'dzialalnosc', '5', ?, NULL, NULL, NULL, NULL, "
        "'pierwotny', NULL, NULL, ?, '2027-01-01T00:00:00')",
        (data, data, numer, int(Decimal(kwota) * 100), uwagi),
    )
    assert kursor.lastrowid is not None
    return kursor.lastrowid


def _storno(k: Kontekst, wpis_id: int, data: str, numer: str, kwota: str) -> None:
    # Storno znosi wiersz do zera, więc kwota jest przeciwna do kwoty oryginału.
    k.conn.execute(
        "INSERT INTO ryczalt_przychod (data_wpisu, data_uzyskania, numer_dowodu, rodzaj_wpisu, zrodlo, punkt, "
        "kwota_gr, podmiot_powiazany, dotyczy_id, punkt_reszty, stawka_przeniesiona, rodzaj_zapisu, koryguje_id, "
        "powod_korekty, uwagi, utworzono) VALUES (?, ?, ?, 'przychod', 'dzialalnosc', '5', ?, NULL, NULL, NULL, NULL, "
        "'storno', ?, 'Błędny wpis.', NULL, '2027-01-02T00:00:00')",
        (data, data, numer, -int(Decimal(kwota) * 100), wpis_id),
    )


def _szukaj(
    k: Kontekst,
    cel: CelDokumentu,
    tekst: str | None = None,
    kwota: str | None = None,
    dzien: date | None = None,
) -> tuple[int, ...]:
    p = SzukajWpisu(cel=cel, tekst=tekst, kwota=None if kwota is None else Decimal(kwota), dzien=dzien)
    return tuple(t.wiersz_id for t in usluga_dokument_szukaj.szukaj_wpisu(k, p))


def test_sz01_numer_z_kpir_za_2025_znajduje_sie_bez_dnia(k: Kontekst) -> None:
    wpis = _kpir(k, date(2025, 3, 10), "FV 7/2025", "1230.00")
    assert _szukaj(k, KPIR, tekst="FV 7/2025") == (wpis,)


def test_sz02_numer_przed_kwota(k: Kontekst) -> None:
    po_numerze = _przychod(k, "2026-05-10", "FV 7/2026", "500.00")
    po_kwocie = _przychod(k, "2026-05-10", "FV 9/2026", "1230.00")
    assert _szukaj(k, RYCZALT, tekst="FV 7/2026", kwota="1230.00") == (po_numerze, po_kwocie)


def test_sz03_sama_kwota_najblizszy_dzien_pierwszy(k: Kontekst) -> None:
    dalszy = _przychod(k, "2026-06-20", "FV 1/2026", "1230.00")
    najblizszy = _przychod(k, "2026-05-09", "FV 2/2026", "1230.00")
    wczesniejszy = _przychod(k, "2026-05-01", "FV 3/2026", "1230.00")
    assert _szukaj(k, RYCZALT, kwota="1230.00", dzien=date(2026, 5, 10)) == (najblizszy, wczesniejszy, dalszy)


def test_sz04_dwadziescia_piec_pasujacych_daje_dwadziescia_trafien_i_uwage(k: Kontekst) -> None:
    for n in range(25):
        _przychod(k, "2026-05-10", f"FV {n + 1}/2026", "1230.00")
    wynik = usluga_dokument_szukaj.wpis_szukaj(k, SzukajWpisu(cel=RYCZALT, tekst="FV", kwota=None, dzien=None))
    assert len(wynik.wiersze) == 20
    assert wynik.uwagi == (WIERSZE_ZBYT_DUZO,)


def test_sz05_wystornowany_wpis_odpada(k: Kontekst) -> None:
    wpis = _przychod(k, "2026-05-10", "FV 3/2026", "700.00")
    _storno(k, wpis, "2026-05-10", "FV 3/2026", "700.00")
    assert _szukaj(k, RYCZALT, tekst="FV 3/2026") == ()
    assert usluga_dokument_szukaj.wpis_dokumentu(k, RYCZALT, wpis) is None


def test_sz06_kpir_z_2025_potem_ryczalt_z_2026(k: Kontekst) -> None:
    w_kpir = _kpir(k, date(2025, 3, 10), "FV 7/2025", "1230.00")
    w_ryczalcie = _przychod(k, "2026-03-10", "FV 7/2026", "1230.00")
    assert _szukaj(k, KPIR, tekst="FV 7") + _szukaj(k, RYCZALT, tekst="FV 7") == (w_kpir, w_ryczalcie)


def test_sz07_puste_pola_daja_szukaj_puste(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        usluga_dokument_szukaj.szukaj_wpisu(k, SzukajWpisu(cel=RYCZALT, tekst=" ", kwota=None, dzien=None))
    assert blad.value.kod == "rdzen.szukaj_puste"


def test_sz08_wpis_o_nieistniejacym_numerze_to_none(k: Kontekst) -> None:
    assert usluga_dokument_szukaj.wpis_dokumentu(k, RYCZALT, 999) is None


def test_sz09_kwota_dekretu_to_suma_wn(ksiegi: Kontekst) -> None:
    dekret = usluga.zapisz_dekret(
        ksiegi,
        ZapiszDekret(
            data_operacji=date(2026, 12, 10),
            data_ujecia=date(2026, 12, 10),
            rodzaj_dowodu=RodzajDowoduDekretu.ZEWNETRZNY_OBCY,
            numer_dowodu="FV 9/2026",
            data_dowodu=None,
            opis="Koszt testowy",
            osoba_odpowiedzialna="Anna",
            pozycje=(
                PozycjaDekretu(konto="640", strona=Strona.WN, kwota=Decimal("100.00")),
                PozycjaDekretu(konto="640", strona=Strona.WN, kwota=Decimal("23.00")),
                PozycjaDekretu(konto="210", strona=Strona.MA, kwota=Decimal("123.00")),
            ),
        ),
    ).id
    wpis = usluga_dokument_szukaj.wpis_dokumentu(ksiegi, DEKRET, dekret)
    assert wpis is not None
    assert wpis.kwota == Decimal("123.00")
    assert wpis.numer == "FV 9/2026"
    assert wpis.zaksiegowany is True


def test_numer_i_opis_porownywane_bez_wielkosci_liter_i_polskich_znakow(k: Kontekst) -> None:
    wpis = _przychod(k, "2026-05-10", "FV 4/2026", "300.00", uwagi="Zakup w Łodzi")
    assert _szukaj(k, RYCZALT, tekst="zakup w lodzi") == (wpis,)
    assert _szukaj(k, RYCZALT, tekst="fv 4/2026") == (wpis,)


def test_modul_nie_przyjmuje_cudzego_celu(k: Kontekst) -> None:
    with pytest.raises(ValueError):
        ryczalt_szukanie.wpis_dokumentu(k, KPIR, 1)
    with pytest.raises(ValueError):
        kpir_szukanie.wpisy_do_dokumentu(k, SzukajWpisu(cel=RYCZALT, tekst=None, kwota=None, dzien=None))


# Trzy nowe cele wpisów księgi przypinają te same rodzaje dokumentu, a pozostałe odpadają.
NOWE_CELE = (KPIR, RYCZALT, DEKRET)
RODZAJE_WPISU_KSIEGI = (RodzajDokumentu.FAKTURA_SPRZEDAZY, RodzajDokumentu.FAKTURA_ZAKUPU, RodzajDokumentu.INNY)


@pytest.fixture
def dokumenty(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "przypiecie.sqlite")
    try:
        yield replace(kontekst_testowy(conn), katalog_plikow=tmp_path / "pliki")
    finally:
        conn.close()


def _skan(rodzaj: RodzajDokumentu, tresc: bytes) -> DodajDokument:
    return DodajDokument(
        plik=Plik(nazwa="skan.pdf", typ_mime="application/pdf", tresc=tresc),
        rodzaj=rodzaj,
        numer="DOK/1",
        kontrahent_nip=None,
        data_dokumentu=None,
        kwota_brutto=None,
        cel=None,
        wiersz_id=None,
    )


def _wpis_atrapa(monkeypatch: pytest.MonkeyPatch) -> None:
    # Prawdziwe wpisy księgi zapisują inne kroki, a tu sprawdza się tylko przypięcie i jego pary.
    def wpis(k: Kontekst, cel: CelDokumentu, wiersz_id: int) -> TrafienieWpisu:
        return TrafienieWpisu(
            cel=cel,
            wiersz_id=wiersz_id,
            numer="Wpis 1",
            opis="Wpis testowy",
            dzien=date(2026, 5, 10),
            kwota=Decimal("100.00"),
            zaksiegowany=False,
        )

    monkeypatch.setattr(usluga_dokument_szukaj, "wpis_dokumentu", wpis)


@pytest.mark.parametrize("cel", NOWE_CELE)
@pytest.mark.parametrize("rodzaj", RODZAJE_WPISU_KSIEGI)
def test_przypnij_do_wpisu_ksiegi_dla_dozwolonego_rodzaju(
    dokumenty: Kontekst, monkeypatch: pytest.MonkeyPatch, cel: CelDokumentu, rodzaj: RodzajDokumentu
) -> None:
    _wpis_atrapa(monkeypatch)
    dokument_id = usluga_dokumenty.dodaj_dokument(
        dokumenty, _skan(rodzaj, f"{cel.value} {rodzaj.value}".encode())
    ).id

    usluga_dokumenty.przypnij(dokumenty, PrzypnijDokument(dokument_id=dokument_id, cel=cel, wiersz_id=7))

    dok = usluga_dokumenty.dokument(dokumenty, dokument_id)
    assert dok.cel is cel
    assert dok.wiersz_id == 7


@pytest.mark.parametrize("cel", NOWE_CELE)
@pytest.mark.parametrize("rodzaj", (RodzajDokumentu.WYCIAG_BANKOWY, RodzajDokumentu.UPO))
def test_przypnij_do_wpisu_ksiegi_odmawia_innego_rodzaju(
    dokumenty: Kontekst, monkeypatch: pytest.MonkeyPatch, cel: CelDokumentu, rodzaj: RodzajDokumentu
) -> None:
    _wpis_atrapa(monkeypatch)
    dokument_id = usluga_dokumenty.dodaj_dokument(
        dokumenty, _skan(rodzaj, f"{cel.value} {rodzaj.value}".encode())
    ).id

    with pytest.raises(Odmowa) as blad:
        usluga_dokumenty.przypnij(dokumenty, PrzypnijDokument(dokument_id=dokument_id, cel=cel, wiersz_id=7))
    assert blad.value.kod == "rdzen.dokument_zla_para"
    assert usluga_dokumenty.dokument(dokumenty, dokument_id).wiersz_id is None


def test_pole_cel_ma_nazwe_dla_kazdego_celu() -> None:
    # Bez nazwy pole wyboru celu nie pokaże nowego wpisu, a import spisu pada na takim braku.
    operacja = next(op for op in OPERACJE_DOKUMENTOW if op.klucz == "rdzen.dokument_dodaj")
    pole = next(p for p in operacja.pola if p.nazwa == "cel")
    assert {cel for cel, _ in pole.nazwy} == set(CelDokumentu)
