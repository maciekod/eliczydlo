"""Różnice kursowe CIT (N09-3-7): przykłady reguł, metody, korekty wyceny i usługa U1 do U3 na bazie z migracjami.

Wartości oczekiwane są przepisane z przykładów kroku (`N09-cit-3z4.przyklady.md`, sekcja N09-3-7), bez poprawek.
Kursy NBP podaje atrapa portu, a usługa szuka ostatniej tabeli tak jak rdzeń.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.cit import usluga_roznice, usluga_rok
from eliczydlo.moduly.cit import usluga_roznice_kursowe as usluga
from eliczydlo.moduly.cit.dane import OpiszRok, RodzajPodatnika, RodzajRoku
from eliczydlo.moduly.cit.dane_roznice import CharakterRoznicy, KategoriaNkup, RodzajRoznicy, ZrodloPrzychodow
from eliczydlo.moduly.cit.dane_roznice_kursowe import (
    DaneKorektyWyceny,
    DaneRoznicyKursowej,
    DaneWyboruMetody,
    MetodaRoznic,
    PokazMetode,
    PrzejscieMetody,
    UjmijRozniceKursowa,
    ZdarzenieKursowe,
    ZrodloKursu,
)
from eliczydlo.moduly.cit.operacje_roznice_kursowe import OPERACJE_ROZNICE_KURSOWE
from eliczydlo.moduly.cit.reguly_roznice_kursowe import KOREKTA_WYCENY_WALUT, METODA_ROZNIC_KURSOWYCH, ROZNICA_KURSOWA
from eliczydlo.moduly.ksiegi import usluga as ksiegi_usluga
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_waluty import WycenaWWyniku
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy
from tests.atrapy.porty import AtrapaNbp, atrapy_portow

WARSZAWA = ZoneInfo("Europe/Warsaw")
SPOLKA_CIT = Cechy(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY)
PRZEPISY = wczytaj()
_NA_DZIEN = date(2026, 12, 31)


def _kod(funkcja: Callable[[], object]) -> str:
    with pytest.raises(Odmowa) as blad:
        funkcja()
    return blad.value.kod


def _roznica(dane: DaneRoznicyKursowej) -> Obliczenie:
    return policz(ROZNICA_KURSOWA, dane, cechy=SPOLKA_CIT, na_dzien=_NA_DZIEN, przepisy=PRZEPISY)


def _dane(
    zdarzenie: ZdarzenieKursowe,
    kurs_p: str,
    kurs_k: str,
    *,
    kwota: str = "1000",
    waluta: str = "EUR",
    sredni: str | None = None,
    dzien_konca: date = _NA_DZIEN,
) -> DaneRoznicyKursowej:
    return DaneRoznicyKursowej(
        zdarzenie=zdarzenie,
        waluta=waluta,
        kwota_wal=Decimal(kwota),
        dzien_poczatku=date(2026, 12, 1),
        kurs_poczatkowy=Decimal(kurs_p),
        dzien_konca=dzien_konca,
        kurs_koncowy=Decimal(kurs_k),
        zrodlo_koncowego=ZrodloKursu.FAKTYCZNY,
        # Bez podanego średniego kurs średni równa się końcowemu, więc kontrola odchylenia nie ostrzega.
        kurs_sredni_konca=Decimal(sredni if sredni is not None else kurs_k),
    )


# Reguła: przykłady 001 do 008 z tabeli `roznica_kursowa`, kwota 1 000 EUR. Wynik: przychod i koszt.
@pytest.mark.parametrize(
    ("numer", "zdarzenie", "kurs_p", "kurs_k", "przychod", "koszt"),
    [
        pytest.param("001", ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.20", "4.30", "100", "0", id="001"),
        pytest.param("002", ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.30", "4.20", "0", "100", id="002"),
        pytest.param("003", ZdarzenieKursowe.KOSZT, "4.30", "4.20", "100", "0", id="003"),
        pytest.param("004", ZdarzenieKursowe.KOSZT, "4.20", "4.30", "0", "100", id="004"),
        pytest.param("005", ZdarzenieKursowe.SRODKI_WLASNE, "4.20", "4.30", "100", "0", id="005"),
        pytest.param("006", ZdarzenieKursowe.POZYCZKA_UDZIELONA, "4.30", "4.20", "0", "100", id="006"),
        pytest.param("007", ZdarzenieKursowe.POZYCZKA_OTRZYMANA, "4.30", "4.20", "100", "0", id="007"),
        pytest.param("008", ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.20", "4.20", "0", "0", id="008"),
    ],
)
def test_rk_001_do_008_przychod_albo_koszt(
    numer: str, zdarzenie: ZdarzenieKursowe, kurs_p: str, kurs_k: str, przychod: str, koszt: str
) -> None:
    wynik = _roznica(_dane(zdarzenie, kurs_p, kurs_k))
    assert wynik.kwota("przychod").wartosc == Decimal(przychod), numer
    assert wynik.kwota("koszt").wartosc == Decimal(koszt), numer


# Reguła: przykłady 009 do 013, odchylenie kursu faktycznego od średniego o 5 % tylko ustala „do wyjaśnienia”.
@pytest.mark.parametrize(
    ("numer", "faktyczny", "oczekiwany"),
    [
        pytest.param("009", "4.20", False, id="009"),
        pytest.param("010", "4.21", True, id="010"),
        pytest.param("011", "3.80", False, id="011"),
        pytest.param("012", "3.79", True, id="012"),
        pytest.param("013a", "4.19", False, id="013a"),
        pytest.param("013b", "3.81", False, id="013b"),
    ],
)
def test_rk_009_do_013_odchylenie_od_sredniego(numer: str, faktyczny: str, oczekiwany: bool) -> None:
    wynik = _roznica(_dane(ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.00", faktyczny, sredni="4.00"))
    assert wynik.ustalenie("do_wyjasnienia").wartosc is oczekiwany, numer


# Reguła: przykłady 014 i 015, zaokrąglenie do grosza osobno dla każdej wartości. 1 EUR, 4,2000 do 4,2050 daje 0,01.
def test_rk_014_zaokraglenie_pol_grosza_w_gore() -> None:
    wynik = _roznica(_dane(ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.2000", "4.2050", kwota="1"))
    assert wynik.kwota("przychod").wartosc == Decimal("0.01")


def test_rk_015_zaokraglenie_ponizej_polowy_grosza() -> None:
    wynik = _roznica(_dane(ZdarzenieKursowe.PRZYCHOD_NALEZNY, "4.2000", "4.2049", kwota="1"))
    assert wynik.kwota("przychod").wartosc == Decimal("0.00")


# Reguła: przykład 016, USD 1 000, kurs 3,90 do 4,00, koniec 15.01.2026. Dzień kursu to dzień roboczy przed 15.01.2026.
def test_rk_016_usd_koniec_15_01_2026_dzien_kursu_14_01() -> None:
    wynik = _roznica(
        _dane(
            ZdarzenieKursowe.PRZYCHOD_NALEZNY,
            "3.90",
            "4.00",
            waluta="USD",
            dzien_konca=date(2026, 1, 15),
        )
    )
    assert wynik.kwota("przychod").wartosc == Decimal("100")
    # Dzień 15.01.2026 wypada przed 18.03.2026, ale przepis `cit.kurs_dzien` jest znany od 2023 roku, więc termin działa.
    assert PRZEPISY.termin("cit.kurs_dzien", date(2026, 1, 15)).dzien == date(2026, 1, 14)


def _metoda(
    metoda: MetodaRoznic,
    badane: bool,
    poczatek: date,
    rezygnacja: date | None = None,
) -> Obliczenie:
    dane = DaneWyboruMetody(
        metoda=metoda,
        badane_sprawozdania=badane,
        poczatek_stosowania=poczatek,
        poczatek_roku_rezygnacji=rezygnacja,
    )
    return policz(METODA_ROZNIC_KURSOWYCH, dane, cechy=SPOLKA_CIT, na_dzien=poczatek, przepisy=PRZEPISY)


# Metoda: przykłady 001 do 006. Zgłoszenie w zeznaniu tylko przy wyborze metody rachunkowej.
def test_mt_001_podatkowa_bez_zgloszenia() -> None:
    wynik = _metoda(MetodaRoznic.PODATKOWA, False, date(2026, 1, 1))
    assert wynik.ustalenie("metoda").wartosc == "podatkowa"
    assert wynik.ustalenie("zglosic_w_zeznaniu").wartosc is False


def test_mt_002_rachunkowa_z_badaniem_od_2027_zglaszana() -> None:
    wynik = _metoda(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1))
    assert wynik.ustalenie("zglosic_w_zeznaniu").wartosc is True


def test_mt_003_rachunkowa_bez_badania_to_odmowa() -> None:
    assert _kod(lambda: _metoda(MetodaRoznic.RACHUNKOWA, False, date(2027, 1, 1))) == "cit.kurs_bez_badania"


def test_mt_004_rezygnacja_po_trzech_latach_dozwolona() -> None:
    _metoda(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), date(2030, 1, 1))


def test_mt_005_rezygnacja_po_dwoch_latach_to_odmowa() -> None:
    assert (
        _kod(lambda: _metoda(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), date(2029, 1, 1)))
        == "cit.kurs_metoda_za_wczesnie"
    )


def test_mt_006_bez_rezygnacji_dozwolona() -> None:
    wynik = _metoda(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), None)
    assert wynik.ustalenie("metoda").wartosc == "rachunkowa"


# Korekta wyceny walut: przykłady 001 do 004 z tabeli `korekta_wyceny_walut`.
def _korekta(dane: DaneKorektyWyceny) -> Obliczenie:
    return policz(
        KOREKTA_WYCENY_WALUT,
        dane,
        cechy=SPOLKA_CIT,
        na_dzien=date(2026, 12, 31),
        przepisy=PRZEPISY,
    )


def test_kw_001_wycena_przychodow_1000_daje_minus_1000() -> None:
    wynik = _korekta(DaneKorektyWyceny(MetodaRoznic.PODATKOWA, Decimal("1000"), Decimal("0"), Decimal("0"), Decimal("0")))
    assert wynik.kwota("przychody_inne").wartosc == Decimal("-1000")
    assert wynik.kwota("koszty_inne").wartosc == Decimal("0")


def test_kw_002_odwrocenie_przychodow_minus_1000_daje_1000() -> None:
    wynik = _korekta(DaneKorektyWyceny(MetodaRoznic.PODATKOWA, Decimal("0"), Decimal("0"), Decimal("-1000"), Decimal("0")))
    assert wynik.kwota("przychody_inne").wartosc == Decimal("1000")


def test_kw_003_koszty_400_i_odwrocenie_minus_150_daje_minus_250() -> None:
    wynik = _korekta(DaneKorektyWyceny(MetodaRoznic.PODATKOWA, Decimal("0"), Decimal("400"), Decimal("0"), Decimal("-150")))
    assert wynik.kwota("koszty_inne").wartosc == Decimal("-250")


def test_kw_004_rachunkowa_daje_dwa_zera() -> None:
    wynik = _korekta(DaneKorektyWyceny(MetodaRoznic.RACHUNKOWA, Decimal("1000"), Decimal("0"), Decimal("0"), Decimal("0")))
    assert wynik.kwota("przychody_inne").wartosc == Decimal("0")
    assert wynik.kwota("koszty_inne").wartosc == Decimal("0")


def test_operacje_roznic_kursowych_maja_wlasciwe_skutki() -> None:
    skutki = {operacja.klucz: operacja.skutek.name for operacja in OPERACJE_ROZNICE_KURSOWE}
    assert skutki == {
        "cit.roznica_kursowa_ujmij": "ZAPIS",
        "cit.metoda_kursowa_zapisz": "ZAPIS",
        "cit.roznice_kursowe_przejscie": "ZAPIS",
        "cit.metoda_kursowa": "ODCZYT",
    }


# Usługa na bazie z migracjami. Rok 2026 jest otwarty i opisany, a zegar stoi na 30.04.2027.
@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    polaczenie = baza_testowa(tmp_path / "roznice_kursowe.sqlite")
    yield polaczenie
    polaczenie.close()


@pytest.fixture
def nbp() -> AtrapaNbp:
    return AtrapaNbp()


@pytest.fixture
def k(conn: sqlite3.Connection, nbp: AtrapaNbp) -> Kontekst:
    firma = Firma(
        id="spolka-roznice-kursowe",
        nazwa="Spółka testowa",
        okresy=(OkresCech(okno=Okno(od=date(2026, 1, 1), do=None), cechy=SPOLKA_CIT),),
    )
    kontekst = replace(
        kontekst_testowy(conn),
        firma=firma,
        przepisy=PRZEPISY,
        zegar=Zegar(datetime(2027, 4, 30, 12, 0, tzinfo=WARSZAWA)),
        porty=atrapy_portow(nbp=nbp),
    )
    ksiegi_usluga.otworz_okres(kontekst, OtworzOkres("2026", date(2026, 1, 1), date(2026, 12, 31), RodzajOkresu.ZWYKLY, None, None))
    usluga_rok.opisz_rok(
        kontekst,
        OpiszRok(
            rok=date(2026, 6, 1),
            rodzaj_roku=RodzajRoku.ZWYKLY,
            rodzaj_podatnika=RodzajPodatnika.ZWYKLY,
            dzien_rozpoczecia=date(2026, 1, 1),
            numer_roku=1,
        ),
    )
    return kontekst


def _tabela(dzien: date, mid: str) -> bytes:
    # Tabela A EUR za dzień. Kurs idzie jako liczba JSON, żeby Decimal zachował cyfry.
    return (
        f'[{{"table": "A", "no": "255/A/NBP/{dzien.year}", "effectiveDate": "{dzien.isoformat()}", '
        f'"rates": [{{"currency": "euro", "code": "EUR", "mid": {mid}}}]}}]'
    ).encode()


def _ujmij(
    zdarzenie: ZdarzenieKursowe,
    *,
    kurs_p: str | None,
    kurs_k: str | None,
    zrodlo: ZrodloKursu = ZrodloKursu.FAKTYCZNY,
    zaksiegowana_dodatnia: str = "0",
    zaksiegowana_ujemna: str = "0",
) -> UjmijRozniceKursowa:
    return UjmijRozniceKursowa(
        zdarzenie=zdarzenie,
        waluta="EUR",
        kwota_wal=Decimal("1000"),
        dzien_poczatku=date(2026, 12, 1),
        kurs_poczatkowy=None if kurs_p is None else Decimal(kurs_p),
        dzien_konca=date(2026, 12, 31),
        kurs_koncowy=None if kurs_k is None else Decimal(kurs_k),
        zrodlo_koncowego=zrodlo,
        zrodlo=ZrodloPrzychodow.INNE,
        zaksiegowana_dodatnia=Decimal(zaksiegowana_dodatnia),
        zaksiegowana_ujemna=Decimal(zaksiegowana_ujemna),
        dekret_id=None,
        opis="Kurs EUR na koniec roku",
    )


# U1: wycena +1 000 zł na 31.12.2026 i odwrócenie 1.01.2027 przy metodzie podatkowej. Korekty się znoszą.
def test_u1_wycena_i_odwrocenie_przy_podatkowej_znosza_sie(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    def wycena_w_wyniku(_k: Kontekst, okres: Okres) -> WycenaWWyniku:
        if okres.od.year == 2026:
            return WycenaWWyniku(
                wycena_przychody=Decimal("1000.00"),
                wycena_koszty=Decimal("0"),
                odwrocenie_przychody=Decimal("0"),
                odwrocenie_koszty=Decimal("0"),
            )
        return WycenaWWyniku(
            wycena_przychody=Decimal("0"),
            wycena_koszty=Decimal("0"),
            odwrocenie_przychody=Decimal("-1000.00"),
            odwrocenie_koszty=Decimal("0"),
        )

    monkeypatch.setattr("eliczydlo.moduly.ksiegi.usluga.wycena_w_wyniku", wycena_w_wyniku)
    rok_2026 = Okres(date(2026, 1, 1), date(2026, 12, 31))
    rok_2027 = Okres(date(2027, 1, 1), date(2027, 12, 31))
    korekta_2026 = usluga.korekta_wyceny_walut(k, rok_2026, rok_2026)
    korekta_2027 = usluga.korekta_wyceny_walut(k, rok_2027, rok_2027)
    # Wycena dała w księgach przychód +1 000 w 2026, a korekta go zdejmuje. W 2027 odwrócenie i korekta też się znoszą.
    assert korekta_2026.kwota("przychody_inne").wartosc == Decimal("-1000.00")
    assert korekta_2027.kwota("przychody_inne").wartosc == Decimal("1000.00")
    assert korekta_2026.kwota("przychody_inne").wartosc + Decimal("1000.00") == Decimal("0")


# U2: zrealizowany koszt 100 i zaksięgowana ujemna 80 daje koszt spoza ksiąg 100 i NKUP 80 z kategorią ROZNICA_KURSOWA.
def test_u2_koszt_spoza_ksiag_i_nkup_z_kategoria_roznica_kursowa(k: Kontekst, nbp: AtrapaNbp) -> None:
    nbp.tabele[date(2026, 12, 30)] = _tabela(date(2026, 12, 30), "4.30")
    wynik = usluga.ujmij_roznice_kursowa(
        k,
        _ujmij(ZdarzenieKursowe.KOSZT, kurs_p="4.20", kurs_k="4.30", zaksiegowana_ujemna="80"),
    )
    assert [(w.rodzaj, w.kwota) for w in wynik] == [
        (RodzajRoznicy.KOSZT_PODATKOWY_SPOZA_KSIAG, Decimal("100.00")),
        (RodzajRoznicy.NKUP, Decimal("80.00")),
    ]
    nkup = next(w for w in usluga_roznice.szczegoly_roznic(k, Okres.rok(2026)) if w.rodzaj is RodzajRoznicy.NKUP)
    assert nkup.kategoria is KategoriaNkup.ROZNICA_KURSOWA
    assert nkup.charakter is CharakterRoznicy.TRWALY


# U3: zaksięgowana dodatnia 50 przy kursie równym daje przychód niepodatkowy 50 i nic więcej.
def test_u3_zaksiegowana_dodatnia_daje_przychod_niepodatkowy(k: Kontekst, nbp: AtrapaNbp) -> None:
    nbp.tabele[date(2026, 12, 30)] = _tabela(date(2026, 12, 30), "4.30")
    wynik = usluga.ujmij_roznice_kursowa(
        k,
        _ujmij(ZdarzenieKursowe.KOSZT, kurs_p="4.30", kurs_k="4.30", zaksiegowana_dodatnia="50"),
    )
    assert [(w.rodzaj, w.kwota) for w in wynik] == [(RodzajRoznicy.PRZYCHOD_NIEPODATKOWY, Decimal("50.00"))]


def test_brak_kursu_faktycznego_na_koniec_to_odmowa_cit_kurs_brak(k: Kontekst) -> None:
    kod = _kod(
        lambda: usluga.ujmij_roznice_kursowa(
            k, _ujmij(ZdarzenieKursowe.KOSZT, kurs_p="4.20", kurs_k=None)
        )
    )
    assert kod == "cit.kurs_brak"


def test_srodki_bez_kursu_faktycznego_na_poczatku_to_odmowa_cit_kurs_brak(k: Kontekst) -> None:
    kod = _kod(
        lambda: usluga.ujmij_roznice_kursowa(
            k, _ujmij(ZdarzenieKursowe.SRODKI_WLASNE, kurs_p=None, kurs_k="4.30")
        )
    )
    assert kod == "cit.kurs_brak"


def test_brak_tabel_nbp_dla_kursu_sredniego_to_rdzen_brak_kursu(k: Kontekst) -> None:
    # Bez żadnej tabeli w ostatnich dniach szukanie się kończy i zgłasza brak kursu, jak w rdzeniu.
    kod = _kod(
        lambda: usluga.ujmij_roznice_kursowa(
            k, _ujmij(ZdarzenieKursowe.KOSZT, kurs_p=None, kurs_k=None, zrodlo=ZrodloKursu.SREDNI_NBP)
        )
    )
    assert kod == "rdzen.brak_kursu"


def test_metoda_rachunkowa_blokuje_ujecie_roznicy(k: Kontekst) -> None:
    usluga.zapisz_metode(
        k, DaneWyboruMetody(MetodaRoznic.RACHUNKOWA, True, date(2026, 1, 1), None)
    )
    kod = _kod(
        lambda: usluga.ujmij_roznice_kursowa(
            k, _ujmij(ZdarzenieKursowe.KOSZT, kurs_p="4.20", kurs_k="4.30")
        )
    )
    assert kod == "cit.kurs_metoda_rachunkowa"


def test_metoda_domyslnie_podatkowa_i_odczyt_na_dzien(k: Kontekst) -> None:
    assert usluga.metoda_na_dzien(k, date(2026, 6, 1)) is MetodaRoznic.PODATKOWA
    wynik = usluga.pokaz_metode(k, PokazMetode(dzien=date(2026, 6, 1)))
    assert wynik.metoda is MetodaRoznic.PODATKOWA


def test_rezygnacja_zamyka_okno_na_dzien_przed_rokiem(k: Kontekst) -> None:
    usluga.zapisz_metode(k, DaneWyboruMetody(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), None))
    assert usluga.metoda_na_dzien(k, date(2027, 6, 1)) is MetodaRoznic.RACHUNKOWA
    usluga.zapisz_metode(k, DaneWyboruMetody(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), date(2030, 1, 1)))
    assert usluga.metoda_na_dzien(k, date(2029, 6, 1)) is MetodaRoznic.RACHUNKOWA
    assert usluga.metoda_na_dzien(k, date(2030, 1, 1)) is MetodaRoznic.PODATKOWA


def test_zapis_metody_z_za_wczesna_rezygnacja_to_odmowa(k: Kontekst) -> None:
    kod = _kod(
        lambda: usluga.zapisz_metode(
            k, DaneWyboruMetody(MetodaRoznic.RACHUNKOWA, True, date(2027, 1, 1), date(2029, 1, 1))
        )
    )
    assert kod == "cit.kurs_metoda_za_wczesnie"


def test_przejscie_naliczonych_roznic_wchodzi_pierwszego_dnia_roku(k: Kontekst) -> None:
    wynik = usluga.zapisz_przejscie(
        k,
        PrzejscieMetody(
            rok_koniec=date(2025, 12, 31),
            dodatnie=Decimal("100"),
            ujemne=Decimal("50"),
            zrodlo=ZrodloPrzychodow.INNE,
        ),
    )
    assert [(w.rodzaj, w.kwota, w.data_ujecia) for w in wynik] == [
        (RodzajRoznicy.PRZYCHOD_PODATKOWY_SPOZA_KSIAG, Decimal("100"), date(2026, 1, 1)),
        (RodzajRoznicy.KOSZT_PODATKOWY_SPOZA_KSIAG, Decimal("50"), date(2026, 1, 1)),
    ]
