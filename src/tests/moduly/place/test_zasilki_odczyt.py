"""Odczyty zasiłków dla listy płac, DRA, RSA i PIT-11: wartości z opisu odczytów.

Osoby, firmy i umowy są fikcyjne. Zasiłki i listy wpisuje się wprost do bazy, bo te testy sprawdzają to,
co czytają odczyty, a nie zapis.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.place import baza_nieobecnosci as baza
from eliczydlo.moduly.place import usluga_skladki_platnika
from eliczydlo.moduly.place.dane_nieobecnosci import KodNieobecnosci, WierszNieobecnosci
from eliczydlo.moduly.place.dane_platnik import Wyplacajacy
from eliczydlo.moduly.place.dane_umowa import DodajUmowe, Kup, RodzajUmowy
from eliczydlo.moduly.place.dane_zasilki_odczyt import GrupaZasilku, grupa_zasilku
from eliczydlo.moduly.place.usluga_skladki_platnika import skladki_platnika_miesiaca
from eliczydlo.moduly.place.usluga_umowy import dodaj_umowe
from eliczydlo.moduly.place.usluga_zasilki_odczyt import (
    KODY_ODMOW,
    nieobecnosci_do_rsa,
    skladniki_nieobecnosci,
    wynagrodzenie_platnika_za,
    zasilki_wyplacone,
)
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus.dane_kartoteka import Skladka
from eliczydlo.przepisy import zbior
from eliczydlo.silnik.baza.chwila import chwila_utc
from eliczydlo.silnik.baza.obliczenie import KwotaZapisana
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
CHWILA = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
MAJ = Okres(date(2027, 5, 1), date(2027, 5, 31))
CZERWIEC = Okres(date(2027, 6, 1), date(2027, 6, 30))
Z_CHOROBOWYM = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.CHOROBOWE, Skladka.ZDROWOTNE)


@dataclass(frozen=True, slots=True)
class _Deklaracja:
    """Fragment deklaracji, który czyta usługa: numer obliczenia wydanej DRA."""

    obliczenie_id: int | None


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    polaczenie = baza_testowa(tmp_path / "zasilki_odczyt.sqlite")
    yield replace(kontekst_testowy(polaczenie), przepisy=zbior.wczytaj())
    polaczenie.close()


def _osoba(k: Kontekst, imie: str) -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowy",
            pesel=None,
            data_urodzenia=date(1980, 1, 1),
            kobieta=False,
            nip=None,
            rola=Rola.PRACOWNIK,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _umowa(k: Kontekst) -> int:
    umowa = DodajUmowe(
        osoba_id=_osoba(k, "Jan"),
        rodzaj=RodzajUmowy.UMOWA_ZLECENIA,
        kontrakt_menedzerski=False,
        od=date(2026, 1, 1),
        do=None,
        wynagradzany=True,
        kup=Kup.BRAK,
        pit2=False,
        pit2_platnikow=None,
        wniosek_31c=False,
        inny_tytul=None,
        inny_tytul_data=None,
        zarzad_inny_platnik=None,
        wymiar_licznik=None,
        wymiar_mianownik=None,
        norma_dobowa=None,
        dzielo_na_rzecz_pracodawcy=None,
        zwolnienie_fp=None,
        zwolnienie_fp_data=None,
        naleznosc_umowy=None,
        naleznosc_nieokreslona=False,
        dzialalnosc_oswiadczenie_data=None,
        skladki=Z_CHOROBOWYM,
    )
    return dodaj_umowe(k, umowa).umowa_id


def _zasilek(
    umowa_id: int,
    kod: KodNieobecnosci,
    okres: Okres,
    *,
    kwota: str | None,
    data_wyplaty: date | None,
    wyplaca: Wyplacajacy | None = Wyplacajacy.PLATNIK,
    podwyzszenie: str | None = None,
    lista_id: int | None = None,
    miesiac: str = "2027-06",
    przeniesione: bool = False,
) -> WierszNieobecnosci:
    return WierszNieobecnosci(
        umowa_placowa_id=umowa_id,
        miesiac_naleznosci=miesiac,
        kod=kod,
        okres=okres,
        utworzono=CHWILA,
        wyplaca=wyplaca,
        kwota=None if kwota is None else Decimal(kwota),
        w_tym_podwyzszenie=None if podwyzszenie is None else Decimal(podwyzszenie),
        data_wyplaty=data_wyplaty,
        lista_plac_id=lista_id,
        przeniesione=przeniesione,
    )


def _czerwiec(k: Kontekst, umowa_id: int, lista: int | None = None) -> dict[str, int]:
    """Zasiłki z przykładu: A do F. Zwraca numery wierszy po literach z opisu.

    `lista` wpisuje B, C i F na listę, bo lista przy zapisie zasiłku jest już znana.
    """
    wiersze = {
        "A": _zasilek(
            umowa_id, KodNieobecnosci.K313, Okres(date(2027, 5, 20), date(2027, 5, 25)),
            kwota="828.38", data_wyplaty=date(2027, 6, 10), miesiac="2027-05",
        ),
        "B": _zasilek(
            umowa_id, KodNieobecnosci.K311, Okres(date(2027, 6, 1), date(2027, 6, 10)),
            kwota="333.33", podwyzszenie="53.33", data_wyplaty=date(2027, 6, 30), lista_id=lista,
        ),
        "C": _zasilek(
            umowa_id, KodNieobecnosci.K314, Okres(date(2027, 6, 11), date(2027, 6, 20)),
            kwota="1725.80", data_wyplaty=date(2027, 6, 30), lista_id=lista,
        ),
        "D": _zasilek(
            umowa_id, KodNieobecnosci.K313, Okres(date(2027, 6, 1), date(2027, 6, 5)),
            kwota=None, data_wyplaty=None, wyplaca=Wyplacajacy.ZUS,
        ),
        "E": _zasilek(
            umowa_id, KodNieobecnosci.K111, Okres(date(2027, 5, 20), date(2027, 6, 10)),
            kwota=None, data_wyplaty=None, wyplaca=None, miesiac="2027-05",
        ),
        "F": _zasilek(
            umowa_id, KodNieobecnosci.K315, Okres(date(2027, 6, 21), date(2027, 6, 30)),
            kwota="5180.00", data_wyplaty=date(2027, 6, 30), lista_id=lista,
        ),
    }
    return {nazwa: baza.dodaj(k.conn, wiersz) for nazwa, wiersz in wiersze.items()}


def _nowy_id(kursor: sqlite3.Cursor) -> int:
    if kursor.lastrowid is None:
        raise RuntimeError("SQLite nie zwrócił id nowego wiersza.")
    return kursor.lastrowid


def _lista(k: Kontekst, miesiac: str, wyplata: date, koryguje: int | None = None) -> int:
    kursor = k.conn.execute(
        "INSERT INTO lista_plac (miesiac_naleznosci, data_wyplaty, nieobecnosci, dodatkowa, koryguje_id, "
        "powod_korekty, utworzono) VALUES (?, ?, 'brak', 0, ?, ?, ?)",
        (
            miesiac,
            wyplata.isoformat(),
            koryguje,
            None if koryguje is None else "Korekta testowa.",
            chwila_utc(CHWILA),
        ),
    )
    return _nowy_id(kursor)


def _pozycja(k: Kontekst, lista_id: int, umowa_id: int, skladniki: dict[str, int]) -> None:
    kursor = k.conn.execute(
        "INSERT INTO lista_plac_pozycja (lista_plac_id, umowa_placowa_id, osoba_id, rodzaj_umowy, tytul_obcy, "
        "dzialalnosc_ulgowa, stawka_miesieczna, dobrowolne_er, wylaczenie_stawki, utworzono) "
        "SELECT ?, ?, osoba_id, 'umowa_zlecenia', 'brak', 0, 0, 0, 0, ? FROM umowa_placowa WHERE id = ?",
        (lista_id, umowa_id, chwila_utc(CHWILA), umowa_id),
    )
    pozycja_id = _nowy_id(kursor)
    for nazwa, grosze in skladniki.items():
        k.conn.execute(
            "INSERT INTO lista_plac_skladnik (lista_plac_id, pozycja_id, skladnik, kwota_gr, utworzono) "
            "VALUES (?, ?, ?, ?, ?)",
            (lista_id, pozycja_id, nazwa, grosze, chwila_utc(CHWILA)),
        )


def _zatwierdz(k: Kontekst, lista_id: int) -> None:
    k.conn.execute("UPDATE lista_plac SET zatwierdzono = ? WHERE id = ?", (chwila_utc(CHWILA), lista_id))


def _nieobecnosc_331(k: Kontekst, lista_id: int, umowa_id: int, kwota_gr: int) -> None:
    k.conn.execute(
        "INSERT INTO lista_plac_nieobecnosc (lista_plac_id, umowa_placowa_id, kod_swiadczenia, od, \"do\", "
        "liczba_dni, w_tym_kwota_gr, utworzono) VALUES (?, ?, '331', '2027-06-11', '2027-06-20', 10, ?, ?)",
        (lista_id, umowa_id, kwota_gr, chwila_utc(CHWILA)),
    )


def _ekwiwalent(k: Kontekst, lista_id: int, umowa_id: int, kwota_gr: int, godziny: str | None, dni: int | None) -> None:
    k.conn.execute(
        "INSERT INTO lista_plac_ekwiwalent (lista_plac_id, umowa_placowa_id, dni, godziny, w_tym_kwota_gr, utworzono) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (lista_id, umowa_id, dni, godziny, kwota_gr, chwila_utc(CHWILA)),
    )


SKLADNIKI_LISTY = {
    "emerytalna_ubezpieczony": 39000,
    "rentowa_ubezpieczony": 6000,
    "chorobowa": 5000,
    "emerytalna_platnik": 39000,
    "rentowa_platnik": 8000,
    "wypadkowa": 3000,
    "zdrowotna": 40000,
    "fp_fs": 12000,
    "fgsp": 500,
    "fep": 0,
    "brutto": 100000,
}


# W maju nie ma zasiłku z wypłatą w maju, bo A wypłacono 10.06.
def test_maj_bez_wyplat_zasilkow(k: Kontekst) -> None:
    _czerwiec(k, _umowa(k))

    assert zasilki_wyplacone(k, MAJ) == ()


# W czerwcu wypłacone są A, B, C i F, razem 8067,51 zł.
def test_czerwiec_wyplaty_to_a_b_c_f_razem_8067_51(k: Kontekst) -> None:
    ids = _czerwiec(k, _umowa(k))

    wyplaty = zasilki_wyplacone(k, CZERWIEC)

    assert tuple(z.id for z in wyplaty) == (ids["A"], ids["B"], ids["C"], ids["F"])
    assert sum((z.kwota for z in wyplaty), Decimal(0)) == Decimal("8067.51")


# W maju RSA ma przerwę 111 przyciętą do 31.05, bo zasiłki z maja wypłacono w czerwcu.
def test_rsa_maj_ma_przerwe_przycieta_do_maja(k: Kontekst) -> None:
    ids = _czerwiec(k, _umowa(k))

    rsa = nieobecnosci_do_rsa(k, MAJ)

    assert [(r.id, r.okres) for r in rsa] == [(ids["E"], Okres(date(2027, 5, 20), date(2027, 5, 31)))]


# W czerwcu suma kwot RSA równa się sumie zasiłków z wypłatą w czerwcu.
# D nie ma kwoty, więc nie wchodzi do sumy, a E jest przycięta do 1.06 do 10.06.
def test_rsa_czerwiec_suma_rowna_sumie_wyplat(k: Kontekst) -> None:
    ids = _czerwiec(k, _umowa(k))

    rsa = nieobecnosci_do_rsa(k, CZERWIEC)
    wyplaty = zasilki_wyplacone(k, CZERWIEC)

    kwoty = {r.id: r.kwota for r in rsa}
    assert kwoty[ids["D"]] is None
    assert kwoty[ids["E"]] is None
    assert {r.okres for r in rsa if r.id == ids["E"]} == {Okres(date(2027, 6, 1), date(2027, 6, 10))}
    suma_rsa = sum((r.kwota for r in rsa if r.kwota is not None), Decimal(0))
    assert suma_rsa == sum((z.kwota for z in wyplaty), Decimal(0)) == Decimal("8067.51")


# Wynagrodzenie płatnika za czerwiec bez C (kod 314): (828,38 + 280,00 + 5180,00) x 0,1 % = 6,28838, czyli 6,29.
def test_wynagrodzenie_platnika_czerwiec_6_29(k: Kontekst) -> None:
    _czerwiec(k, _umowa(k))

    obliczenie = wynagrodzenie_platnika_za(k, CZERWIEC)

    assert obliczenie.kwota("wynagrodzenie_platnika").wartosc == Decimal("6.29")


# Cofnięte A nie wchodzi, więc czerwiec ma 8067,51 - 828,38 = 7239,13 zł.
def test_cofniety_zasilek_znika_z_wyplat(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    ids = _czerwiec(k, umowa_id)
    wiersz_a = _zasilek(
        umowa_id, KodNieobecnosci.K313, Okres(date(2027, 5, 20), date(2027, 5, 25)),
        kwota="828.38", data_wyplaty=date(2027, 6, 10), miesiac="2027-05",
    )
    baza.dodaj(k.conn, replace(wiersz_a, cofa_id=ids["A"], powod_cofniecia="Wpis zły."))

    wyplaty = zasilki_wyplacone(k, CZERWIEC)

    assert ids["A"] not in {z.id for z in wyplaty}
    assert sum((z.kwota for z in wyplaty), Decimal(0)) == Decimal("7239.13")


# Składniki listy z 331 400,00, B, F, C i ekwiwalentem 286,85.
# Wynagrodzenie chorobowe 400,00, macierzyńskie 5513,33 (B i F), pozostałe 1725,80 (C), ekwiwalent 286,85.
# Korekta bez zmian daje te same kwoty, bo zasiłki są w liście pierwotnej, a 331 i ekwiwalent kopiuje.
def test_skladniki_listy_i_korekta_bez_zmian_daja_te_same_kwoty(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-06", date(2027, 6, 10))
    _czerwiec(k, umowa_id, lista=lista)
    _nieobecnosc_331(k, lista, umowa_id, 40000)
    _ekwiwalent(k, lista, umowa_id, 28685, "64", None)
    _pozycja(k, lista, umowa_id, SKLADNIKI_LISTY)
    _zatwierdz(k, lista)
    korekta = _lista(k, "2027-06", date(2027, 6, 10), koryguje=lista)
    _nieobecnosc_331(k, korekta, umowa_id, 40000)
    _ekwiwalent(k, korekta, umowa_id, 28685, "64", None)
    _zatwierdz(k, korekta)

    pierwotna = skladniki_nieobecnosci(k, lista, umowa_id)
    po_korekcie = skladniki_nieobecnosci(k, korekta, umowa_id)

    assert pierwotna == po_korekcie
    assert pierwotna.wynagrodzenie_chorobowe == Decimal("400.00")
    assert pierwotna.zasilki_macierzynskie == Decimal("5513.33")
    assert pierwotna.zasilki_pozostale == Decimal("1725.80")
    assert pierwotna.ekwiwalent == Decimal("286.85")


# Lista bez wierszy daje cztery zera.
def test_lista_bez_wierszy_daje_cztery_zera(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-06", date(2027, 6, 10))

    skladniki = skladniki_nieobecnosci(k, lista, umowa_id)

    assert (
        skladniki.wynagrodzenie_chorobowe,
        skladniki.zasilki_macierzynskie,
        skladniki.zasilki_pozostale,
        skladniki.ekwiwalent,
    ) == (Decimal(0), Decimal(0), Decimal(0), Decimal(0))


# Ekwiwalent przeniesiony, z dniami, jest już w brutto, więc do składników daje 0.
def test_ekwiwalent_przeniesiony_z_dniami_daje_zero(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-06", date(2027, 6, 10))
    _ekwiwalent(k, lista, umowa_id, 28685, None, 3)

    assert skladniki_nieobecnosci(k, lista, umowa_id).ekwiwalent == Decimal(0)


# Płatnik bez kwoty to odmowa, nie zero.
def test_zasilek_platnika_bez_kwoty_odmowa(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K313, Okres(date(2027, 6, 1), date(2027, 6, 5)),
                 kwota=None, data_wyplaty=date(2027, 6, 10)),
    )

    with pytest.raises(Odmowa) as blad:
        zasilki_wyplacone(k, CZERWIEC)

    assert blad.value.kod == "place.zasilek_bez_kwoty"


# Przeniesiony wiersz z kwotą i bez dnia wypłaty: odmowa.
def test_przeniesiony_zasilek_bez_dnia_wyplaty_odmowa(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K313, Okres(date(2027, 6, 1), date(2027, 6, 5)),
                 kwota="828.38", data_wyplaty=None, przeniesione=True),
    )

    with pytest.raises(Odmowa) as blad:
        zasilki_wyplacone(k, CZERWIEC)

    assert blad.value.kod == "place.zasilek_bez_dnia_wyplaty"


# Wiersz z zatwierdzonej listy bez dnia wypłaty: odmowa.
def test_zasilek_z_zatwierdzonej_listy_bez_dnia_wyplaty_odmowa(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-06", date(2027, 6, 10))
    _pozycja(k, lista, umowa_id, SKLADNIKI_LISTY)
    _zatwierdz(k, lista)
    baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K313, Okres(date(2027, 6, 1), date(2027, 6, 5)),
                 kwota="828.38", data_wyplaty=None, lista_id=lista, miesiac="2027-06"),
    )

    with pytest.raises(Odmowa) as blad:
        zasilki_wyplacone(k, CZERWIEC)

    assert blad.value.kod == "place.zasilek_bez_dnia_wyplaty"


# Kody 311, 315, 319, 325 i 327 to macierzyński, reszta to inny.
@pytest.mark.parametrize("kod", list(KodNieobecnosci))
def test_grupa_zasilku_dla_kazdego_kodu(kod: KodNieobecnosci) -> None:
    oczekiwana = (
        GrupaZasilku.MACIERZYNSKI
        if kod.value in ("311", "315", "319", "325", "327")
        else GrupaZasilku.INNY
    )

    assert grupa_zasilku(kod) is oczekiwana


# Składki czerwca 1000,00 społeczne, 400,00 zdrowotna, 120,00 FP i FS, 5,00 FGŚP, bez FEP.
# Potrącenia to zasiłek A 828,38 plus wynagrodzenie płatnika 0,83, czyli 829,21.
def test_skladki_czerwca_i_potracenia_bez_dra(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K313, Okres(date(2027, 5, 20), date(2027, 5, 25)),
                 kwota="828.38", data_wyplaty=date(2027, 6, 10), miesiac="2027-05"),
    )
    lista = _lista(k, "2027-05", date(2027, 6, 10))
    _pozycja(k, lista, umowa_id, SKLADNIKI_LISTY)
    _zatwierdz(k, lista)

    wynik = skladki_platnika_miesiaca(k, CZERWIEC)

    assert wynik.skladki == Decimal("1525.00")
    assert wynik.potracenia == Decimal("829.21")


# Wydana DRA ma v_05 700,00, więc potrącenia są z niej, a nie z odczytu zasiłków.
def test_potracenia_z_wydanej_dra_v05(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    umowa_id = _umowa(k)
    baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K313, Okres(date(2027, 5, 20), date(2027, 5, 25)),
                 kwota="828.38", data_wyplaty=date(2027, 6, 10), miesiac="2027-05"),
    )
    lista = _lista(k, "2027-05", date(2027, 6, 10))
    _pozycja(k, lista, umowa_id, SKLADNIKI_LISTY)
    _zatwierdz(k, lista)
    monkeypatch.setattr(
        usluga_skladki_platnika, "deklaracje", lambda _k, _rodzaj, _okres, _osoba: (_Deklaracja(obliczenie_id=1),)
    )
    monkeypatch.setattr(
        usluga_skladki_platnika,
        "kwoty_obliczenia",
        lambda _conn, _id: (KwotaZapisana(klucz="v_05", nazwa="Potrącenie", kwota=Decimal("700.00")),),
    )

    wynik = skladki_platnika_miesiaca(k, CZERWIEC)

    assert wynik.potracenia == Decimal("700.00")


# Pozycja przeniesiona bez kwoty zdrowotnej to odmowa, nie zero.
def test_skladki_pozycji_bez_zdrowotnej_odmowa(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-05", date(2027, 6, 10))
    bez_zdrowotnej = {nazwa: grosze for nazwa, grosze in SKLADNIKI_LISTY.items() if nazwa != "zdrowotna"}
    _pozycja(k, lista, umowa_id, bez_zdrowotnej)
    _zatwierdz(k, lista)

    with pytest.raises(Odmowa) as blad:
        skladki_platnika_miesiaca(k, CZERWIEC)

    assert blad.value.kod == "place.skladki_bez_kwoty"


# Zasiłek z listą daje lista_id, a odczyt RSA daje ten sam numer i kod 311.
def test_zasilek_z_lista_i_rsa_maja_ten_sam_numer(k: Kontekst) -> None:
    umowa_id = _umowa(k)
    lista = _lista(k, "2027-06", date(2027, 6, 10))
    wiersz = baza.dodaj(
        k.conn,
        _zasilek(umowa_id, KodNieobecnosci.K311, Okres(date(2027, 6, 1), date(2027, 6, 10)),
                 kwota="333.33", podwyzszenie="53.33", data_wyplaty=date(2027, 6, 30), lista_id=lista),
    )

    (wyplata,) = zasilki_wyplacone(k, CZERWIEC)
    (rsa,) = nieobecnosci_do_rsa(k, CZERWIEC)

    assert wyplata.lista_id == lista
    assert wyplata.id == wiersz
    assert rsa.id == wiersz
    assert rsa.kod == "311"


# Kody odmów odczytu zasiłków, które odczyt może zwrócić.
def test_kody_odmow_odczytu_zasilkow() -> None:
    assert KODY_ODMOW == ("place.zasilek_bez_kwoty", "place.zasilek_bez_dnia_wyplaty")
