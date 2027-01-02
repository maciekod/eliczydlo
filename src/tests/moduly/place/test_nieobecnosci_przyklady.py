"""Przykłady 3, 5, 6, 8 do 10, 17, 18, 20 i 21 z N06-place-2-7 oraz odczyt `place.nieobecnosci`.

Przykłady 19 i korekta w przykładzie 18 wymagają zatwierdzenia listy z kroku 1-18 i nie są tutaj.
Listę wyrównania (przykład 8) tworzy wiersz 311 z 2026 r. przeniesiony z poprzedniego programu, bo miesiące
wypłat z przykładu 2-5 nr 24 nie są jeszcze zapisywane tym programem.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.place import baza_nieobecnosci as baza
from eliczydlo.moduly.place.dane_choroba import PolecenieChoroby, ZapiszDniChorobowe
from eliczydlo.moduly.place.dane_macierzynski import PolecenieMacierzynskiego, RodzajMacierzynskiego
from eliczydlo.moduly.place.dane_nieobecnosci import KodNieobecnosci, PrzyczynaChoroby, WierszNieobecnosci
from eliczydlo.moduly.place.dane_lista import DodajListe
from eliczydlo.moduly.place.dane_platnik import Wyplacajacy
from eliczydlo.moduly.place.dane_podstawa_zasilku import UzupelnieniePodstawy
from eliczydlo.moduly.place.operacje_nieobecnosci import OPERACJE_NIEOBECNOSCI
from eliczydlo.moduly.place.usluga_choroba import zapisz_dni_chorobowe
from eliczydlo.moduly.place.usluga_lista_wejscia import dodaj_liste
from eliczydlo.moduly.place.usluga_nieobecnosci import (
    CofnijNieobecnosc,
    CofnijWniosek,
    DodajPrzerwe,
    OznaczWyplate,
    ZapiszChorobe,
    ZapiszMacierzynski,
    ZlozWniosek,
    cofnij_nieobecnosc,
    cofnij_wniosek_wyrownania,
    dodaj_przerwe,
    nieobecnosci,
    oznacz_wyplate,
    oznacz_wyplate_recznie,
    zapisz_chorobe,
    zapisz_macierzynski,
    zloz_wniosek_wyrownania,
)
from eliczydlo.przepisy import zbior
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.transakcja import transakcja
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy
from tests.moduly.place.test_nieobecnosci_zapis import PLATNIK, _d, _osoba, _umowa


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    polaczenie = baza_testowa(tmp_path / "przyklady27.sqlite")
    yield replace(kontekst_testowy(polaczenie), przepisy=zbior.wczytaj())
    polaczenie.close()


def _podstawa(wynagrodzenie: str, minimalne: bool = True) -> UzupelnieniePodstawy:
    return UzupelnieniePodstawy(
        miesiace=(),
        wynagrodzenie_pelnego_miesiaca=Decimal(wynagrodzenie),
        kwartalne=Decimal(0),
        roczne=Decimal(0),
        minimalne_ma_zastosowanie=minimalne,
    )


def _choroba(umowa_id: int, okres: Okres, przyczyna: PrzyczynaChoroby, podstawa: str = "5177.40", minimalne: bool = True) -> PolecenieChoroby:
    return PolecenieChoroby(
        umowa_id=umowa_id,
        okres=okres,
        przyczyna=przyczyna,
        bez_wyczekiwania=False,
        zasilek_trwa_z_poprzedniego_roku=None,
        dni_okresu_zasilkowego=0,
        dni_bez_prawa=0,
        stawka_zakladowa=None,
        podstawa=_podstawa(podstawa, minimalne),
    )


def _wiersz(k: Kontekst, wiersz_id: int) -> WierszNieobecnosci:
    wiersz = baza.wiersz_po_id(k.conn, wiersz_id)
    assert wiersz is not None
    return wiersz


def _wyrownanie_zasilek(k: Kontekst, wniosek_id: int) -> int:
    wniosek = baza.wniosek_po_id(k.conn, wniosek_id)
    assert wniosek is not None and wniosek.zasilek_nieobecnosc_id is not None
    return wniosek.zasilek_nieobecnosc_id


def _wniosek(umowa_id: int, zlozono: date = date(2027, 6, 1)) -> ZlozWniosek:
    return ZlozWniosek(
        umowa_id=umowa_id,
        porod=date(2026, 6, 1),
        zlozono=zlozono,
        miesiac=Okres.miesiac(2027, 6),
        lista_id=None,
        rodzicielski_poza_firma=False,
    )


# Przykład 3: choroba 313 przy 21 ubezpieczonych: kwota, dni i płatnik. Limit 33 dni wykorzystany, więc tylko zasiłek 80 %.
def test_przyklad_3_choroba_313_platnik(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    wynik = zapisz_chorobe(
        k,
        ZapiszChorobe(
            polecenie=_choroba(umowa_id, Okres(_d(1), _d(3)), PrzyczynaChoroby.CHOROBA),
            wyplacajacy=PLATNIK,
            lista_id=None,
        ),
    )
    wiersz = _wiersz(k, wynik.wiersze[0])
    assert wiersz.kod is KodNieobecnosci.K313
    assert wiersz.dni == 3
    assert wiersz.kwota == Decimal("414.19")
    assert wiersz.wyplaca is Wyplacajacy.PLATNIK


# Przykład 5: wypadek przy pracy, 10 dni, kod zasiłku 314 i kwota 1725,80 (WYP art. 9 ust. 1, 100 %).
def test_przyklad_5_wypadek_przy_pracy_kod_314(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    wynik = zapisz_chorobe(
        k,
        ZapiszChorobe(
            polecenie=_choroba(umowa_id, Okres(_d(4), _d(13)), PrzyczynaChoroby.WYPADEK_PRZY_PRACY),
            wyplacajacy=PLATNIK,
            lista_id=None,
        ),
    )
    wiersz = _wiersz(k, wynik.wiersze[0])
    assert wiersz.kod is KodNieobecnosci.K314
    assert wiersz.kwota == Decimal("1725.80")


# Przykład 6: macierzyński, uzupełniający, ojcowski i rodzicielski dają kody 311, 325, 327 i 319.
# Każdy rodzaj idzie w osobnym miesiącu, bo wiersze jednego miesiąca nakładałyby się na siebie.
def test_przyklad_6_rodzaje_macierzynskiego_kody(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    miesiace = (
        (RodzajMacierzynskiego.MACIERZYNSKI, Okres(_d(1, 6, 2027), _d(30, 6, 2027))),
        (RodzajMacierzynskiego.UZUPELNIAJACY, Okres(_d(1, 7, 2027), _d(31, 7, 2027))),
        (RodzajMacierzynskiego.OJCOWSKI, Okres(_d(1, 8, 2027), _d(31, 8, 2027))),
        (RodzajMacierzynskiego.RODZICIELSKI, Okres(_d(1, 9, 2027), _d(30, 9, 2027))),
    )
    kody: list[KodNieobecnosci] = []
    for rodzaj, okres in miesiace:
        polecenie = PolecenieMacierzynskiego(
            umowa_id=umowa_id,
            rodzaj=rodzaj,
            okres=okres,
            wniosek=None,
            rodzicielski_w_pierwszym_roku=False,
            wymiar_pracy=Decimal(0),
            zasilek_bezrobotnej=None,
            ojciec_a_matka_nieubezpieczona=False,
            podstawa=_podstawa("6000"),
        )
        wynik = zapisz_macierzynski(k, ZapiszMacierzynski(polecenie=polecenie, wyplacajacy=PLATNIK, lista_id=None))
        kody.append(_wiersz(k, wynik.wiersze[0]).kod)
    assert kody == [KodNieobecnosci.K311, KodNieobecnosci.K325, KodNieobecnosci.K327, KodNieobecnosci.K319]


# Przykład 8: wyrównanie do 100 % z 140 dni 311 (podstawa 6000, wypłacono 22 820 zł): należność 28 000 zł, różnica 5 180 zł.
def test_przyklad_8_wyrownanie_518000_gr(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    with transakcja(k.conn):
        baza.dodaj(
            k.conn,
            WierszNieobecnosci(
                umowa_placowa_id=umowa_id,
                miesiac_naleznosci="2026-06",
                kod=KodNieobecnosci.K311,
                okres=Okres(date(2026, 6, 1), date(2026, 10, 18)),
                utworzono=k.zegar.teraz(),
                wyplaca=Wyplacajacy.PLATNIK,
                kwota=Decimal("22820"),
                podstawa_wymiaru=Decimal("6000"),
                przeniesione=True,
            ),
        )
    wniosek_id = zloz_wniosek_wyrownania(k, _wniosek(umowa_id))
    wiersz = _wiersz(k, _wyrownanie_zasilek(k, wniosek_id))
    assert wiersz.kod is KodNieobecnosci.K315
    assert wiersz.dni is None
    assert k.conn.execute("SELECT kwota_gr FROM zasilek_nieobecnosc WHERE id = ?", (wiersz.id,)).fetchone()[0] == 518000


# Przykład 9: ten sam wniosek drugi raz to odmowa.
def test_przyklad_9_wniosek_juz_zlozony(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    with transakcja(k.conn):
        baza.dodaj(
            k.conn,
            WierszNieobecnosci(
                umowa_placowa_id=umowa_id,
                miesiac_naleznosci="2026-06",
                kod=KodNieobecnosci.K311,
                okres=Okres(date(2026, 6, 1), date(2026, 10, 18)),
                utworzono=k.zegar.teraz(),
                wyplaca=Wyplacajacy.PLATNIK,
                kwota=Decimal("22820"),
                podstawa_wymiaru=Decimal("6000"),
                przeniesione=True,
            ),
        )
    zloz_wniosek_wyrownania(k, _wniosek(umowa_id))
    with pytest.raises(Odmowa) as blad:
        zloz_wniosek_wyrownania(k, _wniosek(umowa_id))
    assert blad.value.kod == "place.wniosek_juz_zlozony"


# Przykład 10: cofnięcie wniosku cofa też wiersz 315; ponowny zapis po cofnięciu jest przyjęty.
def test_przyklad_10_cofniecie_wniosku_i_ponowny_zapis(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    with transakcja(k.conn):
        baza.dodaj(
            k.conn,
            WierszNieobecnosci(
                umowa_placowa_id=umowa_id,
                miesiac_naleznosci="2026-06",
                kod=KodNieobecnosci.K311,
                okres=Okres(date(2026, 6, 1), date(2026, 10, 18)),
                utworzono=k.zegar.teraz(),
                wyplaca=Wyplacajacy.PLATNIK,
                kwota=Decimal("22820"),
                podstawa_wymiaru=Decimal("6000"),
                przeniesione=True,
            ),
        )
    pierwszy = zloz_wniosek_wyrownania(k, _wniosek(umowa_id))
    zasilek = _wyrownanie_zasilek(k, pierwszy)
    cofniecie = cofnij_wniosek_wyrownania(k, CofnijWniosek(id=pierwszy, powod="Pomyłka w dacie"))
    assert baza.wniosek_po_id(k.conn, pierwszy).cofniety is True
    assert baza.czynny(k.conn, zasilek) is False
    assert cofniecie != pierwszy
    drugi = zloz_wniosek_wyrownania(k, _wniosek(umowa_id))
    assert drugi not in (pierwszy, cofniecie)
    assert baza.wniosek_po_id(k.conn, drugi).cofniety is False


# Przykład 17: trzy wiersze listy, jeden z dniem już wpisanym: oznacz zmienia dwa, a wpisany dzień zostaje.
def test_przyklad_17_oznacz_wyplate_listy(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    lista_id = dodaj_liste(
        k,
        DodajListe(
            miesiac_naleznosci=Okres.miesiac(2027, 5),
            data_wyplaty=date(2027, 6, 10),
            numer=None,
            nieobecnosci=False,
        ),
    ).id
    wiersze = [
        zapisz_chorobe(
            k,
            ZapiszChorobe(
                polecenie=_choroba(umowa_id, Okres(_d(od, 5, 2027), _d(do, 5, 2027)), PrzyczynaChoroby.CIAZA),
                wyplacajacy=PLATNIK,
                lista_id=lista_id,
            ),
        ).wiersze[0]
        for od, do in ((1, 3), (4, 6), (7, 9))
    ]
    oznacz_wyplate_recznie(k, OznaczWyplate(nieobecnosc_id=wiersze[0], dzien=date(2027, 6, 5)))
    assert oznacz_wyplate(k, lista_id, date(2027, 6, 10)) == 2
    assert [_wiersz(k, i).data_wyplaty for i in wiersze] == [date(2027, 6, 5), date(2027, 6, 10), date(2027, 6, 10)]


# Przykład 18, druga część: to samo wywołanie dla tej listy nie zmienia nic i nie odmawia.
def test_przyklad_18_drugie_oznaczenie_zero(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    lista_id = dodaj_liste(
        k,
        DodajListe(miesiac_naleznosci=Okres.miesiac(2027, 5), data_wyplaty=date(2027, 6, 10), numer=None, nieobecnosci=False),
    ).id
    zapisz_chorobe(
        k,
        ZapiszChorobe(
            polecenie=_choroba(umowa_id, Okres(_d(1, 5, 2027), _d(3, 5, 2027)), PrzyczynaChoroby.CIAZA),
            wyplacajacy=PLATNIK,
            lista_id=lista_id,
        ),
    )
    assert oznacz_wyplate(k, lista_id, date(2027, 6, 10)) == 1
    assert oznacz_wyplate(k, lista_id, date(2027, 6, 10)) == 0


# Przykład 20: zasiłek z dwoma dniami wynagrodzenia bez numeru listy to odmowa.
def test_przyklad_20_chorobowe_wymaga_listy(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=31))
    with pytest.raises(Odmowa) as blad:
        zapisz_chorobe(
            k,
            ZapiszChorobe(
                polecenie=_choroba(umowa_id, Okres(_d(1, 3, 2027), _d(10, 3, 2027)), PrzyczynaChoroby.CHOROBA),
                wyplacajacy=PLATNIK,
                lista_id=None,
            ),
        )
    assert blad.value.kod == "place.chorobowe_wymaga_listy"


# Przykład 21: podstawa 4271,355 zapisuje się w kolumnie tekstowo jako 4271.355, bez zaokrąglenia.
def test_przyklad_21_podstawa_tekst_4271_355(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    wynik = zapisz_chorobe(
        k,
        ZapiszChorobe(
            polecenie=_choroba(umowa_id, Okres(_d(1, 4, 2027), _d(10, 4, 2027)), PrzyczynaChoroby.CIAZA, "4271.355", False),
            wyplacajacy=PLATNIK,
            lista_id=None,
        ),
    )
    tekst = k.conn.execute("SELECT podstawa_wymiaru FROM zasilek_nieobecnosc WHERE id = ?", (wynik.wiersze[0],)).fetchone()
    assert tekst == ("4271.355",)


# Odczyt: czynne wpisy umowy w okresie, bez cofniętych; po cofnięciu przerwy zostaje tylko zasiłek.
def test_odczyt_nieobecnosci_bez_cofnietych(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=33))
    (przerwa,) = dodaj_przerwe(k, DodajPrzerwe(umowa_id, KodNieobecnosci.K111, Okres(_d(1, 6, 2027), _d(2, 6, 2027))))
    zasilek = zapisz_chorobe(
        k,
        ZapiszChorobe(
            polecenie=_choroba(umowa_id, Okres(_d(5, 6, 2027), _d(7, 6, 2027)), PrzyczynaChoroby.CIAZA),
            wyplacajacy=PLATNIK,
            lista_id=None,
        ),
    ).wiersze[0]
    okres = Okres(_d(1, 6, 2027), _d(30, 6, 2027))
    wyniki = nieobecnosci(k, umowa_id, okres)
    assert [(p.id, p.kod, p.kto_placi, p.dni, p.kwota) for p in wyniki] == [
        (przerwa, KodNieobecnosci.K111, None, None, None),
        (zasilek, KodNieobecnosci.K313, Wyplacajacy.PLATNIK, 3, Decimal("517.74")),
    ]
    cofnij_nieobecnosc(k, CofnijNieobecnosc(id=przerwa, powod="Pomyłka"))
    assert [p.id for p in nieobecnosci(k, umowa_id, okres)] == [zasilek]


def test_operacja_odczytu_jest_odczytem(k: Kontekst) -> None:
    odczyt = next(o for o in OPERACJE_NIEOBECNOSCI if o.klucz == "place.nieobecnosci")
    assert odczyt.skutek.name == "ODCZYT"
