"""Kartoteka wspólnika: poprawa okresu, decyzje, wycofanie i odczyty (N07-1-9).

Oczekiwane wartości są z opisu kroku i z przykładów V-01 do V-08, a nie z funkcji testowanych.
Zegar stoi na 2.01.2027. Dane są fikcyjne, a numery PESEL i NIP mają poprawne sumy kontrolne.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from eliczydlo.moduly.rdzen import usluga_zlozenia
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.dane_zlozenia import KanalZlozenia, NoweZlozenie, StatusZlozenia, ZrodloZlozenia
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus import baza, operacje_wspolnik, usluga_kartoteka, usluga_reczna, usluga_wspolnik_odczyt
from eliczydlo.moduly.zus import usluga_wycofanie
from eliczydlo.moduly.zus.dane_kartoteka import (
    PodstawaZdrowotnej,
    RodzajSkladki,
    RodzajWspolnika,
    Skladka,
    TytulSkladek,
    WybierzTytul,
    ZapiszOkres,
    ZapiszOkresWspolnika,
    ZmienChorobowa,
    ZmianaPodstawy,
)
from eliczydlo.moduly.zus.dane_wspolnik import (
    CofnijDecyzjeWspolnika,
    DecyzjaWspolnika,
    PokazOkresyWspolnika,
    TabelaOkna,
    WycofajOkno,
    WynikTytulu,
    nazwa_tytulu,
)
from eliczydlo.moduly.zus.usluga_reczna import ZapiszSkladkeReczna
from eliczydlo.przepisy.zbior import ZbiorPrzepisow, wczytaj
from eliczydlo.silnik import potwierdzenie
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.transakcja import transakcja
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

WARSZAWA = ZoneInfo("Europe/Warsaw")
ZEGAR = Zegar(datetime(2027, 1, 2, 12, 0, tzinfo=WARSZAWA))
BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
JDG = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.CZYNNY)
SPOLKA_CYWILNA = Cechy(
    forma=Forma.SPOLKA_CYWILNA,
    ksiega=Ksiega.KPIR,
    opodatkowanie=Opodatkowanie.SKALA,
    vat=StatusVat.CZYNNY,
)
OD = date(2026, 1, 1)
ZAKRES_SPOLECZNY = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.WYPADKOWE, Skladka.ZDROWOTNE)

# Pary PESEL i NIP z poprawnymi sumami kontrolnymi, po jednej parze na osobę w teście.
PESEL_ANNY, NIP_ANNY = "85030700009", "5260250274"
PESEL_BARTOSZA, NIP_BARTOSZA = "44051401359", "1234563218"
PESEL_CELINY, NIP_CELINY = "02070803628", "8461627563"


@pytest.fixture(scope="module")
def przepisy() -> ZbiorPrzepisow:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: ZbiorPrzepisow) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "wspolnik.sqlite")
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=JDG),),
    )
    yield replace(kontekst_testowy(conn), przepisy=przepisy, zegar=ZEGAR, firma=firma)
    conn.close()


def _w_firmie(k: Kontekst, cechy: Cechy) -> Kontekst:
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2000, 1, 1), do=None), cechy=cechy),),
    )
    return replace(k, firma=firma)


def _potwierdzony(k: Kontekst, podglad: object) -> Kontekst:
    return replace(k, potwierdzony_podglad=potwierdzenie.skrot(podglad))


def _osoba(k: Kontekst, imie: str, pesel: str, nip: str, rola: Rola, kobieta: bool) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowa",
            pesel=pesel,
            data_urodzenia=None,
            kobieta=kobieta,
            nip=nip,
            rola=rola,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _spolka(k: Kontekst) -> tuple[Kontekst, int, int]:
    k = _w_firmie(k, SPOLKA_CYWILNA)
    anna = _osoba(k, "Anna", PESEL_ANNY, NIP_ANNY, Rola.WSPOLNIK, True)
    bartosz = _osoba(k, "Bartosz", PESEL_BARTOSZA, NIP_BARTOSZA, Rola.WSPOLNIK, False)
    return k, anna, bartosz


def _okres_wspolnika(k: Kontekst, osoba_id: int, *, od: date = OD, do: date | None = None) -> int:
    p = ZapiszOkresWspolnika(
        id=None,
        osoba_id=osoba_id,
        rodzaj=RodzajWspolnika.SPOLKA_OSOBOWA,
        kod_tytulu="0510",
        od=od,
        do=do,
        trwa=do is None,
        zgloszono=None,
        chorobowa=False,
        wniosek_er=False,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
    )
    podglad = usluga_kartoteka.podglad_zapisz_okres_wspolnika(k, p)
    return usluga_kartoteka.zapisz_okres_wspolnika(_potwierdzony(k, podglad), p).id


def _okres_osoby(k: Kontekst, osoba_id: int, od: date, *, kod: str = "0510", wspolpracuje_z: int | None = None) -> int:
    p = ZapiszOkres(
        id=None,
        osoba_id=osoba_id,
        kod_tytulu=kod,
        od=od,
        do=None,
        zgloszono=None,
        zakres=ZAKRES_SPOLECZNY,
        podstawa_zdrowotnej=PodstawaZdrowotnej.DOCHOD,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
        rezygnacja_z_ulgi=False,
        wspolpracuje_z=wspolpracuje_z,
    )
    podglad = usluga_kartoteka.podglad_zapisz_okres(k, p)
    return usluga_kartoteka.zapisz_okres(_potwierdzony(k, podglad), p).id


def _skladka(k: Kontekst, osoba_id: int, miesiac: date, kwota: str = "1000.00") -> None:
    p = ZapiszSkladkeReczna(
        osoba_id=osoba_id,
        wspolnik_id=None,
        miesiac=Okres.miesiac(miesiac.year, miesiac.month),
        rodzaj=RodzajSkladki.SPOLECZNE,
        kwota=Decimal(kwota),
    )
    podglad = usluga_reczna.podglad_zapisz_skladke_reczna(k, p)
    usluga_reczna.zapisz_skladke_reczna(_potwierdzony(k, podglad), p)


def _zapisz_dra(k: Kontekst, osoba_id: int, okres: str) -> None:
    # DRA składa się po miesiącu i wystarcza jako rozliczenie, które czyta korekta.
    usluga_zlozenia.zapisz_zlozenie(
        k,
        NoweZlozenie(
            kanal=KanalZlozenia.ZUS,
            rodzaj="DRA",
            okres=okres,
            zlozono=k.zegar.teraz(),
            status=StatusZlozenia.PRZYJETE,
            zrodlo=ZrodloZlozenia.RECZNIE,
            osoba_id=osoba_id,
        ),
    )


def _zmien_tytul(k: Kontekst, p: WybierzTytul) -> WynikTytulu:
    podglad = usluga_wycofanie.podglad_wybierz_tytul_wspolnika(k, p)
    return usluga_wycofanie.wybierz_tytul_wspolnika(_potwierdzony(k, podglad), p)


def _okres_zmiany(okres_id: int | None, anna: int, od: date, do: date | None = None) -> ZapiszOkresWspolnika:
    return ZapiszOkresWspolnika(
        id=okres_id,
        osoba_id=anna,
        rodzaj=RodzajWspolnika.SPOLKA_OSOBOWA,
        kod_tytulu="0510",
        od=od,
        do=do,
        trwa=do is None,
        zgloszono=None,
        chorobowa=False,
        wniosek_er=False,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
    )


# V-01: okres wspólnika bez `do` i bez `trwa` odmawia kodem zus.wspolnik_koniec_okresu i nic nie zapisuje.
def test_v01_koniec_okresu_wspolnika_wymaga_wyboru(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    p = replace(_okres_zmiany(None, anna, OD), trwa=False, do=None)
    with pytest.raises(Odmowa) as blad:
        usluga_kartoteka.podglad_zapisz_okres_wspolnika(k, p)
    assert blad.value.kod == "zus.wspolnik_koniec_okresu"
    assert usluga_kartoteka.okresy_wspolnika(k, anna, Okres(date(1, 1, 1), date(9999, 12, 31))) == ()


# V-02: poprawka początku z 16.04.2026 na 17.04.2026 pokazuje przed i po oraz kwiecień do korekty.
def test_v02_poprawka_poczatku_pokazuje_kwiecien_do_korekty(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna, od=date(2026, 4, 16))
    _zapisz_dra(k, anna, "2026-04")
    p = _okres_zmiany(okres_id, anna, date(2026, 4, 17))
    podglad = usluga_kartoteka.podglad_zapisz_okres_wspolnika(k, p)
    assert "16.04.2026" in podglad.przed
    assert "17.04.2026" in podglad.po
    assert [miesiac.od for miesiac in podglad.do_korekty] == [date(2026, 4, 1)]


# V-03: druga zmiana tytułu od pierwszego miesiąca okresu jest przyjęta, a komunikat mówi „od 04.2026”.
def test_v03_druga_zmiana_tytulu_od_pierwszego_miesiaca(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna, od=date(2026, 4, 16))
    _zmien_tytul(k, WybierzTytul(okres_wspolnika_id=okres_id, od=date(2026, 4, 1), tytul=TytulSkladek.JDG))
    wynik = _zmien_tytul(
        k, WybierzTytul(okres_wspolnika_id=okres_id, od=date(2026, 4, 1), tytul=TytulSkladek.WSPOLNIK)
    )
    assert wynik.tytul is TytulSkladek.WSPOLNIK
    assert wynik.od == date(2026, 4, 1)
    assert operacje_wspolnik.zdanie_tytulu(wynik) == "Składki z tytułu wspólnika od 04.2026."


# V-04: tytuł od miesiąca sprzed okresu odmawia kodem zus.tytul_poza_okresem.
def test_v04_tytul_od_miesiaca_sprzed_okresu_odmawia(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna, od=date(2026, 4, 16))
    p = WybierzTytul(okres_wspolnika_id=okres_id, od=date(2026, 3, 1), tytul=TytulSkladek.JDG)
    with pytest.raises(Odmowa) as blad:
        usluga_wycofanie.podglad_wybierz_tytul_wspolnika(k, p)
    assert blad.value.kod == "zus.tytul_poza_okresem"


# V-05: po wycofaniu okresu nowy zapis na te same dni jest przyjęty.
def test_v05_wycofany_okres_nie_blokuje_nowego(k: Kontekst) -> None:
    wlasciciel = _osoba(k, "Jan", PESEL_BARTOSZA, NIP_BARTOSZA, Rola.WLASCICIEL, False)
    okres_id = _okres_osoby(k, wlasciciel, date(2026, 4, 16))
    p = WycofajOkno(tabela=TabelaOkna.OKRES, wiersz_id=okres_id, powod="Pomyłka w dacie.")
    usluga_wycofanie.wycofaj_okno(_potwierdzony(k, usluga_wycofanie.podglad_wycofaj_okno(k, p)), p)
    wycofany = baza.wiersz_okna(k.conn, "okres_ubezpieczenia", okres_id)
    assert wycofany is not None and wycofany[3] is True
    nowy_id = _okres_osoby(k, wlasciciel, date(2026, 4, 16))
    assert nowy_id != okres_id


# V-06: wycofanie bez powodu odmawia, a drugie wycofanie tego samego wpisu mówi, że już wycofany.
def test_v06_wycofanie_bez_powodu_i_drugi_raz(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna)
    bez_powodu = WycofajOkno(tabela=TabelaOkna.OKRES_WSPOLNIKA, wiersz_id=okres_id, powod="   ")
    with pytest.raises(Odmowa) as blad:
        usluga_wycofanie.podglad_wycofaj_okno(k, bez_powodu)
    assert blad.value.kod == "zus.brak_powodu"
    p = WycofajOkno(tabela=TabelaOkna.OKRES_WSPOLNIKA, wiersz_id=okres_id, powod="Wykreślenie ze spółki.")
    usluga_wycofanie.wycofaj_okno(_potwierdzony(k, usluga_wycofanie.podglad_wycofaj_okno(k, p)), p)
    with pytest.raises(Odmowa) as drugi:
        usluga_wycofanie.podglad_wycofaj_okno(k, p)
    assert drugi.value.kod == "zus.juz_wycofany"


def _okno_wspolnika(conn: sqlite3.Connection, osoba_id: int, nazwa: str, od: date) -> int:
    # Okno wspolnika wstawia sie wprost, jak w testach zus_kartoteka, bo zapis okna nie jest w tym kroku.
    kursor = conn.execute(
        'INSERT INTO wspolnik (nazwa, udzial_licznik, udzial_mianownik, forma, od, "do", utworzono, osoba_id) '
        "VALUES (?, 1, 2, 'SKALA', ?, NULL, '2026-01-01T00:00:00.000Z', ?)",
        (nazwa, od.isoformat(), osoba_id),
    )
    return int(kursor.lastrowid or 0)


# V-07: wycofanie zapisów osoby z wpisami za trzy miesiące na dwóch oknach wspólnika oddaje 3, a odczyt jest pusty.
# Miesiące 1 i 2 stać idzie na pierwsze okno, 3 na drugie, więc wycofanie musi objesć oba.
def test_v07_wycofanie_zapisow_osoby_z_dwoma_oknami_oddaje_liczbe_miesiecy(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    _okres_wspolnika(k, anna)
    pierwsze = _okno_wspolnika(k.conn, anna, "Anna", OD)
    drugie = _okno_wspolnika(k.conn, anna, "Anna druga", date(2026, 2, 1))
    for okno, miesiac in ((pierwsze, date(2026, 1, 1)), (pierwsze, date(2026, 2, 1)), (drugie, date(2026, 3, 1))):
        p = ZapiszSkladkeReczna(
            osoba_id=None,
            wspolnik_id=okno,
            miesiac=Okres.miesiac(miesiac.year, miesiac.month),
            rodzaj=RodzajSkladki.SPOLECZNE,
            kwota=Decimal("1000.00"),
        )
        podglad = usluga_reczna.podglad_zapisz_skladke_reczna(k, p)
        usluga_reczna.zapisz_skladke_reczna(_potwierdzony(k, podglad), p)
    assert len(usluga_wspolnik_odczyt.skladki_miesiecy(k, anna, None)) == 3
    with transakcja(k.conn):
        liczba = usluga_wspolnik_odczyt.wycofaj_zapisy_osoby(k, anna, "Wykreślenie ze spółki.")
    assert liczba == 3
    assert usluga_wspolnik_odczyt.skladki_miesiecy(k, anna, None) == ()


# V-08: osoba współpracująca z wspólnikiem blokuje wycofanie kodem zus.ma_wspolpracujacych, a nic się nie cofa.
def test_v08_osoba_wspolpracujaca_blokuje_wycofanie(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    _okres_wspolnika(k, anna)
    _skladka(k, anna, date(2026, 1, 1))
    celina = _osoba(k, "Celina", PESEL_CELINY, NIP_CELINY, Rola.OSOBA_WSPOLPRACUJACA, True)
    _okres_osoby(k, celina, OD, kod="0511", wspolpracuje_z=anna)
    with pytest.raises(Odmowa) as blad:
        with transakcja(k.conn):
            usluga_wspolnik_odczyt.wycofaj_zapisy_osoby(k, anna, "Wykreślenie ze spółki.")
    assert blad.value.kod == "zus.ma_wspolpracujacych"
    assert len(baza.czynne_skladki_osoby(k.conn, anna)) == 1


def test_skladki_miesiecy_zwraca_brak_zdrowotnej_jako_none(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    _okres_wspolnika(k, anna)
    _skladka(k, anna, date(2026, 1, 1), "1000.00")
    wynik = usluga_wspolnik_odczyt.skladki_miesiecy(k, anna, None)
    assert [w.miesiac.od for w in wynik] == [date(2026, 1, 1)]
    assert wynik[0].spoleczne == Decimal("1000.00")
    assert wynik[0].zdrowotna is None


def test_lista_okresow_pokazuje_brak_tytulu_i_tytul_po_zmianie(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna, od=date(2026, 4, 16))
    lista = usluga_wspolnik_odczyt.lista_okresow_wspolnika(k, PokazOkresyWspolnika(osoba_id=anna))
    assert lista.wiersze[0].tytul is None
    assert lista.uwagi == ("Okres od 16.04.2026 nie ma wpisanego tytułu.",)
    _zmien_tytul(k, WybierzTytul(okres_wspolnika_id=okres_id, od=date(2026, 4, 1), tytul=TytulSkladek.WSPOLNIK))
    lista = usluga_wspolnik_odczyt.lista_okresow_wspolnika(k, PokazOkresyWspolnika(osoba_id=anna))
    assert lista.wiersze[0].tytul is TytulSkladek.WSPOLNIK
    assert lista.uwagi == ()


def test_cofniecie_decyzji_przywraca_poprzednia(k: Kontekst) -> None:
    k, anna, _ = _spolka(k)
    okres_id = _okres_wspolnika(k, anna)
    zmiana = ZmienChorobowa(okres_wspolnika_id=okres_id, od=date(2026, 6, 1), chorobowa=True)
    zmiana_id = usluga_kartoteka.zmien_chorobowa(
        _potwierdzony(k, usluga_kartoteka.podglad_zmien_chorobowa(k, zmiana)), zmiana
    ).id
    assert usluga_kartoteka.chorobowa_wspolnika(k, okres_id, date(2026, 6, 15)) is True
    cofniecie = CofnijDecyzjeWspolnika(tabela=DecyzjaWspolnika.CHOROBOWA, wiersz_id=zmiana_id, powod="Pomyłka.")
    usluga_wycofanie.cofnij_decyzje(
        _potwierdzony(k, usluga_wycofanie.podglad_cofnij_decyzje(k, cofniecie)), cofniecie
    )
    assert usluga_kartoteka.chorobowa_wspolnika(k, okres_id, date(2026, 6, 15)) is None


def test_ma_spolke_tylko_w_spolce(k: Kontekst) -> None:
    assert operacje_wspolnik.ma_spolke(k) is False
    assert operacje_wspolnik.ma_spolke(_w_firmie(k, SPOLKA_CYWILNA)) is True


def test_operacja_okresow_jest_w_spisie_operacji() -> None:
    assert "zus.wspolnik_okresy" in {op.klucz for op in operacje_wspolnik.OPERACJE}


def test_nazwa_tytulu_w_komunikacie() -> None:
    assert nazwa_tytulu(TytulSkladek.JDG) == "działalności"
    assert nazwa_tytulu(TytulSkladek.WSPOLNIK) == "wspólnika"
