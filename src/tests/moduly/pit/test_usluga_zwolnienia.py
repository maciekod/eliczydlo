"""Usługa prawa do zwolnienia przychodów: zwolnienie roku, limit pozostały i zapis tytułów na bazie w pamięci.

Oczekiwane wartości są przepisane z tabeli przykładów, a nie liczone funkcjami, które testujemy.
Przychody ksiąg i ewidencji ryczałtu oraz dane PIT-11 są podstawiane atrapami, bo testy nie mają tych modułów.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.kpir.dane_dochod import PrzychodDniaKsiegi
from eliczydlo.moduly.pit import usluga_zwolnienia as usluga
from eliczydlo.moduly.pit.dane_informacje import InformacjaPit, RodzajInformacji, ZrodloInformacji
from eliczydlo.moduly.pit.dane_zwolnienia import (
    KOD_BRAK_PLATNIKOW,
    KOD_BRAK_TYTULU,
    KOD_KSIEGI,
    CofnijTytul,
    Plec,
    PozostalyLimitZwolnienia,
    PytanieZwolnienia,
    TytulZwolnienia,
    ZapiszPlatnikow,
    ZapiszRodzine,
    ZapiszSenior,
)
from eliczydlo.moduly.ryczalt.dane import Punkt, ZrodloPrzychodu
from eliczydlo.moduly.ryczalt.dane_ewidencja import RodzajWpisu
from eliczydlo.moduly.ryczalt.dane_podatnik import CzescWpisu
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat, Wspolnik
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.moduly.rdzen import usluga_zapisy
from eliczydlo.silnik.porty import Porty
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

ROK = 2026
ZA_ROKU = Zegar(datetime(2027, 1, 2, 10, 0, tzinfo=UTC))
OKNO_ROKU = Okno(date(ROK, 1, 1), None)


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: Przepisy) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "zwolnienie_prawo.sqlite")
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "INSERT INTO podmiot (id, nip, data_rozpoczecia, utworzono) VALUES (1, '1234567890', '2026-01-01', '')"
    )
    conn.commit()
    yield replace(kontekst_testowy(conn), przepisy=przepisy, porty=Porty.zabronione())
    conn.close()


@pytest.fixture(autouse=True)
def osoby_i_atrapy(monkeypatch: pytest.MonkeyPatch) -> None:
    # Wspólnik o numerze n ma osobę n, a tabela wspólników leży poza tym testem.
    def osoba(_k: Kontekst, wspolnik_id: str | None) -> int | None:
        return None if wspolnik_id is None else int(wspolnik_id)

    def brak_informacji(_k: Kontekst, _rok: int, _wspolnik_id: str | None) -> tuple[InformacjaPit, ...]:
        return ()

    monkeypatch.setattr(usluga, "osoba_wspolnika", osoba)
    monkeypatch.setattr(usluga, "informacje_roku", brak_informacji)
    _kpir(monkeypatch)


def _kpir(monkeypatch: pytest.MonkeyPatch, *dni: tuple[str, str]) -> None:
    # Dzień i kwota po zapisach księgi, także ujemna, bo storno wchodzi w swoim dniu.
    pozycje = tuple(PrzychodDniaKsiegi(dzien=date.fromisoformat(dzien), kwota=Decimal(kwota)) for dzien, kwota in dni)

    def przychody(_k: Kontekst, okres: Okres) -> tuple[PrzychodDniaKsiegi, ...]:
        return tuple(p for p in pozycje if okres.od <= p.dzien <= okres.do)

    monkeypatch.setattr("eliczydlo.moduly.kpir.usluga.przychody_dni", przychody)


def _ewidencja(monkeypatch: pytest.MonkeyPatch, *wpisy: CzescWpisu) -> None:
    def czesci(_k: Kontekst, _p: object) -> tuple[CzescWpisu, ...]:
        return wpisy

    monkeypatch.setattr(usluga, "czesci_wpisow", czesci)


def _wpis(dzien: str, przychod: str, zrodlo: ZrodloPrzychodu = ZrodloPrzychodu.DZIALALNOSC) -> CzescWpisu:
    return CzescWpisu(
        wpis_id=1,
        data_uzyskania=date.fromisoformat(dzien),
        rodzaj=RodzajWpisu.PRZYCHOD,
        punkt=Punkt.P1,
        zrodlo=zrodlo,
        stawka=Decimal("0.17"),
        przychod=Decimal(przychod),
    )


def _informacja(zwolnione: str | None, numer: int) -> InformacjaPit:
    return InformacjaPit(
        id=numer,
        rok=ROK,
        rodzaj=RodzajInformacji.PIT_11,
        platnik_nazwa="Fikcyjny płatnik",
        platnik_nip="1234567890",
        zrodlo=ZrodloInformacji.STOSUNEK_PRACY,
        przychod=Decimal("0"),
        koszty=Decimal("0"),
        dochod=Decimal("0"),
        zaliczka=Decimal("0"),
        skladki_spoleczne=Decimal("0"),
        zwolnione=None if zwolnione is None else Decimal(zwolnione),
        uwagi=None,
    )


def _po_koniec_roku(k: Kontekst) -> Kontekst:
    return replace(k, zegar=ZA_ROKU)


def _spolka(k: Kontekst, opodatkowanie: Opodatkowanie = Opodatkowanie.SKALA, ksiega: Ksiega = Ksiega.KPIR) -> Kontekst:
    # Dwóch wspólników po połowie, każdy z tą samą formą opodatkowania.
    wspolnicy = (
        Wspolnik("1", "Pierwszy", 1, 2, opodatkowanie, OKNO_ROKU),
        Wspolnik("2", "Drugi", 1, 2, opodatkowanie, OKNO_ROKU),
    )
    cechy = Cechy(Forma.SPOLKA_CYWILNA, ksiega, Opodatkowanie.U_WSPOLNIKOW, StatusVat.CZYNNY)
    firma = Firma(id="spolka", nazwa="Spółka", okresy=(OkresCech(OKNO_ROKU, cechy),), wspolnicy=wspolnicy)
    return replace(k, firma=firma)


def _firma_ryczaltu(k: Kontekst) -> Kontekst:
    cechy = Cechy(Forma.JDG, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT, StatusVat.ZWOLNIONY)
    return replace(k, firma=Firma(id="ryczalt", nazwa="Ryczałt", okresy=(OkresCech(OKNO_ROKU, cechy),)))


def _zwolnione(k: Kontekst, wspolnik_id: str | None = None, rok: int = ROK) -> Decimal:
    wynik = usluga.zwolnienie_roku(k, PytanieZwolnienia(rok, date(rok, 12, 31), wspolnik_id))
    return wynik.kwota("zwolnione_dzialalnosc").wartosc


# Rodzina z czworgiem dzieci: rok trwa, płatnicy wpisani zerem, przychód z księgi.
def test_pozostaly_limit_po_czterech_miesiacach(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _kpir(
        monkeypatch,
        ("2026-01-15", "10000"),
        ("2026-02-15", "10000"),
        ("2026-03-15", "10000"),
        ("2026-04-15", "10000"),
    )
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    limit = usluga.pozostaly_limit_zwolnienia(k, date(2026, 5, 1), None)
    assert limit.prawo is True
    assert limit.limit_roku == Decimal("85528")
    assert limit.wykorzystano == Decimal("30000")
    assert limit.pozostalo == Decimal("55528")


def test_bez_prawa_limit_zero_i_bez_pytania_o_platnikow(k: Kontekst) -> None:
    # Bez tytułu nie ma kwoty z płatników do wpisania, więc brak wpisu nie może zatrzymać odczytu.
    limit = usluga.pozostaly_limit_zwolnienia(k, date(2026, 5, 1), None)
    assert limit == PozostalyLimitZwolnienia(
        prawo=False, limit_roku=Decimal("85528"), wykorzystano=Decimal(0), pozostalo=Decimal(0)
    )


def test_rok_trwa_bez_kwoty_od_platnikow_odmawia(k: Kontekst) -> None:
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    with pytest.raises(Odmowa) as blad:
        usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), None))
    assert blad.value.kod == KOD_BRAK_PLATNIKOW
    assert blad.value.pole == "zwolnione_u_platnikow"


def test_storno_w_lutym_zmniejsza_sume(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _kpir(monkeypatch, ("2026-01-10", "10000"), ("2026-02-10", "-5000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    assert _zwolnione(k) == Decimal("5000")


def test_wspolnik_z_udzialem_polowy_liczy_swoja_czesc(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _spolka(k)
    _kpir(monkeypatch, ("2026-01-20", "20000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, "1"))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), "1"))
    assert _zwolnione(k, "1") == Decimal("10000")


def test_ryczalt_wpisy_bez_drugiego_udzialu(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    # Część wpisu już jest po udziale, więc mnożenie przez udział drugi raz zmniejszyłoby wynik.
    k = _spolka(k, Opodatkowanie.RYCZALT, Ksiega.EWIDENCJA_RYCZALTU)
    _ewidencja(monkeypatch, _wpis("2026-01-20", "10000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, "1"))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), "1"))
    assert _zwolnione(k, "1") == Decimal("10000")


def test_senior_ryczalt_liczy_od_dnia_po_urodzinach(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _firma_ryczaltu(k)
    _ewidencja(monkeypatch, _wpis("2026-06-15", "5000"), _wpis("2026-06-16", "3000"))
    usluga.zapisz_seniora(k, ZapiszSenior(ROK, Plec.MEZCZYZNA, date(1961, 6, 15), True, False, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    wynik = usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), None))
    assert wynik.kwota("zwolnione_dzialalnosc").wartosc == Decimal("3000")
    assert wynik.ustalenie("wiek").wartosc == date(2026, 6, 15)


def test_ryczalt_pomija_przychod_z_najmu_prywatnego(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _firma_ryczaltu(k)
    _ewidencja(
        monkeypatch,
        _wpis("2026-03-01", "8000"),
        _wpis("2026-03-02", "2000", ZrodloPrzychodu.NAJEM_PRYWATNY),
    )
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    assert _zwolnione(k) == Decimal("8000")


def test_cofniecie_prawa_i_nowy_wpis(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _kpir(monkeypatch, ("2026-01-10", "10000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    cofniety = usluga.cofnij_tytul(k, CofnijTytul(ROK, TytulZwolnienia.RODZINA, "Pomyłka w danych.", None))
    assert cofniety.ustalenie("prawo").wartosc is False
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    assert _zwolnione(k) == Decimal("10000")


def test_dwaj_wspolnicy_maja_osobne_prawa(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _spolka(k)
    _kpir(monkeypatch, ("2026-01-20", "20000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, "1"))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), "1"))
    assert _zwolnione(k, "1") == Decimal("10000")
    # Drugi wspólnik nie ma tytułu, więc nie dostaje zwolnienia i nie musi wpisywać płatników.
    assert _zwolnione(k, "2") == Decimal(0)
    assert usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), "2")).ustalenie("prawo").wartosc is False


def test_rok_zakonczony_sumuje_pit_11(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _po_koniec_roku(k)
    _kpir(monkeypatch, ("2026-01-15", "80000"))
    monkeypatch.setattr(
        usluga, "informacje_roku", lambda _k, _rok, _w: (_informacja("10000", 1), _informacja("5000", 2))
    )
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    assert _zwolnione(k) == Decimal("70528")


def test_rok_zakonczony_z_pusta_kwota_w_pit_11_odmawia(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _po_koniec_roku(k)
    monkeypatch.setattr(usluga, "informacje_roku", lambda _k, _rok, _w: (_informacja(None, 1),))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    with pytest.raises(Odmowa) as blad:
        _zwolnione(k)
    assert blad.value.kod == KOD_BRAK_PLATNIKOW


def test_rok_zakonczony_bez_pit_11_liczy_wpisana_kwote(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _po_koniec_roku(k)
    _kpir(monkeypatch, ("2026-01-15", "90000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    assert _zwolnione(k) == Decimal("85528")


def test_spolka_zakonczony_rok_bierze_pit_11_wspolnika(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _po_koniec_roku(_spolka(k))
    _kpir(monkeypatch, ("2026-01-20", "20000"))

    def informacje(_k: Kontekst, _rok: int, wspolnik_id: str | None) -> tuple[InformacjaPit, ...]:
        return (_informacja("10000", 1),) if wspolnik_id == "1" else (_informacja("5000", 2),)

    monkeypatch.setattr(usluga, "informacje_roku", informacje)
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, "1"))
    wynik = usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), "1"))
    # Z limitu 85 528 zostaje po 10 000 z PIT-11 pierwszego wspólnika i po 10 000 jego zwolnienia.
    assert wynik.kwota("limit_pozostaly").wartosc == Decimal("65528")


def test_zwolnienie_roku_dwa_razy_daje_ten_sam_wynik(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _kpir(monkeypatch, ("2026-01-10", "10000"))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    pierwszy = usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), None))
    drugi = usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), None))
    assert pierwszy == drugi


def test_ksiegi_rachunkowe_odmawia_do_czasu_krok_12a(k: Kontekst) -> None:
    cechy = Cechy(Forma.JDG, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.SKALA, StatusVat.CZYNNY)
    k = replace(k, firma=Firma(id="ksiegi", nazwa="Księgi", okresy=(OkresCech(OKNO_ROKU, cechy),)))
    usluga.zapisz_rodzine(k, ZapiszRodzine(ROK, 4, None))
    with pytest.raises(Odmowa) as blad:
        usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), None))
    assert blad.value.kod == KOD_KSIEGI


@pytest.mark.parametrize(
    ("opodatkowanie", "wspolnik_id", "kod"),
    [
        (Opodatkowanie.CIT, None, "pit.podatnik_nie_osoba"),
        (Opodatkowanie.U_WSPOLNIKOW, None, "pit.licz_dla_wspolnika"),
    ],
)
def test_forma_bez_osoby_odmawia(
    k: Kontekst, opodatkowanie: Opodatkowanie, wspolnik_id: str | None, kod: str
) -> None:
    if opodatkowanie is Opodatkowanie.CIT:
        cechy = Cechy(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY)
        k = replace(k, firma=Firma(id="zoo", nazwa="Spółka", okresy=(OkresCech(OKNO_ROKU, cechy),)))
    else:
        k = _spolka(k)
    with pytest.raises(Odmowa) as blad:
        usluga.zwolnienie_roku(k, PytanieZwolnienia(ROK, date(ROK, 12, 31), wspolnik_id))
    assert blad.value.kod == kod


def test_platnicy_ponad_limit_odmawia_i_nic_nie_zapisuje(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        usluga.zapisz_platnikow(k, ZapiszPlatnikow(ROK, Decimal("85529"), None))
    assert blad.value.kod == "pit.zwolnienie_u_platnikow_ponad_limit"
    assert _kwota_platnikow(k) is None


def test_cofniecie_nieistniejacego_tytulu_odmawia(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        usluga.cofnij_tytul(k, CofnijTytul(ROK, TytulZwolnienia.SENIOR, "Brak tytułu.", None))
    assert blad.value.kod == KOD_BRAK_TYTULU


def _kwota_platnikow(k: Kontekst) -> Decimal | None:
    return usluga_zapisy.kwota_wpisana(
        k, usluga.RODZAJ_PLATNIKOW, usluga.KOD_PLATNIKOW, Okres.rok(ROK), None
    )
