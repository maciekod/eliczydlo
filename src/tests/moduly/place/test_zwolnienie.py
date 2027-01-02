"""Zwolnienie lekarskie jednym zapisem: przykłady 1 do 9 z tabeli usługi, bez poprawek.

Oczekiwane wartości są przepisane z opisu, a nie liczone usługą. Dni i godziny ewidencji wynikają z marca 2027:
23 dni robocze to wymiar, a choroba 1 do 10 marca zajmuje 8 z nich, więc przepracowane są 15 dni.
Osoby i firmy są fikcyjne.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.place import baza_lista as baza
from eliczydlo.moduly.place import baza_nieobecnosci
from eliczydlo.moduly.place.dane_choroba import PolecenieChoroby, ZapiszDniChorobowe
from eliczydlo.moduly.place.dane_lista import DodajListe
from eliczydlo.moduly.place.dane_nieobecnosci import KodNieobecnosci, PrzyczynaChoroby
from eliczydlo.moduly.place.dane_platnik import DaneWyplacajacego, Wyplacajacy
from eliczydlo.moduly.place.dane_podstawa_zasilku import UzupelnieniePodstawy
from eliczydlo.moduly.place.dane_umowa import DodajUmowe, Kup, RodzajUmowy
from eliczydlo.moduly.place.dane_zwolnienie import ZapiszZwolnienie
from eliczydlo.moduly.place.operacje_zwolnienie import FormaZwolnienia, OPERACJE_ZWOLNIENIA
from eliczydlo.moduly.place.usluga_choroba import zapisz_dni_chorobowe
from eliczydlo.moduly.place.usluga_lista_wejscia import dodaj_liste
from eliczydlo.moduly.place.usluga_nieobecnosci import DodajPrzerwe, dodaj_przerwe
from eliczydlo.moduly.place.usluga_umowy import dodaj_umowe
from eliczydlo.moduly.place.usluga_zwolnienie import podglad_zapisz_zwolnienie, zapisz_zwolnienie
from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus.dane_kartoteka import Skladka
from eliczydlo.przepisy import zbior
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.baza.klasy import SqlWartosc
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)
WSZYSTKIE_SKLADKI = (Skladka.EMERYTALNE, Skladka.RENTOWE, Skladka.WYPADKOWE, Skladka.CHOROBOWE, Skladka.ZDROWOTNE)
PLATNIK = DaneWyplacajacego(po_ustaniu=False, zus_od_poprzedniego_roku=False, liczba_ubezpieczonych=21)
ZUS = DaneWyplacajacego(po_ustaniu=False, zus_od_poprzedniego_roku=False, liczba_ubezpieczonych=20)
ZWOLNIENIE_OD = date(2027, 3, 1)
ZWOLNIENIE_DO = date(2027, 3, 10)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    polaczenie = baza_testowa(tmp_path / "zwolnienie.sqlite")
    yield replace(kontekst_testowy(polaczenie), przepisy=zbior.wczytaj())
    polaczenie.close()


def _osoba(k: Kontekst, imie: str = "Pracownik") -> int:
    return zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie=imie,
            nazwisko="Testowy",
            pesel=None,
            data_urodzenia=date(1990, 1, 1),
            kobieta=False,
            nip=None,
            rola=Rola.PRACOWNIK,
            adres=BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _umowa(k: Kontekst, osoba_id: int) -> int:
    dane = DodajUmowe(
        osoba_id=osoba_id,
        rodzaj=RodzajUmowy.UMOWA_O_PRACE,
        kontrakt_menedzerski=False,
        od=date(2020, 1, 1),
        do=None,
        wynagradzany=True,
        kup=Kup.PODSTAWOWE,
        pit2=False,
        pit2_platnikow=None,
        wniosek_31c=False,
        inny_tytul=None,
        inny_tytul_data=None,
        zarzad_inny_platnik=None,
        wymiar_licznik=1,
        wymiar_mianownik=1,
        norma_dobowa=None,
        dzielo_na_rzecz_pracodawcy=None,
        zwolnienie_fp=None,
        zwolnienie_fp_data=None,
        naleznosc_umowy=None,
        naleznosc_nieokreslona=False,
        dzialalnosc_oswiadczenie_data=None,
        skladki=WSZYSTKIE_SKLADKI,
    )
    return dodaj_umowe(k, dane).umowa_id


def _choroba(umowa_id: int) -> PolecenieChoroby:
    # Bez list płac podstawa to wynagrodzenie za pełny miesiąc, a minimum 2027 jest niższe, więc zostaje 5177,40.
    return PolecenieChoroby(
        umowa_id=umowa_id,
        okres=Okres(ZWOLNIENIE_OD, ZWOLNIENIE_DO),
        przyczyna=PrzyczynaChoroby.CHOROBA,
        bez_wyczekiwania=False,
        zasilek_trwa_z_poprzedniego_roku=None,
        dni_okresu_zasilkowego=0,
        dni_bez_prawa=0,
        stawka_zakladowa=None,
        podstawa=UzupelnieniePodstawy(
            miesiace=(),
            wynagrodzenie_pelnego_miesiaca=Decimal("5177.40"),
            kwartalne=None,
            roczne=None,
            minimalne_ma_zastosowanie=True,
        ),
    )


def _zwolnienie(
    umowa_id: int,
    *,
    wyplacajacy: DaneWyplacajacego = PLATNIK,
    lista_id: int | None = None,
    data_wyplaty: date | None = None,
    godziny: Decimal = Decimal("120"),
) -> ZapiszZwolnienie:
    # Godziny 120 to 15 dni po 8 godzin, a 184 to 23 dni robocze marca 2027 po 8 godzin.
    return ZapiszZwolnienie(
        choroba=_choroba(umowa_id),
        wyplacajacy=wyplacajacy,
        godziny_przepracowane=godziny,
        godziny_wymiaru=Decimal("184"),
        dni_przepracowane=15,
        dni_wymiaru=23,
        lista_id=lista_id,
        data_wyplaty=data_wyplaty,
    )


def _dni_chorobowe(k: Kontekst, osoba_id: int, dni: int) -> None:
    zapisz_dni_chorobowe(k, ZapiszDniChorobowe(osoba_id=osoba_id, rok=2027, dni=dni))


def _lista(k: Kontekst, miesiac: Okres, wyplata: date) -> int:
    return dodaj_liste(k, DodajListe(miesiac, wyplata, None, nieobecnosci=False)).id


def _pozycja(k: Kontekst, lista_id: int, umowa_id: int, osoba_id: int) -> None:
    baza.wstaw(
        k.conn,
        baza.POZYCJA,
        {
            "lista_plac_id": lista_id,
            "umowa_placowa_id": umowa_id,
            "osoba_id": osoba_id,
            "tytul_obcy": "brak",
            "dzialalnosc_ulgowa": 0,
            "stawka_miesieczna": 0,
            "dobrowolne_er": 0,
            "wylaczenie_stawki": 0,
        },
        k.zegar.teraz(),
    )


def _zatwierdzona_lista(k: Kontekst, osoba_id: int, umowa_id: int, miesiac: str, wyplata: str) -> int:
    """Lista wstawiona wprost z jedną pozycją osoby i zatwierdzona. Zatwierdzanie jest w innym kroku."""
    lista_id = baza.wstaw(
        k.conn,
        baza.LISTA,
        {
            "miesiac_naleznosci": miesiac,
            "data_wyplaty": wyplata,
            "numer": None,
            "nieobecnosci": "brak",
            "dodatkowa": 0,
            "koryguje_id": None,
            "powod_korekty": None,
        },
        k.zegar.teraz(),
    )
    pozycja_id = baza.wstaw(
        k.conn,
        baza.POZYCJA,
        {
            "lista_plac_id": lista_id,
            "umowa_placowa_id": umowa_id,
            "osoba_id": osoba_id,
            "tytul_obcy": "brak",
            "dzialalnosc_ulgowa": 0,
            "stawka_miesieczna": 0,
            "dobrowolne_er": 0,
            "wylaczenie_stawki": 0,
        },
        k.zegar.teraz(),
    )
    baza.wstaw(
        k.conn,
        baza.SKLADNIK,
        {"lista_plac_id": lista_id, "pozycja_id": pozycja_id, "skladnik": "brutto", "kwota_gr": 600000},
        k.zegar.teraz(),
    )
    baza.zmien(k.conn, baza.LISTA, lista_id, {"zatwierdzono": "2027-02-28T12:00:00.000Z"})
    return lista_id


def _liczba(k: Kontekst, zapytanie: str) -> int:
    wynik: tuple[int] | None = k.conn.execute(zapytanie).fetchone()
    assert wynik is not None
    return wynik[0]


def _odmowa(kod: str, wywolanie: Callable[[], object]) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        wywolanie()
    assert blad.value.kod == kod
    return blad.value


def _wiersz_331(k: Kontekst, lista_id: int) -> dict[str, SqlWartosc]:
    wiersze = baza.wiersze(k.conn, baza.NIEOBECNOSC, "lista_plac_id", lista_id)
    assert len(wiersze) == 1
    return wiersze[0]


# Przykład 1: robocza lista marca bez tej osoby. 331 to 7 dni i 966,45 zł, zasiłek to 3 dni i 414,19 zł.
def test_przyklad_1_wynagrodzenie_331_to_7_dni_i_966_45(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    wynik = zapisz_zwolnienie(k, _zwolnienie(umowa_id, lista_id=lista_id))
    wiersz = _wiersz_331(k, lista_id)
    assert wiersz["liczba_dni"] == 7
    assert wiersz["w_tym_kwota_gr"] == 96645
    assert wynik.wynagrodzenia_331 == (wiersz["id"],)


def test_przyklad_1_zasilek_3_dni_i_414_19(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    wynik = zapisz_zwolnienie(k, _zwolnienie(umowa_id, lista_id=lista_id))
    zasilek = baza_nieobecnosci.wiersz_po_id(k.conn, wynik.nieobecnosci[0])
    assert zasilek is not None
    assert zasilek.dni == 3
    assert zasilek.kwota == Decimal("414.19")
    assert zasilek.wyplaca is Wyplacajacy.PLATNIK


def test_przyklad_1_ewidencja_120_z_184_godzin(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    zapisz_zwolnienie(k, _zwolnienie(umowa_id, lista_id=lista_id))
    ewidencja = baza.wiersz_listy_umowy(k.conn, baza.EWIDENCJA, lista_id, umowa_id)
    assert ewidencja is not None
    assert ewidencja["godziny_przepracowane"] == "120"
    assert ewidencja["godziny_wymiaru"] == "184"


def test_przyklad_1_lista_mowi_ze_nieobecnosci_wystepuja(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    zapisz_zwolnienie(k, _zwolnienie(umowa_id, lista_id=lista_id))
    lista = baza.wiersz(k.conn, baza.LISTA, lista_id)
    assert lista is not None
    assert lista["nieobecnosci"] == "wystepuja"


# Przykład 2: brak listy, a luty wypłacony 10.03.2027. Nowa lista ma wypłatę 9.04.2027, bo 10.04 to sobota.
def test_przyklad_2_nowa_lista_z_wypłatą_9_04_2027(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _zatwierdzona_lista(k, osoba_id, umowa_id, "2027-02", "2027-03-10")
    _dni_chorobowe(k, osoba_id, 26)
    podglad = podglad_zapisz_zwolnienie(k, _zwolnienie(umowa_id))
    assert podglad.nowa_lista is True
    assert podglad.data_wyplaty == date(2027, 4, 9)


def test_przyklad_2_zapis_oddaje_numer_nowej_listy(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _zatwierdzona_lista(k, osoba_id, umowa_id, "2027-02", "2027-03-10")
    _dni_chorobowe(k, osoba_id, 26)
    wynik = zapisz_zwolnienie(k, _zwolnienie(umowa_id))
    assert wynik.nowa_lista is True
    lista = baza.wiersz(k.conn, baza.LISTA, wynik.lista_id)
    assert lista is not None
    assert lista["data_wyplaty"] == "2027-04-09"
    assert lista["miesiac_naleznosci"] == "2027-03"


# Przykład 3: brak listy i brak wzoru dnia wypłaty. Program nie zgaduje dnia.
def test_przyklad_3_brak_wzoru_dnia_wyplaty_odmowa(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _dni_chorobowe(k, osoba_id, 26)
    _odmowa("place.brak_dnia_wyplaty", lambda: zapisz_zwolnienie(k, _zwolnienie(umowa_id)))
    assert _liczba(k, "SELECT COUNT(*) FROM lista_plac") == 0


# Przykład 4: osoba ma już pozycję na roboczej liście marca.
def test_przyklad_4_osoba_juz_na_liscie_odmowa(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    _pozycja(k, lista_id, umowa_id, osoba_id)
    _dni_chorobowe(k, osoba_id, 26)
    _odmowa("place.osoba_juz_na_liscie", lambda: zapisz_zwolnienie(k, _zwolnienie(umowa_id)))


# Przykład 5: brak listy i brak dni chorobowych w roku. Lista nie powstaje.
def test_przyklad_5_brak_dni_chorobowych_lista_nie_powstaje(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _odmowa("place.brak_dni_chorobowych", lambda: zapisz_zwolnienie(k, _zwolnienie(umowa_id)))
    assert _liczba(k, "SELECT COUNT(*) FROM lista_plac") == 0


# Przykład 6: brak listy, a choroba nakłada się na przerwę 111 w dniu 5 marca. Lista nie powstaje.
def test_przyklad_6_nakladanie_na_przerwe_lista_nie_powstaje(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _dni_chorobowe(k, osoba_id, 26)
    dodaj_przerwe(k, DodajPrzerwe(umowa_id, KodNieobecnosci.K111, Okres(date(2027, 3, 5), date(2027, 3, 5))))
    _odmowa("place.nieobecnosc_naklada_sie", lambda: zapisz_zwolnienie(k, _zwolnienie(umowa_id)))
    assert _liczba(k, "SELECT COUNT(*) FROM lista_plac") == 0


# Przykład 7: godziny przepracowane -1 to odmowa.
def test_przyklad_7_godziny_ujemne_odmowa(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _dni_chorobowe(k, osoba_id, 26)
    _odmowa("place.godziny_ujemne", lambda: podglad_zapisz_zwolnienie(k, _zwolnienie(umowa_id, godziny=Decimal("-1"))))


# Przykład 8: dwie robocze listy marca. Program pyta, której użyć.
def test_przyklad_8_dwie_robocze_listy_odmowa(k: Kontekst) -> None:
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    _dni_chorobowe(k, osoba_id, 26)
    _odmowa("place.kilka_list_roboczych", lambda: zapisz_zwolnienie(k, _zwolnienie(umowa_id)))


# Przykład 9: 20 ubezpieczonych. Zasiłek wypłaca ZUS, więc 331 jest jak w przykładzie 1, a zasiłek nie ma kwoty.
def test_przyklad_9_wynagrodzenie_331_jak_w_przykladzie_1(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    zapisz_zwolnienie(k, _zwolnienie(umowa_id, wyplacajacy=ZUS, lista_id=lista_id))
    wiersz = _wiersz_331(k, lista_id)
    assert wiersz["liczba_dni"] == 7
    assert wiersz["w_tym_kwota_gr"] == 96645


def test_przyklad_9_zasilek_z_zus_bez_kwoty(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    wynik = zapisz_zwolnienie(k, _zwolnienie(umowa_id, wyplacajacy=ZUS, lista_id=lista_id))
    zasilek = baza_nieobecnosci.wiersz_po_id(k.conn, wynik.nieobecnosci[0])
    assert zasilek is not None
    assert zasilek.wyplaca is Wyplacajacy.ZUS
    assert zasilek.dni is None
    assert zasilek.kwota is None


def test_przyklad_9_podglad_zasilku_z_zus_zero_na_liscie(k: Kontekst) -> None:
    umowa_id = _pracownik_z_dniami(k)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    podglad = podglad_zapisz_zwolnienie(k, _zwolnienie(umowa_id, wyplacajacy=ZUS, lista_id=lista_id))
    assert podglad.wyplaca is Wyplacajacy.ZUS
    assert podglad.zasilek == Decimal(0)


def test_operacja_zapisuje_przez_usluge(k: Kontekst) -> None:
    # Formularz idzie przez tę samą usługę co test usługi, więc wynik musi być taki sam jak przy zapisie wprost.
    osoba_id = _osoba(k)
    umowa_id = _umowa(k, osoba_id)
    lista_id = _lista(k, Okres.miesiac(2027, 3), date(2027, 4, 9))
    _dni_chorobowe(k, osoba_id, 26)
    forma = FormaZwolnienia(
        umowa_id=umowa_id,
        od=ZWOLNIENIE_OD,
        do=ZWOLNIENIE_DO,
        przyczyna=PrzyczynaChoroby.CHOROBA,
        bez_wyczekiwania=False,
        zasilek_trwa_z_poprzedniego_roku=None,
        dni_okresu_zasilkowego=0,
        dni_bez_prawa=0,
        stawka_zakladowa=None,
        wynagrodzenie_pelnego_miesiaca=Decimal("5177.40"),
        minimalne_ma_zastosowanie=True,
        po_ustaniu=False,
        zus_od_poprzedniego_roku=False,
        liczba_ubezpieczonych=21,
        godziny_przepracowane=Decimal("120"),
        godziny_wymiaru=Decimal("184"),
        dni_przepracowane=15,
        dni_wymiaru=23,
        lista_id=lista_id,
        data_wyplaty=None,
    )
    operacja = OPERACJE_ZWOLNIENIA[0]
    assert operacja.klucz == "place.zwolnienie_zapisz"
    wynik = operacja.wykonaj(k, forma)
    assert wynik.lista_id == lista_id
    assert _wiersz_331(k, lista_id)["liczba_dni"] == 7


def _pracownik_z_dniami(k: Kontekst) -> int:
    # Przy 26 dniach chorobowych w roku zostaje 7 dni wynagrodzenia w limicie 33, jak w przykładach.
    osoba_id = _osoba(k)
    _dni_chorobowe(k, osoba_id, 26)
    return _umowa(k, osoba_id)
