"""Wartość początkowa i ulepszenie (N03-2-2): wartości z przykładów wartosc_poczatkowa 001 do 025 i ulepszenie 001 do 011.

Wartości oczekiwane są przepisane z moduly/N03-kpir-srodki-2z3.przyklady.md, nie wyliczone z kodu reguł.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from eliczydlo.moduly.kpir.dane_srodki import (
    CzescDodatkowa,
    DaneUlepszenia,
    DaneWartosciPoczatkowej,
    PodstawaWkladu,
    SposobNabycia,
)
from eliczydlo.moduly.kpir.reguly_srodki_wartosc import WYBOR_ULEPSZENIA, WYBOR_WARTOSCI_POCZATKOWEJ
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Forma, Ksiega, Opodatkowanie, StatusVat
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.slad import Obliczenie

PRZEPISY = wczytaj()

PRZYJECIE = date(2026, 5, 10)

JDG_KPIR = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.LINIOWY, vat=StatusVat.CZYNNY)
SPOLKA_ZOO = Cechy(
    forma=Forma.SPOLKA_ZOO,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.CIT,
    vat=StatusVat.CZYNNY,
)
JDG_RYCZALT = Cechy(
    forma=Forma.JDG,
    ksiega=Ksiega.EWIDENCJA_RYCZALTU,
    opodatkowanie=Opodatkowanie.RYCZALT,
    vat=StatusVat.ZWOLNIONY,
)

D0 = Decimal("0")


def _dane(
    sposob: SposobNabycia,
    *,
    kwota_zbywcy: Decimal | None = None,
    vat_naliczony: Decimal = D0,
    vat_odliczony: Decimal = D0,
    koszty_zakupu: Decimal = D0,
    roznice_kursowe: Decimal = D0,
    montaz: Decimal = D0,
    wartosc_rynkowa: Decimal | None = None,
    wartosc_z_umowy: Decimal | None = None,
    przychod_czesciowy: Decimal | None = None,
    koszt_wytworzenia: Decimal | None = None,
    wlasna_praca: Decimal | None = None,
    wartosc_ustalona: Decimal | None = None,
    podstawa_wkladu: PodstawaWkladu | None = None,
    powierzchnia_m2: Decimal | None = None,
    uzywany_przed_ewidencja: bool = False,
    udzial_licznik: int = 1,
    udzial_mianownik: int = 1,
    wspolnosc_malzenska: bool = False,
    malzonkowie_odrebnie: bool = False,
) -> DaneWartosciPoczatkowej:
    return DaneWartosciPoczatkowej(
        sposob=sposob,
        kwota_zbywcy=kwota_zbywcy,
        vat_naliczony=vat_naliczony,
        vat_odliczony=vat_odliczony,
        koszty_zakupu=koszty_zakupu,
        roznice_kursowe=roznice_kursowe,
        montaz=montaz,
        wartosc_rynkowa=wartosc_rynkowa,
        wartosc_z_umowy=wartosc_z_umowy,
        przychod_czesciowy=przychod_czesciowy,
        koszt_wytworzenia=koszt_wytworzenia,
        wlasna_praca=wlasna_praca,
        wartosc_ustalona=wartosc_ustalona,
        podstawa_wkladu=podstawa_wkladu,
        powierzchnia_m2=powierzchnia_m2,
        uzywany_przed_ewidencja=uzywany_przed_ewidencja,
        udzial_licznik=udzial_licznik,
        udzial_mianownik=udzial_mianownik,
        wspolnosc_malzenska=wspolnosc_malzenska,
        malzonkowie_odrebnie=malzonkowie_odrebnie,
    )


def _wartosc(dane: DaneWartosciPoczatkowej, cechy: Cechy = JDG_KPIR, na_dzien: date = PRZYJECIE) -> Obliczenie:
    return policz(WYBOR_WARTOSCI_POCZATKOWEJ, dane, cechy=cechy, na_dzien=na_dzien, przepisy=PRZEPISY)


def _wynik(o: Obliczenie) -> Decimal:
    return o.kwota("wartosc_poczatkowa").wartosc


def test_wartosc_001_kupno_z_kosztami_i_vat_w_calosci_odliczonym() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("4600.00"), koszty_zakupu=Decimal("500.00")))
    assert _wynik(o) == Decimal("20500.00")


def test_wartosc_002_vat_nieodliczony_wchodzi_do_ceny() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("0"), koszty_zakupu=Decimal("500.00")))
    assert _wynik(o) == Decimal("25100.00")


def test_wartosc_003_ujemne_roznice_kursowe_zmniejszaja_cene() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), roznice_kursowe=Decimal("-200.00")))
    assert _wynik(o) == Decimal("19800.00")


def test_wartosc_004_uzywany_przed_ewidencja_nie_wyzsza_niz_rynkowa() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), uzywany_przed_ewidencja=True,
                       wartosc_rynkowa=Decimal("14000.00")))
    assert _wynik(o) == Decimal("14000.00")


def test_wartosc_005_czesciowo_odplatne_dodaje_przychod() -> None:
    o = _wartosc(_dane(SposobNabycia.CZESCIOWO_ODPLATNE, kwota_zbywcy=Decimal("8000.00"),
                       przychod_czesciowy=Decimal("5000.00")))
    assert _wynik(o) == Decimal("13000.00")


def test_wartosc_006_wytworzenie_bez_wlasnej_pracy() -> None:
    o = _wartosc(_dane(SposobNabycia.WYTWORZENIE, koszt_wytworzenia=Decimal("40000.00"),
                       wlasna_praca=Decimal("6000.00")))
    assert _wynik(o) == Decimal("34000.00")


def test_wartosc_007_spadek_bez_umowy_to_wartosc_rynkowa() -> None:
    o = _wartosc(_dane(SposobNabycia.SPADEK_DAROWIZNA, wartosc_rynkowa=Decimal("30000.00")))
    assert _wynik(o) == Decimal("30000.00")


def test_wartosc_008_darowizna_z_umowa_nizsza_plus_montaz() -> None:
    o = _wartosc(_dane(SposobNabycia.SPADEK_DAROWIZNA, wartosc_rynkowa=Decimal("30000.00"),
                       wartosc_z_umowy=Decimal("25000.00"), montaz=Decimal("1000.00")))
    assert _wynik(o) == Decimal("26000.00")


def test_wartosc_009_wklad_amortyzowany_to_wartosc_ustalona() -> None:
    o = _wartosc(_dane(SposobNabycia.WKLAD, podstawa_wkladu=PodstawaWkladu.AMORTYZOWANY,
                       wartosc_ustalona=Decimal("18000.00")))
    assert _wynik(o) == Decimal("18000.00")


def test_wartosc_010_likwidacja_spolki_nie_wyzsza_niz_rynkowa() -> None:
    o = _wartosc(_dane(SposobNabycia.LIKWIDACJA_SPOLKI, wartosc_ustalona=Decimal("22000.00"),
                       wartosc_rynkowa=Decimal("21000.00")))
    assert _wynik(o) == Decimal("21000.00")


def test_wartosc_011_kontynuacja_nie_dzieli_sie_przez_udzial() -> None:
    o = _wartosc(_dane(SposobNabycia.KONTYNUACJA, wartosc_ustalona=Decimal("60000.00"),
                       udzial_licznik=1, udzial_mianownik=2))
    assert _wynik(o) == Decimal("60000.00")


def test_wartosc_012_lokal_spoldzielczy_m2_razy_stawka() -> None:
    o = _wartosc(_dane(SposobNabycia.LOKAL_SPOLDZIELCZY, powierzchnia_m2=Decimal("45.5")))
    assert _wynik(o) == Decimal("44954.00")


def test_wartosc_013_udzial_1_na_3_zaokraglony_do_grosza() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("10000.00"), udzial_licznik=1, udzial_mianownik=3))
    assert _wynik(o) == Decimal("3333.33")


def test_wartosc_014_polowa_50_005_zaokragla_w_gore() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("100.01"), udzial_licznik=1, udzial_mianownik=2))
    assert _wynik(o) == Decimal("50.01")


def test_wartosc_015_wspolnosc_malzenska_bez_odrebnosci_bez_podzialu() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("10000.00"), udzial_licznik=1,
                       udzial_mianownik=2, wspolnosc_malzenska=True, malzonkowie_odrebnie=False))
    assert _wynik(o) == Decimal("10000.00")


def test_wartosc_016_malzonkowie_odrebnie_dziela_przez_udzial() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("10000.00"), udzial_licznik=1,
                       udzial_mianownik=2, wspolnosc_malzenska=True, malzonkowie_odrebnie=True))
    assert _wynik(o) == Decimal("5000.00")


def test_wartosc_017_wycena_to_kwota_wyceny() -> None:
    o = _wartosc(_dane(SposobNabycia.WYCENA, wartosc_ustalona=Decimal("7000.00")))
    assert _wynik(o) == Decimal("7000.00")


def test_wartosc_018_spadek_bez_wartosci_rynkowej_to_odmowa_z_polem() -> None:
    with pytest.raises(Odmowa) as wyjatek:
        _wartosc(_dane(SposobNabycia.SPADEK_DAROWIZNA, wartosc_rynkowa=None))
    assert wyjatek.value.kod == "kpir.brak_danych_wartosci"
    assert wyjatek.value.pole == "wartosc_rynkowa"


def test_wartosc_019_wartosc_zero_to_odmowa() -> None:
    with pytest.raises(Odmowa) as wyjatek:
        _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("100.00"), roznice_kursowe=Decimal("-100.00")))
    assert wyjatek.value.kod == "kpir.wartosc_niedodatnia"


def test_wartosc_020_spolka_zoo_to_odmowa_cit() -> None:
    with pytest.raises(Odmowa) as wyjatek:
        _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00")), cechy=SPOLKA_ZOO)
    assert wyjatek.value.kod == "kpir.spolka_cit"


def test_wartosc_021_odliczony_polowa_vat_reszta_w_cenie() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("2300.00")))
    assert _wynik(o) == Decimal("22300.00")


def test_wartosc_022_odliczony_vat_wiekszy_niz_naliczony_to_odmowa() -> None:
    with pytest.raises(Odmowa) as wyjatek:
        _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("4600.01")))
    assert wyjatek.value.kod == "kpir.vat_odliczony_za_duzy"
    assert wyjatek.value.pole == "vat_odliczony"


def test_wartosc_023_ryczalt_zwolniona_z_vat_dodaje_vat_do_ceny() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("0")), cechy=JDG_RYCZALT)
    assert _wynik(o) == Decimal("24600.00")


def test_wartosc_024_niecale_grosze_vat_nieodliczone_0_01() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("20000.00"), vat_naliczony=Decimal("4600.00"),
                       vat_odliczony=Decimal("4599.99")))
    assert _wynik(o) == Decimal("20000.01")


def test_wartosc_025_przyjecie_w_najstarszym_dniu_brzmienia() -> None:
    o = _wartosc(_dane(SposobNabycia.KUPNO, kwota_zbywcy=Decimal("5000.00")), na_dzien=date(2025, 1, 9))
    assert _wynik(o) == Decimal("5000.00")


def _ulepszenie(
    prace: str,
    w_kosztach: str = "0",
    doliczone: str = "0",
    wzrost: bool = True,
    czesci: tuple[CzescDodatkowa, ...] = (),
    cechy: Cechy = JDG_KPIR,
) -> Obliczenie:
    dane = DaneUlepszenia(
        prace=Decimal(prace),
        wczesniej_w_kosztach=Decimal(w_kosztach),
        wczesniej_doliczone=Decimal(doliczone),
        wzrost_wartosci_uzytkowej=wzrost,
        czesci=czesci,
    )
    return policz(WYBOR_ULEPSZENIA, dane, cechy=cechy, na_dzien=PRZYJECIE, przepisy=PRZEPISY)


def _wynikow(o: Obliczenie) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    return (
        o.kwota("zwiekszenie").wartosc,
        o.kwota("czesci_razem").wartosc,
        o.kwota("koszt_biezacy").wartosc,
        o.kwota("koszt_do_cofniecia").wartosc,
    )


def test_ulepszenie_001_prace_9999_bez_ulepszenia_koszt_biezacy() -> None:
    assert _wynikow(_ulepszenie("9999.00")) == (Decimal("0"), Decimal("0"), Decimal("9999.00"), Decimal("0"))


def test_ulepszenie_002_prace_rowne_progowi_nie_sa_ulepszeniem() -> None:
    assert _wynikow(_ulepszenie("10000.00")) == (Decimal("0"), Decimal("0"), Decimal("10000.00"), Decimal("0"))


def test_ulepszenie_003_prace_powyzej_progu_zwiekszaja_wartosc() -> None:
    assert _wynikow(_ulepszenie("10001.00")) == (Decimal("10001.00"), Decimal("0"), Decimal("0"), Decimal("0"))


def test_ulepszenie_004_prace_z_kosztami_roku_cofaja_koszt() -> None:
    assert _wynikow(_ulepszenie("6000.00", w_kosztach="7000.00")) == (Decimal("13000.00"), Decimal("0"), Decimal("0"), Decimal("7000.00"))


def test_ulepszenie_005_bez_wzrostu_wartosci_uzytkowej_koszt_biezacy() -> None:
    assert _wynikow(_ulepszenie("15000.00", wzrost=False)) == (Decimal("0"), Decimal("0"), Decimal("15000.00"), Decimal("0"))


def test_ulepszenie_006_pojedyncza_czesc_ponad_prog_zwieksza_wartosc() -> None:
    czesci = (CzescDodatkowa(cena_jednostkowa=Decimal("10001.00"), sztuk=1),)
    assert _wynikow(_ulepszenie("0", czesci=czesci)) == (Decimal("10001.00"), Decimal("10001.00"), Decimal("0"), Decimal("0"))


def test_ulepszenie_007_dwie_czesci_po_progu_sa_kosztem_biezacym() -> None:
    czesci = (CzescDodatkowa(cena_jednostkowa=Decimal("10000.00"), sztuk=2),)
    assert _wynikow(_ulepszenie("0", czesci=czesci)) == (Decimal("0"), Decimal("0"), Decimal("20000.00"), Decimal("0"))


def test_ulepszenie_008_czesc_ponizej_progu_jest_kosztem_biezacym() -> None:
    czesci = (CzescDodatkowa(cena_jednostkowa=Decimal("9999.00"), sztuk=1),)
    assert _wynikow(_ulepszenie("0", czesci=czesci)) == (Decimal("0"), Decimal("0"), Decimal("9999.00"), Decimal("0"))


def test_ulepszenie_009_spolka_zoo_to_odmowa_cit() -> None:
    with pytest.raises(Odmowa) as wyjatek:
        _ulepszenie("0", cechy=SPOLKA_ZOO)
    assert wyjatek.value.kod == "kpir.spolka_cit"


def test_ulepszenie_010_doliczone_wczesniej_ponad_prog_ulepszenie_zwiekszone_tylko_nowymi() -> None:
    assert _wynikow(_ulepszenie("2000.00", doliczone="13000.00")) == (Decimal("2000.00"), Decimal("0"), Decimal("0"), Decimal("0"))


def test_ulepszenie_011_suma_w_roku_ponad_prog_bez_wzrostu_to_tylko_nowe_prace() -> None:
    assert _wynikow(_ulepszenie("2000.00", w_kosztach="3000.00")) == (Decimal("0"), Decimal("0"), Decimal("2000.00"), Decimal("0"))
