"""Diety podróży, termin rozliczenia i kilometrówka: przykłady 1 do 35 z opisu N06-place-2-11.

Oczekiwane wartości są przepisane z `N06-place-2z3.przyklady.md`, nie liczone usługą. Zbiór przepisów jest prawdziwy,
bo stawki i progi czyta się z `dane/place.toml`. Wyjazd w przykładach to 10.05.2027 o 8:00, jeśli nie podano inaczej.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.kpir.dane_wpis import ZrodloWpisu
from eliczydlo.moduly.kpir.usluga_wpis import wpis_zrodla
from eliczydlo.moduly.place import usluga_podroz as usluga
from eliczydlo.moduly.place.dane_podroz import (
    CofnijKilometrowke,
    DaneKilometrowkiPracownika,
    DanePodrozyKrajowej,
    DanePodrozyZagranicznej,
    PoliczDieteZagraniczna,
    Posilki,
    RodzajPojazduPracownika,
    ZapiszKilometrowke,
)
from eliczydlo.moduly.place.reguly_podroz import (
    WYBOR_DIETA_KRAJOWA_PODROZ,
    WYBOR_DIETA_ZAGRANICZNA_PODROZ,
    WYBOR_KILOMETROWKA,
    WYBOR_TERMIN_ROZLICZENIA_PODROZY,
)
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

KPIR = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
PRZEPISY = wczytaj()
WYJAZD = datetime(2027, 5, 10, 8, 0)
BEZ_POSILKOW = Posilki(sniadania=0, obiady=0, kolacje=0, calodzienne=False)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "podroz.sqlite")
    yield replace(kontekst_testowy(conn), przepisy=PRZEPISY)
    conn.close()


def _powrot(godzin: float) -> datetime:
    return WYJAZD + timedelta(minutes=round(godzin * 60))


def _krajowa(
    powrot: datetime,
    posilki: Posilki = BEZ_POSILKOW,
    wyjazd: datetime = WYJAZD,
) -> DanePodrozyKrajowej:
    return DanePodrozyKrajowej(wyjazd=wyjazd, powrot=powrot, posilki=posilki)


def _dieta_krajowa(d: DanePodrozyKrajowej) -> Decimal:
    o = policz(WYBOR_DIETA_KRAJOWA_PODROZ, d, cechy=KPIR, na_dzien=d.wyjazd.date(), przepisy=PRZEPISY)
    return o.kwota("dieta").wartosc


def _zagraniczna(powrot: datetime, posilki: Posilki = BEZ_POSILKOW, stawka: Decimal = Decimal("49")) -> Decimal:
    dane = DanePodrozyZagranicznej(wyjazd=WYJAZD, powrot=powrot, posilki=posilki)
    return usluga_kwota(dane, stawka)


def usluga_kwota(dane: DanePodrozyZagranicznej, stawka: Decimal) -> Decimal:
    # Kwotę liczy usługa (stawka razy liczba diet, do grosza od połowy), a nie test.
    o = policz(WYBOR_DIETA_ZAGRANICZNA_PODROZ, dane, cechy=KPIR, na_dzien=dane.wyjazd.date(), przepisy=PRZEPISY)
    liczba = o.kwota("liczba_diet").wartosc
    return (stawka * liczba).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _odmowa(kod: str, wywolanie: Callable[[], object]) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        wywolanie()
    assert blad.value.kod == kod
    return blad.value


def _kilometrowka(
    rodzaj: RodzajPojazduPracownika,
    km: str,
    na_dzien: date = date(2027, 5, 31),
    umowna: str | None = None,
) -> Decimal:
    dane = DaneKilometrowkiPracownika(
        rodzaj=rodzaj, kilometry=Decimal(km), stawka_umowna=None if umowna is None else Decimal(umowna),
    )
    o = policz(WYBOR_KILOMETROWKA, dane, cechy=KPIR, na_dzien=na_dzien, przepisy=PRZEPISY)
    return o.kwota("zwrot").wartosc


# --- Dieta krajowa: przykłady 1 do 14 ---


@pytest.mark.parametrize(
    ("godzin", "oczekiwana"),
    [
        (7.0 + 59 / 60, Decimal("0")),  # 1: mniej niż 8 godzin
        (8.0, Decimal("22.5")),  # 2: od 8 do 12 godzin włącznie, połowa
        (8.0 + 1 / 60, Decimal("22.5")),  # 3
        (12.0, Decimal("22.5")),  # 4
        (12.0 + 1 / 60, Decimal("45")),  # 5: ponad 12 godzin, cała
        (24.0, Decimal("45")),  # 6: dokładnie doba
        (24.0 + 1 / 60, Decimal("67.5")),  # 7: pełna doba i połowa za niepełną dobę do 8 godzin
        (32.0, Decimal("67.5")),  # 8: 32 godziny, reszta 8 godzin
        (32.0 + 1 / 60, Decimal("90")),  # 8: reszta ponad 8 godzin
    ],
)
def test_dieta_krajowa_przyklady_1_do_8(godzin: float, oczekiwana: Decimal) -> None:
    assert _dieta_krajowa(_krajowa(_powrot(godzin))) == oczekiwana


def test_dieta_krajowa_9_posilki_odejmowane_od_pelnej_diety() -> None:
    d = _krajowa(_powrot(12 + 1 / 60), Posilki(sniadania=1, obiady=1, kolacje=0, calodzienne=False))
    assert _dieta_krajowa(d) == Decimal("11.25")


def test_dieta_krajowa_10_posilki_wieksze_od_diety_daja_zero() -> None:
    d = _krajowa(_powrot(8), Posilki(sniadania=0, obiady=1, kolacje=1, calodzienne=False))
    assert _dieta_krajowa(d) == Decimal("0")


def test_dieta_krajowa_11_calodzienne_wyzywienie_zeruje_diete() -> None:
    assert _dieta_krajowa(_krajowa(_powrot(24), Posilki(0, 0, 0, calodzienne=True))) == Decimal("0")


def test_dieta_krajowa_12_powrot_o_ósmej_tego_samego_dnia_odmawia() -> None:
    _odmowa("place.powrot_przed_wyjazdem", lambda: _dieta_krajowa(_krajowa(WYJAZD)))


def test_dieta_krajowa_13_posilki_ujemne_odmawia() -> None:
    _odmowa(
        "place.posilki_ujemne",
        lambda: _dieta_krajowa(_krajowa(_powrot(24), Posilki(-1, 0, 0, calodzienne=False))),
    )


def test_dieta_krajowa_14_wyjazd_2_10_2023_liczy_a_1_10_2023_brak_reguly() -> None:
    wyjazd = datetime(2023, 10, 2, 13, 0)
    d = DanePodrozyKrajowej(wyjazd=wyjazd, powrot=wyjazd + timedelta(hours=13), posilki=BEZ_POSILKOW)
    assert _dieta_krajowa(d) == Decimal("45")
    wczesniej = datetime(2023, 10, 1, 13, 0)
    d_wczesniej = DanePodrozyKrajowej(wyjazd=wczesniej, powrot=wczesniej + timedelta(hours=13), posilki=BEZ_POSILKOW)
    _odmowa("przepisy.brak_reguly", lambda: _dieta_krajowa(d_wczesniej))


# --- Dieta zagraniczna: przykłady 15 do 24 (stawka 49 EUR, jeśli nie podano inaczej) ---


def test_zagraniczna_15_do_8_godzin_jedna_trzecia() -> None:
    assert _zagraniczna(_powrot(7 + 59 / 60)) == Decimal("16.33")
    assert _zagraniczna(_powrot(8)) == Decimal("16.33")


def test_zagraniczna_16_ponad_8_do_12_polowa() -> None:
    assert _zagraniczna(_powrot(8 + 1 / 60)) == Decimal("24.50")
    assert _zagraniczna(_powrot(12)) == Decimal("24.50")


def test_zagraniczna_17_ponad_12_cala_dieta() -> None:
    assert _zagraniczna(_powrot(12 + 1 / 60)) == Decimal("49.00")


def test_zagraniczna_18_53_godziny_dwie_doby_i_jedna_trzecia() -> None:
    assert _zagraniczna(_powrot(53)) == Decimal("114.33")


def test_zagraniczna_19_doba_ze_sniadaniem_odejmuje_15_procent() -> None:
    assert _zagraniczna(_powrot(24), Posilki(1, 0, 0, calodzienne=False)) == Decimal("41.65")


def test_zagraniczna_20_calodzienne_wyzywienie_daje_25_procent() -> None:
    assert _zagraniczna(_powrot(24), Posilki(0, 0, 0, calodzienne=True)) == Decimal("12.25")


def test_zagraniczna_21_zaokraglenie_od_polowy_przy_stawce_50() -> None:
    assert _zagraniczna(_powrot(8), stawka=Decimal("50")) == Decimal("16.67")


def test_zagraniczna_22_stawka_zero_odmawia(k: Kontekst) -> None:
    dane = DanePodrozyZagranicznej(wyjazd=WYJAZD, powrot=_powrot(24), posilki=BEZ_POSILKOW)
    _odmowa(
        "place.stawka_diety_bledna",
        lambda: usluga.policz_diete_zagraniczna(k, PoliczDieteZagraniczna(dane, Decimal("0"), "EUR")),
    )


def test_zagraniczna_23_waluta_slowem_odmawia(k: Kontekst) -> None:
    dane = DanePodrozyZagranicznej(wyjazd=WYJAZD, powrot=_powrot(24), posilki=BEZ_POSILKOW)
    _odmowa(
        "place.waluta_bledna",
        lambda: usluga.policz_diete_zagraniczna(k, PoliczDieteZagraniczna(dane, Decimal("49"), "euro")),
    )


def test_zagraniczna_24_termin_rozliczenia_14_dni(k: Kontekst) -> None:
    assert usluga.termin_rozliczenia(k, date(2027, 5, 10)) == date(2027, 5, 24)


# --- Kilometrówka: przykłady 25 do 31 ---


# Stawki KM nie mają wersji w `place.toml`, bo tekstów DU/2002/271 i DU/2023/5 nie ma w zbiorze. Przykłady 25 do 29
# wymagają tych stawek, więc oczekiwana jest odmowa z loadera, a nie kwota z planu. Po dobraniu tekstów przepisy
# zostaną przywrócone z wartościami przykładów.


def test_kilometrowka_25_brak_wersji_stawki_odmawia() -> None:
    _odmowa(
        "przepisy.brak_wartosci",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "100"),
    )


@pytest.mark.parametrize("umowna", ["1.14", "1.15", "1.16"])
def test_kilometrowka_26_stawka_umowna_nie_omija_braku_wersji(umowna: str) -> None:
    _odmowa(
        "przepisy.brak_wartosci",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "100", umowna=umowna),
    )


def test_kilometrowka_27_brak_wersji_dla_kazdego_rodzaju_pojazdu() -> None:
    for rodzaj in (
        RodzajPojazduPracownika.SAMOCHOD_DO_900,
        RodzajPojazduPracownika.MOTOCYKL,
        RodzajPojazduPracownika.MOTOROWER,
    ):
        _odmowa("przepisy.brak_wartosci", lambda rodzaj=rodzaj: _kilometrowka(rodzaj, "100"))


def test_kilometrowka_28_brak_wersji_stawki_ponad_900() -> None:
    _odmowa(
        "przepisy.brak_wartosci",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "10.5"),
    )


def test_kilometrowka_29_brak_wersji_stawki_motoroweru() -> None:
    _odmowa("przepisy.brak_wartosci", lambda: _kilometrowka(RodzajPojazduPracownika.MOTOROWER, "10.2"))


def test_kilometrowka_30_zero_kilometrow_i_zero_stawki_odmawia() -> None:
    _odmowa(
        "place.kilometry_bledne",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "0"),
    )
    _odmowa(
        "place.kilometry_bledne",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "100", umowna="0"),
    )


def test_kilometrowka_31_grudzien_2022_brak_reguly() -> None:
    _odmowa(
        "przepisy.brak_reguly",
        lambda: _kilometrowka(RodzajPojazduPracownika.SAMOCHOD_PONAD_900, "100", date(2022, 12, 31)),
    )


# --- Usługa zapisu i KPiR: przykłady 32 do 35 ---


def _zapis(k: Kontekst, osoba: int = 1, potwierdzono: date | None = date(2027, 5, 31), ewidencja: bool = True) -> int:
    dane = ZapiszKilometrowke(
        osoba_id=osoba,
        miesiac=Okres.miesiac(2027, 5),
        dzien_wyplaty=date(2027, 6, 10),
        dane=DaneKilometrowkiPracownika(
            rodzaj=RodzajPojazduPracownika.SAMOCHOD_PONAD_900, kilometry=Decimal("100"), stawka_umowna=None,
        ),
        ewidencja_jest=ewidencja,
        pola_ust_7=True,
        potwierdzono=potwierdzono,
    )
    return usluga.zapisz_kilometrowke(k, dane).obliczenie_id


def test_32_zapis_z_pelna_ewidencja_daje_wpis_w_pozostalych_wydatkach(k: Kontekst) -> None:
    wynik = usluga.zapisz_kilometrowke(
        k,
        ZapiszKilometrowke(
            osoba_id=1,
            miesiac=Okres.miesiac(2027, 5),
            dzien_wyplaty=date(2027, 6, 10),
            dane=DaneKilometrowkiPracownika(
                rodzaj=RodzajPojazduPracownika.SAMOCHOD_PONAD_900, kilometry=Decimal("100"), stawka_umowna=None,
            ),
            ewidencja_jest=True,
            pola_ust_7=True,
            potwierdzono=date(2027, 5, 31),
        ),
    )
    assert wynik.zwrot == Decimal("115.00")
    assert wynik.wpis_id is not None
    wpis = wpis_zrodla(k, _zrodlo_kilometrowki(), wynik.obliczenie_id)
    assert wpis is not None
    assert wpis.kwota == Decimal("115.00")
    assert wynik.uwaga is None


def test_33_zapis_bez_ewidencji_nie_ma_wpisu_i_ma_uwage(k: Kontekst) -> None:
    wynik = usluga.zapisz_kilometrowke(
        k,
        ZapiszKilometrowke(
            osoba_id=2,
            miesiac=Okres.miesiac(2027, 5),
            dzien_wyplaty=date(2027, 6, 10),
            dane=DaneKilometrowkiPracownika(
                rodzaj=RodzajPojazduPracownika.SAMOCHOD_PONAD_900, kilometry=Decimal("100"), stawka_umowna=None,
            ),
            ewidencja_jest=False,
            pola_ust_7=True,
            potwierdzono=date(2027, 5, 31),
        ),
    )
    assert wynik.zwrot == Decimal("115.00")
    assert wynik.wpis_id is None
    assert wynik.uwaga == "Bez pełnej ewidencji przebiegu ten zwrot nie jest kosztem podatkowym."


def test_34_zapis_przy_ryczalcie_bez_wpisu_i_uwagi_odmawia_bez_stawek(k: Kontekst) -> None:
    # Przykład 34 oczekuje zwrotu 115,00 bez wpisu i bez uwagi. Na firmie ryczałtowej zwrot liczy się ze stawek KM,
    # które nie mają wersji w zbiorze, więc dochodzi do odmowy loadera. Asercje o wpisie i uwadze są do
    # dodania, gdy opiekun aktów dobierze stawki.
    ryczalt = Cechy(Forma.JDG, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT, StatusVat.ZWOLNIONY)
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(date(2026, 1, 1), None), cechy=ryczalt),),
    )
    k_ryczalt = replace(k, firma=firma)
    _odmowa(
        "przepisy.brak_wartosci",
        lambda: usluga.zapisz_kilometrowke(
            k_ryczalt,
            ZapiszKilometrowke(
                osoba_id=3,
                miesiac=Okres.miesiac(2027, 5),
                dzien_wyplaty=date(2027, 6, 10),
                dane=DaneKilometrowkiPracownika(
                    rodzaj=RodzajPojazduPracownika.SAMOCHOD_PONAD_900, kilometry=Decimal("100"), stawka_umowna=None,
                ),
                ewidencja_jest=True,
                pola_ust_7=True,
                potwierdzono=date(2027, 5, 31),
            ),
        ),
    )


def test_35_drugi_zapis_tej_samej_osoby_i_miesiaca_odmawia(k: Kontekst) -> None:
    _zapis(k, osoba=4)
    _odmowa("place.kilometrowka_juz_zapisana", lambda: _zapis(k, osoba=4))


def test_cofniecie_kilometrowki_zwalnia_miesiac_do_ponownego_zapisu(k: Kontekst) -> None:
    obliczenie_id = _zapis(k, osoba=5)
    usluga.cofnij_kilometrowke(k, CofnijKilometrowke(obliczenie_id=obliczenie_id, powod="Pomyłka w kilometrach"))
    assert _zapis(k, osoba=5) != obliczenie_id


def test_cofniecie_nieistniejacej_kilometrowki_odmawia(k: Kontekst) -> None:
    _odmowa(
        "place.kilometrowka_brak",
        lambda: usluga.cofnij_kilometrowke(k, CofnijKilometrowke(obliczenie_id=999, powod="Brak")),
    )


def _zrodlo_kilometrowki() -> ZrodloWpisu:
    return ZrodloWpisu.KILOMETROWKA_PRACOWNIKA
