"""„Miesiące bez wpisów” i rozpoznanie nowej firmy: wartości oczekiwane z przykładów 3.1 do 3.21.

Księgi, rdzeń i faktury czytają bazę, więc test podaje ich odczyty wprost. Sprawdzany jest rachunek tej usługi:
części miesiąca, stany, odmowy roku, uwagi i rozpoznanie nowej firmy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace
from typing import cast

import pytest

from eliczydlo.moduly.doradca import usluga_kompletnosc
from eliczydlo.moduly.doradca.dane_kompletnosc import (
    PokazKompletnosc,
    StanMiesiaca,
    WierszKompletnosci,
    WynikKompletnosci,
)
from eliczydlo.moduly.doradca.operacje_kompletnosc import OPERACJE
from eliczydlo.moduly.faktury import usluga_odczyt as faktury_odczyt
from eliczydlo.moduly.kpir import usluga as kpir_usluga
from eliczydlo.moduly.ksiegi import usluga as ksiegi_usluga
from eliczydlo.moduly.rdzen import usluga as rdzen_usluga
from eliczydlo.moduly.ryczalt import usluga as ryczalt_usluga
from eliczydlo.operacje.deklaracja import WynikLista
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres

KPIR = Cechy(Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.ZWOLNIONY)
RYCZALT = Cechy(Forma.JDG, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT, StatusVat.ZWOLNIONY)
RACHUNKOWE = Cechy(Forma.JDG, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.SKALA, StatusVat.ZWOLNIONY)
SPOLKA_ZOO = Cechy(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY)

POWOD_BEZ_FORMY = "Nie ma formy opodatkowania dla tych dni."
KOMUNIKAT_BRAK_OKRESU = "Nie ma roku obrotowego obejmującego 1.01.2026."


@dataclass
class _Swiat:
    # Odczyty, które usługa bierze z bazy. Testy podają je wprost, a pusta wartość znaczy brak wpisów.
    poczatek: date = date(2026, 1, 1)
    zaprzestanie: date | None = None
    zawieszenia: tuple[Okno, ...] = ()
    wpisy: dict[Ksiega, tuple[date, ...]] = field(default_factory=dict)
    odmowy: dict[Ksiega, Odmowa] = field(default_factory=dict)
    sprzedaz: tuple[object, ...] = ()
    zakupy: tuple[object, ...] = ()
    faktury_odmowa: Odmowa | None = None


def _licz(swiat: _Swiat, ksiega: Ksiega, okres: Okres) -> int:
    if ksiega in swiat.odmowy:
        raise swiat.odmowy[ksiega]
    return sum(1 for dzien in swiat.wpisy.get(ksiega, ()) if okres.od <= dzien <= okres.do)


def _ustaw(monkeypatch: pytest.MonkeyPatch, swiat: _Swiat) -> None:
    def sprzedaz(k: Kontekst, okres: Okres) -> tuple[object, ...]:
        if swiat.faktury_odmowa is not None:
            raise swiat.faktury_odmowa
        return swiat.sprzedaz

    monkeypatch.setattr(rdzen_usluga, "poczatek_dzialalnosci", lambda k: swiat.poczatek)
    monkeypatch.setattr(rdzen_usluga, "dzien_zaprzestania", lambda k: swiat.zaprzestanie)
    monkeypatch.setattr(rdzen_usluga, "zawieszenia", lambda k, okres: swiat.zawieszenia)
    monkeypatch.setattr(kpir_usluga, "liczba_wpisow", lambda k, okres: _licz(swiat, Ksiega.KPIR, okres))
    monkeypatch.setattr(
        ryczalt_usluga, "liczba_wpisow", lambda k, okres: _licz(swiat, Ksiega.EWIDENCJA_RYCZALTU, okres)
    )
    monkeypatch.setattr(
        ksiegi_usluga, "liczba_wpisow", lambda k, okres: _licz(swiat, Ksiega.KSIEGI_RACHUNKOWE, okres)
    )
    monkeypatch.setattr(faktury_odczyt, "sprzedaz_wystawiona", sprzedaz)
    monkeypatch.setattr(faktury_odczyt, "zakupy", lambda k, okres: swiat.zakupy)


def _k(firma: Firma, dzis: date) -> Kontekst:
    return cast(Kontekst, SimpleNamespace(firma=firma, zegar=SimpleNamespace(dzis=lambda: dzis)))


def _firma(*okresy: tuple[Okno, Cechy]) -> Firma:
    return Firma(
        id="firma-probna",
        nazwa="Firma próbna",
        okresy=tuple(OkresCech(okno=okno, cechy=cechy) for okno, cechy in okresy),
    )


def _od(dzien: date) -> Okno:
    return Okno(od=dzien, do=None)


def _w_roku(*miesiace: int) -> tuple[date, ...]:
    # Jeden wpis w połowie każdego podanego miesiąca 2026 roku, żeby trafiał w każdą część miesiąca
    return tuple(date(2026, m, 16) for m in miesiace)


def _bez_miesiecy(*pominiete: int) -> tuple[date, ...]:
    return _w_roku(*(m for m in range(1, 13) if m not in pominiete))


def _wiersz(wynik: WynikKompletnosci, miesiac: int, czesc: int = 0) -> WierszKompletnosci:
    return next(w for w in wynik.wiersze if w.id == miesiac * 10 + czesc)


def _kompletnosc(k: Kontekst, miesiac: Okres) -> WynikKompletnosci:
    return usluga_kompletnosc.kompletnosc(k, PokazKompletnosc(miesiac=miesiac))


def test_3_1_rok_z_luka_ma_dziesiec_wierszy_i_jedna_uwage(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(poczatek=date(2026, 3, 15), wpisy={Ksiega.KPIR: _w_roku(3, 4, 5, 6, 8, 9, 10, 11)})
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 3, 15)), KPIR)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 11))
    assert wynik.rok == 2026
    assert len(wynik.wiersze) == 10
    assert sum(1 for w in wynik.wiersze if w.stan is StanMiesiaca.SA_WPISY) == 8
    assert _wiersz(wynik, 7).stan is StanMiesiaca.BRAK_WPISOW
    assert _wiersz(wynik, 12).stan is StanMiesiaca.TRWA
    assert wynik.brakuje == 1
    assert wynik.niesprawdzone == 0
    assert wynik.uwagi == ("Miesiące bez wpisów: 1. Sprawdź, czy niczego nie pominięto.",)
    assert _wiersz(wynik, 3).id == 30
    assert _wiersz(wynik, 3).dni == "15.03.2026 do 31.03.2026"


def test_3_2_grudzien_bez_wpisu_przy_zegarze_31_12_trwa(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(wpisy={Ksiega.KPIR: _bez_miesiecy(12)}))
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 12)), 12).stan is StanMiesiaca.TRWA


def test_3_3_grudzien_bez_wpisu_po_31_12_brak_wpisow(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(wpisy={Ksiega.KPIR: _bez_miesiecy(12)}))
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2027, 1, 1))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 12)), 12).stan is StanMiesiaca.BRAK_WPISOW


def test_3_4_grudzien_z_wpisem_ma_wpisy(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(wpisy={Ksiega.KPIR: _w_roku(*range(1, 13))}))
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 12)), 12).stan is StanMiesiaca.SA_WPISY


def test_3_5_lipiec_cały_zawieszony_bez_wpisu(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(zawieszenia=(Okno(date(2026, 7, 1), date(2026, 7, 31)),), wpisy={Ksiega.KPIR: _bez_miesiecy(7)})
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.ZAWIESZONY


def test_3_6_zawieszenie_od_drugiego_nie_pokrywa_pierwszego(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(zawieszenia=(Okno(date(2026, 7, 2), date(2026, 7, 31)),), wpisy={Ksiega.KPIR: _bez_miesiecy(7)})
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.BRAK_WPISOW


def test_3_7_dwa_sasiednie_zawieszenia_pokrywaja_miesiac(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(
        zawieszenia=(Okno(date(2026, 7, 1), date(2026, 7, 15)), Okno(date(2026, 7, 16), date(2026, 7, 31))),
        wpisy={Ksiega.KPIR: _bez_miesiecy(7)},
    )
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.ZAWIESZONY


def test_3_8_zawieszenie_bez_konca_pokrywa_miesiac(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(zawieszenia=(Okno(date(2026, 6, 1), None),), wpisy={Ksiega.KPIR: _bez_miesiecy(7)})
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.ZAWIESZONY


def test_3_9_zawieszony_miesiac_z_wpisem_ma_wpisy(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(
        zawieszenia=(Okno(date(2026, 7, 1), date(2026, 7, 31)),),
        wpisy={Ksiega.KPIR: _w_roku(*range(1, 13))},
    )
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.SA_WPISY


def test_3_10_ryczalt_od_najstarszego_okresu_daje_dwanascie_wierszy_za_rok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ustaw(monkeypatch, _Swiat(poczatek=date(2020, 1, 1)))
    k = _k(_firma((_od(date(2020, 1, 1)), RYCZALT)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2025, 1))
    assert wynik.rok == 2025
    assert len(wynik.wiersze) == 12
    assert all(w.ksiega is Ksiega.EWIDENCJA_RYCZALTU for w in wynik.wiersze)


def test_3_11_spolka_bez_okresu_obrotowego_nie_sprawdza_i_nie_liczy_brakow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    odmowa = Odmowa("ksiegi.brak_okresu_obrotowego", KOMUNIKAT_BRAK_OKRESU, "Otwórz rok obrotowy w księgach.")
    _ustaw(monkeypatch, _Swiat(odmowy={Ksiega.KSIEGI_RACHUNKOWE: odmowa}))
    k = _k(_firma((_od(date(2026, 1, 1)), SPOLKA_ZOO)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 1))
    assert all(w.stan is StanMiesiaca.NIE_SPRAWDZONO for w in wynik.wiersze)
    assert all(w.powod == KOMUNIKAT_BRAK_OKRESU for w in wynik.wiersze)
    assert wynik.brakuje == 0
    assert wynik.niesprawdzone == 12
    assert wynik.uwagi == ("Nie sprawdzono: 12. Powód stoi w panelu.",)


def test_3_12_spolka_maj_z_dekretem_ma_wpisy_a_czerwiec_z_bilansem_nie(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(wpisy={Ksiega.KSIEGI_RACHUNKOWE: _w_roku(5)}))
    k = _k(_firma((_od(date(2026, 1, 1)), SPOLKA_ZOO)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 5))
    assert _wiersz(wynik, 5).stan is StanMiesiaca.SA_WPISY
    assert _wiersz(wynik, 6).stan is StanMiesiaca.BRAK_WPISOW


def test_3_13_zmiana_ksiegi_w_srodku_miesiaca_daje_dwa_wiersze(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(
        wpisy={
            Ksiega.KPIR: (date(2026, 9, 5),),
            Ksiega.KSIEGI_RACHUNKOWE: (date(2026, 9, 20),),
        }
    )
    _ustaw(monkeypatch, swiat)
    k = _k(
        _firma((Okno(date(2026, 1, 1), date(2026, 9, 14)), KPIR), (_od(date(2026, 9, 15)), RACHUNKOWE)),
        date(2026, 12, 31),
    )
    wynik = _kompletnosc(k, Okres.miesiac(2026, 9))
    pierwszy = _wiersz(wynik, 9, 0)
    drugi = _wiersz(wynik, 9, 1)
    assert pierwszy.id == 90
    assert pierwszy.ksiega is Ksiega.KPIR
    assert pierwszy.dni == "01.09.2026 do 14.09.2026"
    assert drugi.id == 91
    assert drugi.ksiega is Ksiega.KSIEGI_RACHUNKOWE
    assert drugi.dni == "15.09.2026 do 30.09.2026"


def test_3_14_dni_bez_cech_sa_osobna_czescia_bez_ksiegi(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(poczatek=date(2026, 2, 1)))
    k = _k(_firma((_od(date(2026, 2, 10)), KPIR)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 2))
    bez_formy = _wiersz(wynik, 2, 0)
    assert bez_formy.ksiega is None
    assert bez_formy.stan is StanMiesiaca.NIE_SPRAWDZONO
    assert bez_formy.powod == POWOD_BEZ_FORMY
    assert bez_formy.dni == "01.02.2026 do 09.02.2026"
    z_ksiega = _wiersz(wynik, 2, 1)
    assert z_ksiega.ksiega is Ksiega.KPIR
    assert z_ksiega.dni == "10.02.2026 do 28.02.2026"


def test_adres_wiersza_bez_ksiegi_jest_pusty_a_z_ksiega_prowadzi_do_dziennika(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ustaw(monkeypatch, _Swiat(poczatek=date(2026, 2, 1)))
    k = _k(_firma((_od(date(2026, 2, 10)), KPIR)), date(2026, 12, 31))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 2))
    operacja = OPERACJE[0]
    assert isinstance(operacja.wynik, WynikLista)
    adres = operacja.wynik.kolumny[0].adres
    assert adres is not None
    assert adres(_wiersz(wynik, 2, 0)) == ""
    assert adres(_wiersz(wynik, 2, 1)) == "/op/kpir/ksiega?miesiac=2026-02"


def test_3_15_rok_z_przyszlosci_odmawia_przy_polu_miesiac(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat())
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    with pytest.raises(Odmowa) as blad:
        _kompletnosc(k, Okres.miesiac(2027, 1))
    assert blad.value.kod == "doradca.rok_przyszly"
    assert blad.value.pole == "miesiac"
    assert blad.value.co_dalej == "Wybierz rok bieżący albo wcześniejszy."


def test_3_16_rok_przed_poczatkiem_odmawia_a_pierwszy_rok_dziala(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(poczatek=date(2025, 1, 1)))
    k = _k(_firma((_od(date(2025, 1, 1)), KPIR)), date(2026, 12, 31))
    with pytest.raises(Odmowa) as blad:
        _kompletnosc(k, Okres.miesiac(2024, 12))
    assert blad.value.kod == "doradca.rok_przed_poczatkiem"
    assert blad.value.co_dalej == "Wybierz rok od 2025."
    assert _kompletnosc(k, Okres.miesiac(2025, 1)).rok == 2025


def test_3_17_rok_po_zaprzestaniu_odmawia_a_wiersze_koncza_sie_w_czerwcu(monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, _Swiat(poczatek=date(2026, 1, 1), zaprzestanie=date(2026, 6, 30)))
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2027, 2, 10))
    wynik = _kompletnosc(k, Okres.miesiac(2026, 1))
    assert {w.miesiac.od.month for w in wynik.wiersze} == {1, 2, 3, 4, 5, 6}
    assert _wiersz(wynik, 6).dni == "01.06.2026 do 30.06.2026"
    with pytest.raises(Odmowa) as blad:
        _kompletnosc(k, Okres.miesiac(2027, 1))
    assert blad.value.kod == "doradca.rok_po_zakonczeniu"
    assert blad.value.co_dalej == "Wybierz rok do 2026."


def test_3_18_storno_zostawia_brak_a_poprawka_przywraca_wpisy(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(poczatek=date(2026, 1, 1))
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), KPIR)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.BRAK_WPISOW
    swiat.wpisy = {Ksiega.KPIR: (date(2026, 7, 16),)}
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.SA_WPISY


def test_3_19_ryczalt_z_samym_najmem_prywatnym_nie_ma_wpisow(monkeypatch: pytest.MonkeyPatch) -> None:
    # Najem prywatny nie wchodzi do liczby wpisów ryczałtu, więc miesiąc tylko z nim nie ma wpisów
    _ustaw(monkeypatch, _Swiat(poczatek=date(2026, 1, 1)))
    k = _k(_firma((_od(date(2026, 1, 1)), RYCZALT)), date(2026, 12, 31))
    assert _wiersz(_kompletnosc(k, Okres.miesiac(2026, 7)), 7).stan is StanMiesiaca.BRAK_WPISOW


def test_3_20_nowa_firma_bez_wpisow_i_faktur_potem_z_zakupem_juz_nie(monkeypatch: pytest.MonkeyPatch) -> None:
    swiat = _Swiat(poczatek=date(2026, 12, 3))
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 12, 3)), KPIR)), date(2026, 12, 31))
    assert usluga_kompletnosc.nowa_firma(k) is True
    swiat.zakupy = (object(),)
    assert usluga_kompletnosc.nowa_firma(k) is False


def test_3_21_nowa_spolka_bez_okresu_obrotowego_i_odmowa_faktur(monkeypatch: pytest.MonkeyPatch) -> None:
    odmowa_ksiag = Odmowa("ksiegi.brak_okresu_obrotowego", KOMUNIKAT_BRAK_OKRESU, "Otwórz rok obrotowy w księgach.")
    swiat = _Swiat(poczatek=date(2026, 1, 1), odmowy={Ksiega.KSIEGI_RACHUNKOWE: odmowa_ksiag})
    _ustaw(monkeypatch, swiat)
    k = _k(_firma((_od(date(2026, 1, 1)), SPOLKA_ZOO)), date(2026, 12, 31))
    assert usluga_kompletnosc.nowa_firma(k) is True
    swiat.faktury_odmowa = Odmowa("faktury.odczyt_niedostepny", "Nie można odczytać faktur.", "Sprawdź bazę.")
    assert usluga_kompletnosc.nowa_firma(k) is False
