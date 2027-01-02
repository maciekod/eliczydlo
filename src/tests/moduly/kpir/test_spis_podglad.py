"""Podgląd spisu, VAT przy likwidacji i spis co miesiąc: przykłady U15-1 do U15-8 z N03-kpir-srodki-1z3.przyklady.md.

Oczekiwane wartości są przepisane z przykładów, a nie liczone usługą. Dzień programu to 15.07.2027, a firma testowa
jest na KPiR z VAT czynnym, żeby liczyć VAT przy likwidacji. Sprawy miesięczne czyta się z ustawienia w rdzen.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.kpir import usluga_dochod, usluga_spis, usluga_spis_podglad
from eliczydlo.moduly.kpir.dane_spis import PozycjaSpisu, RodzajSpisu, ZapiszSpis
from eliczydlo.moduly.kpir.dane_spis_podglad import PozycjaVatLikwidacji, PytanieVatLikwidacji, UstawSpisCoMiesiac
from eliczydlo.moduly.kpir.dane_wycena import RodzajSkladnika
from eliczydlo.moduly.rdzen import usluga_zapisy as rdzen_zapisy
from eliczydlo.moduly.vat.dane_remanent import PowodSpisu
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

PRZEPISY = wczytaj()
DZIEN_PROGRAMU = datetime(2027, 7, 15, 10, 0, tzinfo=UTC)
SZEROKO = Okno(date(2026, 1, 1), None)
CZYNNY = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.CZYNNY)
ZWOLNIONY = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.ZWOLNIONY)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "spis_podglad.sqlite")
    yield _kontekst(conn, CZYNNY)
    conn.close()


def _kontekst(conn: sqlite3.Connection, cechy: Cechy) -> Kontekst:
    firma = Firma(id="firma-testowa", nazwa="Firma testowa", okresy=(OkresCech(okno=SZEROKO, cechy=cechy),))
    return replace(
        kontekst_testowy(conn),
        przepisy=PRZEPISY,
        firma=firma,
        zegar=Zegar(DZIEN_PROGRAMU),
    )


def _towar(nazwa: str, ilosc: str, cena: str, stawka: str | None = None) -> PozycjaSpisu:
    return PozycjaSpisu(
        rodzaj=RodzajSkladnika.TOWAR,
        nazwa=nazwa,
        jednostka_miary="szt.",
        ilosc=Decimal(ilosc),
        cena_pierwotna=Decimal(cena),
        cena_biezaca=None,
        materialy_bezposrednie=None,
        kurs_sredni=None,
        gatunek=None,
        grupa=None,
        waga=None,
        wlasciciel=None,
        stawka_vat=None if stawka is None else Decimal(stawka),
    )


def _spis(rodzaj: RodzajSpisu, dzien: date, pozycje: tuple[PozycjaSpisu, ...]) -> ZapiszSpis:
    return ZapiszSpis(
        rodzaj=rodzaj,
        dzien=dzien,
        zakonczono=dzien,
        po_cenach_nabycia=False,
        pozycje=pozycje,
        spis_pusty=False,
        pomniejszenie_22p=Decimal(0),
        pomniejszenie_niezaplacone=Decimal(0),
        koryguje_id=None,
        powod=None,
    )


def _zapisz(k: Kontekst, spis: ZapiszSpis) -> None:
    usluga_spis.zapisz_spis(k, spis)


def _odmowa(kod: str, wywolanie: Callable[[], object]) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        wywolanie()
    assert blad.value.kod == kod
    return blad.value


# --- U15-1: różnica z poprzednim spisem miesięcznym ---


def test_u15_1_roznica_podgladu_miesiecznego_wzgledem_poczatku_roku(k: Kontekst) -> None:
    # Spis 1.01 na 1 000,00. Podgląd miesięczny 31.03 na 1 300,00 w dwóch pozycjach: liczba 2, poprzedni 1 000,00.
    _zapisz(k, _spis(RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), (_towar("Cegły", "10", "100"),)))
    pozycje = (_towar("Cegły", "10", "100"), _towar("Farba", "3", "100"))
    podglad = usluga_spis_podglad.podglad_spisu(k, _spis(RodzajSpisu.MIESIECZNY, date(2027, 3, 31), pozycje), None)
    assert podglad.podstawa.liczba_pozycji == 2
    assert podglad.podstawa.wartosc == Decimal("1300")
    assert podglad.poprzedni is not None
    assert podglad.poprzedni.wartosc == Decimal("1000")
    assert podglad.roznica == Decimal("300")


def test_u15_1_po_zapisie_roznica_remanentu_marca_wynosi_300(k: Kontekst) -> None:
    _zapisz(k, _spis(RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), (_towar("Cegly", "10", "100"),)))
    pozycje = (_towar("Cegly", "10", "100"), _towar("Farba", "3", "100"))
    _zapisz(k, _spis(RodzajSpisu.MIESIECZNY, date(2027, 3, 31), pozycje))
    assert usluga_dochod.roznica_spisow(k, Okres(date(2027, 1, 1), date(2027, 12, 31))) == Decimal("300")


# --- U15-2: spis rozpoczęcia nie ma poprzednika ani różnicy ---


def test_u15_2_podglad_rozpoczecia_bez_poprzedniego_i_roznicy(k: Kontekst) -> None:
    podglad = usluga_spis_podglad.podglad_spisu(
        k, _spis(RodzajSpisu.ROZPOCZECIE, date(2027, 2, 1), (_towar("Cegły", "10", "100"),)), None,
    )
    assert podglad.poprzedni is None
    assert podglad.roznica is None


# --- U15-3: likwidacja z VAT czynnym, towar 100 zł, stawka 23 %, było odliczenie ---


def _likwidacja(stawka: str | None) -> ZapiszSpis:
    return _spis(RodzajSpisu.LIKWIDACJA, date(2027, 6, 30), (_towar("Towar", "1", "100", stawka),))


def _pytanie() -> PytanieVatLikwidacji:
    return PytanieVatLikwidacji(
        powod=PowodSpisu.ZAPRZESTANIE,
        wniosek_ceidg=True,
        ostatnia_czynnosc=date(2027, 6, 30),
        pozycje=(PozycjaVatLikwidacji(numer=0, bylo_odliczenie=True, wartosc_na_dzien_spisu=Decimal("100")),),
    )


def test_u15_3_likwidacja_czynny_liczy_vat_23_zl(k: Kontekst) -> None:
    # 100 x 0,23 = 23,00 od podstawy 100 zł.
    podglad = usluga_spis_podglad.podglad_spisu(k, _likwidacja("0.23"), _pytanie())
    assert podglad.vat_od_towarow == Decimal("23.00")
    assert podglad.powod_braku_vat is None


def test_u15_3_podglad_nic_nie_zapisuje(k: Kontekst) -> None:
    usluga_spis_podglad.podglad_spisu(k, _likwidacja("0.23"), _pytanie())
    assert usluga_spis.spisy_roku(k, 2027) == ()


# --- U15-4: jak U15-3, firma zwolniona z VAT: wiersza VAT nie ma ---


def test_u15_4_firma_zwolniona_nie_ma_wiersza_vat(k: Kontekst) -> None:
    zwolniony = _kontekst(k.conn, ZWOLNIONY)
    podglad = usluga_spis_podglad.podglad_spisu(zwolniony, _likwidacja("0.23"), _pytanie())
    assert podglad.vat_od_towarow is None
    assert podglad.powod_braku_vat is None


# --- U15-5: reguła VAT odmawia: powód zamiast kwoty, spis można zapisać ---


def test_u15_5_odmowa_vat_daje_powod_a_spis_da_sie_zapisac(k: Kontekst) -> None:
    # Pusta stawka w spisie to brak stawki 23, 8 ani 5 %, więc reguła VAT odmawia, a podgląd zwraca powód.
    podglad = usluga_spis_podglad.podglad_spisu(k, _likwidacja(None), _pytanie())
    assert podglad.vat_od_towarow is None
    assert podglad.powod_braku_vat is not None
    assert podglad.powod_braku_vat.kod == "vat.brak_stawki_pozycji"
    _zapisz(k, _likwidacja(None))
    assert len(usluga_spis.spisy_roku(k, 2027)) == 1


# --- U15-6: numer pozycji poza spisem ---


def test_u15_6_numer_pozycji_spoza_spisu_odmawia(k: Kontekst) -> None:
    pytanie = PytanieVatLikwidacji(
        powod=PowodSpisu.ZAPRZESTANIE,
        wniosek_ceidg=True,
        ostatnia_czynnosc=date(2027, 6, 30),
        pozycje=(PozycjaVatLikwidacji(numer=5, bylo_odliczenie=True, wartosc_na_dzien_spisu=Decimal("100")),),
    )
    _odmowa(
        "kpir.pozycja_vat_nieznana",
        lambda: usluga_spis_podglad.podglad_spisu(k, _likwidacja("0.23"), pytanie),
    )


# --- U15-7: spis co miesiąc, sprawa za zakończony miesiąc bez spisu ---


def test_u15_7_ustawienie_tak_daje_sprawe_za_marzec_bez_spisu(k: Kontekst) -> None:
    usluga_spis_podglad.ustaw_spis_co_miesiac(k, UstawSpisCoMiesiac(co_miesiac=True, od=date(2027, 1, 1)))
    sprawy = usluga_spis_podglad.sprawy(k)
    klucze = [sprawa.klucz for sprawa in sprawy]
    assert "kpir.spis_miesieczny:2027-03" in klucze
    marcowa = next(sprawa for sprawa in sprawy if sprawa.klucz == "kpir.spis_miesieczny:2027-03")
    assert marcowa.encja_id == "2027-03"
    assert marcowa.operacja == "kpir.zapisz_spis"
    assert marcowa.pilne is False


def test_u15_7_po_zapisie_spisu_za_marzec_sprawy_nie_ma(k: Kontekst) -> None:
    usluga_spis_podglad.ustaw_spis_co_miesiac(k, UstawSpisCoMiesiac(co_miesiac=True, od=date(2027, 1, 1)))
    _zapisz(k, _spis(RodzajSpisu.MIESIECZNY, date(2027, 3, 31), (_towar("Cegły", "10", "100"),)))
    klucze = [sprawa.klucz for sprawa in usluga_spis_podglad.sprawy(k)]
    assert "kpir.spis_miesieczny:2027-03" not in klucze


def test_u15_7_ustawienie_nie_nie_daje_sprawy(k: Kontekst) -> None:
    usluga_spis_podglad.ustaw_spis_co_miesiac(k, UstawSpisCoMiesiac(co_miesiac=False, od=date(2027, 1, 1)))
    assert usluga_spis_podglad.sprawy(k) == ()


# --- U15-8: ustawienie tak, grudzień bez spisu: sprawy miesięcznej nie ma ---


def test_u15_8_grudzien_bez_spisu_nie_daje_sprawy_miesiecznej(k: Kontekst) -> None:
    # Dzień programu 15.07.2027, więc grudzień 2026 i jego sprawa to ostatnia granica. Wybieram dzień z grudnia.
    zegar = Zegar(datetime(2027, 1, 15, 10, 0, tzinfo=UTC))
    k_styczen = replace(k, zegar=zegar)
    usluga_spis_podglad.ustaw_spis_co_miesiac(k_styczen, UstawSpisCoMiesiac(co_miesiac=True, od=date(2026, 1, 1)))
    klucze = [sprawa.klucz for sprawa in usluga_spis_podglad.sprawy(k_styczen)]
    assert "kpir.spis_miesieczny:2026-12" not in klucze
    assert "kpir.spis_miesieczny:2026-11" in klucze


def test_ustawienie_tak_nie_zamyka_miesiaca_i_ma_wiersz_w_rdzen(k: Kontekst) -> None:
    usluga_spis_podglad.ustaw_spis_co_miesiac(k, UstawSpisCoMiesiac(co_miesiac=True, od=date(2027, 1, 1)))
    assert rdzen_zapisy.ustawienie_na(k, "kpir.spis_co_miesiac", date(2027, 5, 1)) == "tak"


def test_kody_odmow_modulu_sa_w_fasadzie(k: Kontekst) -> None:
    from eliczydlo.moduly.kpir import usluga

    assert "kpir.pozycja_vat_nieznana" in usluga.KODY_ODMOW
    assert "kpir.vat_likwidacji_brak" in usluga.KODY_ODMOW
