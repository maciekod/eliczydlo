"""Remanent likwidacyjny VAT: przykłady 001 do 019 z opisu kroku N04-1-7 i zapis rozliczenia przez usługę."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.vat import usluga_remanent as usluga
from eliczydlo.moduly.vat import usluga_wpis
from eliczydlo.moduly.vat.dane_remanent import (
    DaneSpisu,
    PowodSpisu,
    PozycjaSpisu,
    RozliczonyRemanent,
    RozliczRemanent,
    StawkaPozycji,
    StawkaTowaru,
)
from eliczydlo.moduly.vat.operacje import OPERACJE
from eliczydlo.moduly.vat.reguly_remanent import WYBOR_REMANENT
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.potwierdzenie import skrot
from eliczydlo.silnik.slad import Obliczenie
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
SPOLKA = Cechy(
    forma=Forma.SPOLKA_CYWILNA, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.U_WSPOLNIKOW, vat=StatusVat.CZYNNY
)
SPOLKA_ZOO = Cechy(
    forma=Forma.SPOLKA_ZOO, ksiega=Ksiega.KSIEGI_RACHUNKOWE, opodatkowanie=Opodatkowanie.CIT, vat=StatusVat.CZYNNY
)
JDG_ZWOLNIONA = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.ZWOLNIONY)

PRZEPISY = wczytaj()


def _poz(wartosc: str, stawka: StawkaTowaru, *, odliczenie: bool = True, id_: str = "1") -> PozycjaSpisu:
    return PozycjaSpisu(id=id_, wartosc_na_dzien_spisu=Decimal(wartosc), stawka=stawka, bylo_odliczenie=odliczenie)


def _spis(
    powod: PowodSpisu,
    *pozycje: PozycjaSpisu,
    wniosek: bool | None = False,
    zawieszona: bool = False,
    ostatnia: date | None = None,
) -> DaneSpisu:
    return DaneSpisu(
        powod=powod, pozycje=pozycje, wniosek_ceidg=wniosek, zawieszona=zawieszona, ostatnia_czynnosc=ostatnia
    )


def _licz(cechy: Cechy, dzien: date, dane: DaneSpisu) -> Obliczenie:
    return policz(WYBOR_REMANENT, dane, cechy=cechy, na_dzien=dzien, przepisy=PRZEPISY)


def _termin(o: Obliczenie) -> date | None:
    termin = o.termin("vat.remanent_zwolnienie_dostawy")
    return None if termin is None else termin.dzien


def _podatek(o: Obliczenie) -> Decimal:
    return o.kwota("podatek").wartosc


def _odmowa(cechy: Cechy, dzien: date, dane: DaneSpisu) -> str:
    with pytest.raises(Odmowa) as blad:
        _licz(cechy, dzien, dane)
    return blad.value.kod


def test_przyklad_001_jdg_zaprzestanie_2026_osobna_informacja() -> None:
    o = _licz(JDG, date(2026, 12, 31), _spis(PowodSpisu.ZAPRZESTANIE, _poz("10000.49", StawkaTowaru.PODSTAWOWA)))
    assert _podatek(o) == Decimal("2300")
    assert o.ustalenie("miejsce_wykazania").wartosc == "osobna informacja z deklaracją"
    assert _termin(o) == date(2027, 12, 31)


def test_przyklad_002_jdg_zaprzestanie_2027_deklaracja() -> None:
    o = _licz(JDG, date(2027, 1, 1), _spis(PowodSpisu.ZAPRZESTANIE, _poz("10000.49", StawkaTowaru.PODSTAWOWA)))
    assert _podatek(o) == Decimal("2300")
    assert o.ustalenie("miejsce_wykazania").wartosc == "deklaracja"
    assert _termin(o) == date(2028, 1, 1)


def test_przyklad_003_spolka_rozwiazanie_dwie_stawki() -> None:
    dane = _spis(
        PowodSpisu.ROZWIAZANIE_SPOLKI,
        _poz("10000.50", StawkaTowaru.PODSTAWOWA, id_="1"),
        _poz("1250.50", StawkaTowaru.OBNIZONA, id_="2"),
    )
    o = _licz(SPOLKA, date(2027, 3, 31), dane)
    assert o.kwota("podstawa").wartosc == Decimal("11252")
    assert _podatek(o) == Decimal("2400")
    assert o.kwota("podatek.PODSTAWOWA").wartosc == Decimal("2300")
    assert o.kwota("podatek.OBNIZONA").wartosc == Decimal("100")
    assert o.ustalenie("miejsce_wykazania").wartosc == "deklaracja"
    assert _termin(o) == date(2028, 3, 31)


def test_przyklad_004_towar_bez_odliczenia_daje_zero_z_obowiazkiem() -> None:
    o = _licz(JDG, date(2027, 2, 1), _spis(PowodSpisu.ZAPRZESTANIE, _poz("500", StawkaTowaru.PODSTAWOWA, odliczenie=False)))
    assert o.ustalenie("obowiazek").wartosc is True
    assert _podatek(o) == Decimal("0")
    assert _termin(o) == date(2028, 2, 1)


def test_przyklad_005_bezczynnosc_przed_progiem_bez_obowiazku() -> None:
    dane = _spis(PowodSpisu.BEZCZYNNOSC, _poz("1000", StawkaTowaru.PODSTAWOWA), ostatnia=date(2027, 1, 15))
    o = _licz(JDG, date(2027, 11, 14), dane)
    assert o.ustalenie("obowiazek").wartosc is False
    assert _podatek(o) == Decimal("0")


def test_przyklad_006_bezczynnosc_w_dniu_progu_liczy_od_progu() -> None:
    dane = _spis(PowodSpisu.BEZCZYNNOSC, _poz("1000", StawkaTowaru.PODSTAWOWA), ostatnia=date(2027, 1, 15))
    o = _licz(JDG, date(2027, 11, 15), dane)
    assert _podatek(o) == Decimal("230")
    assert o.ustalenie("dzien_opodatkowania").wartosc == date(2027, 11, 15)
    assert _termin(o) == date(2028, 11, 15)


def test_przyklad_007_bezczynnosc_po_progu_dalej_od_progu() -> None:
    dane = _spis(PowodSpisu.BEZCZYNNOSC, _poz("1000", StawkaTowaru.PODSTAWOWA), ostatnia=date(2027, 1, 15))
    o = _licz(JDG, date(2027, 11, 16), dane)
    assert _podatek(o) == Decimal("230")
    assert o.ustalenie("dzien_opodatkowania").wartosc == date(2027, 11, 15)
    assert _termin(o) == date(2028, 11, 15)


def test_przyklad_008_zawieszona_dzialalnosc_bez_obowiazku() -> None:
    dane = _spis(
        PowodSpisu.BEZCZYNNOSC,
        _poz("1000", StawkaTowaru.PODSTAWOWA),
        ostatnia=date(2027, 1, 15),
        zawieszona=True,
    )
    o = _licz(JDG, date(2027, 11, 15), dane)
    assert o.ustalenie("obowiazek").wartosc is False
    assert _podatek(o) == Decimal("0")


def test_przyklady_009_i_010_zaokraglenie_podatku_do_zlotych() -> None:
    assert _podatek(_licz(JDG, date(2027, 2, 1), _spis(PowodSpisu.ZAPRZESTANIE, _poz("102", StawkaTowaru.PODSTAWOWA)))) == Decimal("23")
    assert _podatek(_licz(JDG, date(2027, 2, 1), _spis(PowodSpisu.ZAPRZESTANIE, _poz("150", StawkaTowaru.PODSTAWOWA)))) == Decimal("35")


def test_przyklad_011_wyrob_wlasny_stawka_5_procent() -> None:
    dane = _spis(PowodSpisu.ZAPRZESTANIE, _poz("200", StawkaTowaru.OBNIZONA_DRUGA))
    assert _podatek(_licz(JDG, date(2027, 2, 1), dane)) == Decimal("10")


def test_przyklad_012_spolka_rozwiazanie_2026_osobna_informacja() -> None:
    dane = _spis(PowodSpisu.ROZWIAZANIE_SPOLKI, _poz("1000", StawkaTowaru.PODSTAWOWA))
    o = _licz(SPOLKA, date(2026, 6, 30), dane)
    assert _podatek(o) == Decimal("230")
    assert o.ustalenie("miejsce_wykazania").wartosc == "osobna informacja z deklaracją"
    assert _termin(o) == date(2027, 6, 30)


def test_przyklad_013_wniosek_ceidg_odmowa() -> None:
    dane = _spis(PowodSpisu.ZAPRZESTANIE, _poz("1000", StawkaTowaru.PODSTAWOWA), wniosek=True)
    assert _odmowa(JDG, date(2027, 2, 1), dane) == "vat.remanent_po_wniosku_ceidg"


def test_przyklad_014_brak_odpowiedzi_o_wniosku_odmowa() -> None:
    dane = _spis(PowodSpisu.ZAPRZESTANIE, _poz("1000", StawkaTowaru.PODSTAWOWA), wniosek=None)
    assert _odmowa(JDG, date(2027, 2, 1), dane) == "vat.brak_odpowiedzi_o_wniosku"


def test_przyklad_015_bezczynnosc_bez_ostatniej_sprzedazy_odmowa() -> None:
    dane = _spis(PowodSpisu.BEZCZYNNOSC, _poz("1000", StawkaTowaru.PODSTAWOWA), ostatnia=None)
    assert _odmowa(JDG, date(2027, 11, 14), dane) == "vat.brak_ostatniej_czynnosci"


def test_przyklad_016_spolka_bezczynnosc_powod_nie_dla_formy() -> None:
    dane = _spis(PowodSpisu.BEZCZYNNOSC, _poz("1000", StawkaTowaru.PODSTAWOWA), ostatnia=date(2027, 1, 15))
    assert _odmowa(SPOLKA, date(2027, 11, 15), dane) == "vat.powod_nie_dla_formy"


def test_przyklad_017_firma_zwolniona_odmowa() -> None:
    dane = _spis(PowodSpisu.ZAPRZESTANIE, _poz("1000", StawkaTowaru.PODSTAWOWA))
    assert _odmowa(JDG_ZWOLNIONA, date(2027, 2, 1), dane) == "vat.remanent_zwolniony"


def test_przyklad_018_spolka_zoo_odmowa() -> None:
    dane = _spis(PowodSpisu.ROZWIAZANIE_SPOLKI, _poz("1000", StawkaTowaru.PODSTAWOWA))
    assert _odmowa(SPOLKA_ZOO, date(2027, 2, 1), dane) == "vat.remanent_spolka_zoo"


def test_przyklad_019_jdg_zaprzestanie_obnizona_2026() -> None:
    o = _licz(JDG, date(2026, 1, 2), _spis(PowodSpisu.ZAPRZESTANIE, _poz("1000", StawkaTowaru.OBNIZONA)))
    assert _podatek(o) == Decimal("80")
    assert o.ustalenie("miejsce_wykazania").wartosc == "osobna informacja z deklaracją"
    assert _termin(o) == date(2027, 1, 2)


def test_operacja_rozliczenia_ma_potwierdzenie() -> None:
    operacje = [op for op in OPERACJE if op.klucz == "vat.remanent_likwidacyjny_rozlicz"]
    assert len(operacje) == 1
    assert operacje[0].potwierdzenie is not None


@contextmanager
def _kontekst(tmp_path: Path, cechy: Cechy) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "firma.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2025, 1, 1), do=None), cechy=cechy),),
    )
    try:
        yield replace(kontekst_testowy(conn), firma=firma, przepisy=PRZEPISY)
    finally:
        conn.close()


def _rozlicz(k: Kontekst, polecenie: RozliczRemanent) -> RozliczonyRemanent:
    # Potwierdzenie to skrót podglądu, tak jak przy zapisie z formularza.
    potwierdzony = replace(k, potwierdzony_podglad=skrot(usluga.podglad_rozlicz_remanent(k, polecenie)))
    return usluga.rozlicz_remanent(potwierdzony, polecenie)


def _pozycja(id_: int, wartosc: str, stawka: StawkaTowaru | None, odliczenie: bool = True) -> StawkaPozycji:
    return StawkaPozycji(
        pozycja_id=id_,
        nazwa=f"Towar {id_}",
        stawka=stawka,
        bylo_odliczenie=odliczenie,
        wartosc_na_dzien_spisu=Decimal(wartosc),
    )


def test_zapis_jdg_2027_zapisuje_wpis_k33(tmp_path: Path) -> None:
    polecenie = RozliczRemanent(
        spis_id=None,
        powod=PowodSpisu.ZAPRZESTANIE,
        dzien=date(2027, 1, 1),
        wniosek_ceidg=False,
        ostatnia_czynnosc=None,
        stawki=(_pozycja(1, "10000.49", StawkaTowaru.PODSTAWOWA),),
    )
    with _kontekst(tmp_path, JDG) as k:
        wynik = _rozlicz(k, polecenie)
        assert wynik.wpis_id is not None
        sumy = {kwota.pole: kwota.kwota for kwota in usluga_wpis.ewidencja_okresu(k, Okres.miesiac(2027, 1)).sumy}
        assert sumy["K_33"] == Decimal("2300")


def test_zapis_bez_potwierdzenia_odmawia(tmp_path: Path) -> None:
    polecenie = RozliczRemanent(
        spis_id=None,
        powod=PowodSpisu.ZAPRZESTANIE,
        dzien=date(2027, 1, 1),
        wniosek_ceidg=False,
        ostatnia_czynnosc=None,
        stawki=(_pozycja(1, "10000.49", StawkaTowaru.PODSTAWOWA),),
    )
    with _kontekst(tmp_path, JDG) as k:
        with pytest.raises(Odmowa) as blad:
            usluga.rozlicz_remanent(k, polecenie)
        assert blad.value.kod == "potwierdzenie.brak"


def test_zapis_towaru_bez_odliczenia_nie_daje_wpisu(tmp_path: Path) -> None:
    polecenie = RozliczRemanent(
        spis_id=None,
        powod=PowodSpisu.ZAPRZESTANIE,
        dzien=date(2027, 2, 1),
        wniosek_ceidg=False,
        ostatnia_czynnosc=None,
        stawki=(_pozycja(1, "500", StawkaTowaru.PODSTAWOWA, odliczenie=False),),
    )
    with _kontekst(tmp_path, JDG) as k:
        wynik = _rozlicz(k, polecenie)
        assert wynik.wpis_id is None
        assert wynik.obliczenie.kwota("podatek").wartosc == Decimal("0")


def test_drugi_zapis_zastepuje_pierwszy(tmp_path: Path) -> None:
    pierwsze = RozliczRemanent(
        spis_id=None,
        powod=PowodSpisu.ROZWIAZANIE_SPOLKI,
        dzien=date(2027, 3, 31),
        wniosek_ceidg=None,
        ostatnia_czynnosc=None,
        stawki=(_pozycja(1, "10000.50", StawkaTowaru.PODSTAWOWA), _pozycja(2, "1250.50", StawkaTowaru.OBNIZONA)),
    )
    drugie = replace(
        pierwsze,
        stawki=(_pozycja(1, "1000", StawkaTowaru.PODSTAWOWA), _pozycja(2, "1250.50", StawkaTowaru.OBNIZONA)),
    )
    with _kontekst(tmp_path, SPOLKA) as k:
        _rozlicz(k, pierwsze)
        # Przed drugim zapisem czynny jest jeden wpis remanentu, który drugie rozliczenie wystornuje.
        assert len(usluga.podglad_rozlicz_remanent(k, drugie).stornowane) == 1
        wynik = _rozlicz(k, drugie)
        sumy = {kwota.pole: kwota.kwota for kwota in usluga_wpis.ewidencja_okresu(k, Okres.miesiac(2027, 3)).sumy}
        assert sumy["K_33"] == Decimal("330")
        assert wynik.obliczenie.kwota("podatek").wartosc == Decimal("330")
