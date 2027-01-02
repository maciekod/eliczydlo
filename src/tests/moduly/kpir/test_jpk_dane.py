"""Dane i plik JPK_PKPIR za rok: przykład P_3 z przeniesioną poprawą oraz odmowy i walidacja pliku schemą.

Oczekiwane wartości są przepisane z opisu przykładu, a nie z kodu. Plik sprawdza walidator XSD z katalogu schematów,
a nie ten sam kod, który go buduje. Dane są fikcyjne, NIP przechodzi sumę kontrolną.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.core.xsd import WalidatorXSD
from eliczydlo.moduly.kpir import jpk_pkpir_xml, usluga_jpk_dane, usluga_ksiega, usluga_spis, usluga_wpis
from eliczydlo.moduly.kpir.dane_jpk import CelZlozenia, DaneJpk, WierszJpk
from eliczydlo.moduly.kpir.dane_ksiega import ZamknijMiesiac
from eliczydlo.moduly.kpir.dane_spis import PozycjaSpisu, RodzajSpisu, Spis, ZapiszSpis
from eliczydlo.moduly.kpir.dane_wpis import KolumnaKpir, KwotaWpisu, OznaczenieWpisu, RodzajDowodu, ZapiszWpis, ZrodloWpisu
from eliczydlo.moduly.kpir.dane_wycena import RodzajSkladnika
from eliczydlo.moduly.rdzen.dane_firma import DanePodatnika, UrzadFirmy
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.transakcja import transakcja
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

NIP_FIKCYJNY = "5260250274"
KSEF_FIKCYJNY = "5260250274-20270315-A1B2C3-D4E5F6-0A"
JDG_KPIR = Cechy(forma=Forma.JDG, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.SKALA, vat=StatusVat.ZWOLNIONY)
SPOLKA_KPIR = Cechy(
    forma=Forma.SPOLKA_CYWILNA, ksiega=Ksiega.KPIR, opodatkowanie=Opodatkowanie.U_WSPOLNIKOW, vat=StatusVat.CZYNNY
)
PODATNIK_JDG = DanePodatnika(
    nip=NIP_FIKCYJNY,
    nazwa="Jan Fikcyjny",
    osoba_fizyczna=True,
    imie="Jan",
    nazwisko="Fikcyjny",
    data_urodzenia=date(1980, 1, 1),
    email=None,
    telefon=None,
    adres=None,
)
PODATNIK_SPOLKA = DanePodatnika(
    nip=NIP_FIKCYJNY,
    nazwa="Spółka Fikcyjna",
    osoba_fizyczna=False,
    imie=None,
    nazwisko=None,
    data_urodzenia=None,
    email=None,
    telefon=None,
    adres=None,
)
ZEGAR_PO_ROKU = datetime(2028, 1, 10, 10, 0, tzinfo=UTC)


def _o_dniu(k: Kontekst, dzien: date) -> Kontekst:
    return replace(k, zegar=Zegar(datetime(dzien.year, dzien.month, dzien.day, 12, tzinfo=UTC)))


def _firma(k: Kontekst, *okresy: OkresCech) -> Kontekst:
    firma = Firma(id="firma-testowa", nazwa="Firma testowa", okresy=okresy)
    return replace(k, firma=firma)


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    # Firma prowadzi KPiR od 1.01.2027, żeby rok był pełny i każdy miesiąc trzeba było zamknąć.
    conn = baza_testowa(tmp_path / "jpk_dane.sqlite")
    base = replace(kontekst_testowy(conn), przepisy=wczytaj())
    yield _o_dniu(_firma(base, OkresCech(okno=Okno(od=date(2027, 1, 1), do=None), cechy=JDG_KPIR)), date(2028, 1, 10))
    conn.close()


def _pozycja(wartosc: str) -> PozycjaSpisu:
    return PozycjaSpisu(
        rodzaj=RodzajSkladnika.TOWAR,
        nazwa="Towar fikcyjny",
        jednostka_miary="szt",
        ilosc=Decimal("1"),
        cena_pierwotna=Decimal(wartosc),
        cena_biezaca=None,
        materialy_bezposrednie=None,
        kurs_sredni=None,
        gatunek=None,
        grupa=None,
        waga=None,
        wlasciciel=None,
        stawka_vat=None,
    )


def _spis(k: Kontekst, rodzaj: RodzajSpisu, dzien: date, wartosc: str) -> None:
    with transakcja(k.conn):
        usluga_spis.zapisz_spis(
            k,
            ZapiszSpis(
                rodzaj=rodzaj,
                dzien=dzien,
                zakonczono=dzien,
                po_cenach_nabycia=False,
                pozycje=(_pozycja(wartosc),),
                spis_pusty=False,
                pomniejszenie_22p=Decimal(0),
                pomniejszenie_niezaplacone=Decimal(0),
                koryguje_id=None,
                powod=None,
            ),
        )


def _wpis(
    dzien: date,
    kolumna: KolumnaKpir,
    kwota: str,
    numer: str | None,
    *,
    nazwa: str | None = "Dostawca fikcyjny",
    adres: str | None = "ul. Testowa 1, 00-001 Warszawa",
) -> ZapiszWpis:
    return ZapiszWpis(
        data_ujecia=dzien,
        opis=f"Wpis {numer or 'bez dowodu'}",
        kwoty=(KwotaWpisu(kolumna, Decimal(kwota)),),
        numer_ksef=None,
        numer_dowodu=numer,
        kontrahent_identyfikator=f"PL{NIP_FIKCYJNY}",
        kontrahent_nazwa=nazwa,
        kontrahent_adres=adres,
        w_tym_natura=None,
        opis_br=None,
        uwagi=None,
        oznaczenie=OznaczenieWpisu.ZWYKLY,
        rodzaj_dowodu=RodzajDowodu.FAKTURA,
        zrodlo=ZrodloWpisu.RECZNY,
        zrodlo_id=None,
    )


def _dopisz(k: Kontekst, zapis: ZapiszWpis) -> int:
    with transakcja(k.conn):
        return usluga_wpis.dopisz_wpis(k, zapis)


def _zamknij(k: Kontekst, rok: int, miesiace: Iterable[int]) -> None:
    for miesiac in miesiace:
        with transakcja(k.conn):
            usluga_ksiega.zamknij_miesiac(k, ZamknijMiesiac(Okres.miesiac(rok, miesiac)))


def _ustaw(
    monkeypatch: pytest.MonkeyPatch,
    *,
    podatnik: DanePodatnika = PODATNIK_JDG,
    kasowa: bool | None = False,
) -> None:
    monkeypatch.setattr(usluga_jpk_dane, "dane_podatnika", lambda k, dzien: podatnik)
    monkeypatch.setattr(
        usluga_jpk_dane,
        "urzad_firmy",
        lambda k, dzien: UrzadFirmy(kod="0202", nazwa=None, adres=None, nip=None),
    )
    monkeypatch.setattr(usluga_jpk_dane, "metoda_kasowa", lambda k, rok: kasowa)


def _odmowa_przy(wywolanie: Callable[[], object]) -> Odmowa:
    with pytest.raises(Odmowa) as blad:
        wywolanie()
    return blad.value


def _wiersz_jpk(
    lp: int,
    *,
    nr_ksef: str | None = None,
    kod_kraju: str | None = None,
    nr_id: str | None = None,
    k7: Decimal | None = None,
    k8: Decimal | None = None,
    k9: Decimal | None = None,
    k10: Decimal | None = None,
    k11: Decimal | None = None,
    k12: Decimal | None = None,
    k13: Decimal | None = None,
    k14: Decimal | None = None,
    k15: Decimal | None = None,
    opis_br: str | None = None,
    k16b: Decimal | None = None,
    uwagi: str | None = None,
) -> WierszJpk:
    return WierszJpk(
        lp=lp,
        data=date(2027, 3, 10),
        nr_dowodu=f"FV {lp}/2027",
        nr_ksef=nr_ksef,
        kod_kraju=kod_kraju,
        nr_id=nr_id,
        nazwa="Dostawca fikcyjny",
        adres="ul. Testowa 1, 00-001 Warszawa",
        opis="Opis wiersza",
        k7=k7,
        k8=k8,
        k9=k9,
        k10=k10,
        k11=k11,
        k12=k12,
        k13=k13,
        k14=k14,
        k15=k15,
        opis_br=opis_br,
        k16b=k16b,
        uwagi=uwagi,
    )


def _dane(podatnik: DanePodatnika, wiersze: tuple[WierszJpk, ...], *, kasowy: bool = True) -> DaneJpk:
    return DaneJpk(
        rok=2027,
        od=date(2027, 1, 1),
        do=date(2027, 12, 31),
        cel=CelZlozenia.KOREKTA,
        kod_urzedu="0202",
        podatnik=podatnik,
        kasowy_pit=kasowy,
        spis_poczatkowy=Decimal("10000.00"),
        spis_koncowy=Decimal("8000.00"),
        koszty=Decimal("45800.00"),
        dochod=Decimal("-44800.00"),
        spisy_w_roku=(Spis(id=7, dzien=date(2027, 3, 31), rodzaj=RodzajSpisu.MIESIECZNY, wartosc=Decimal("1500.00")),),
        wiersze=wiersze,
        suma_przychodow=Decimal("1000.00"),
    )


def _wiersze_pelne() -> tuple[WierszJpk, ...]:
    # Jeden wiersz z każdą kolumną, druga pozycja z samą poprawą kosztu i trzecia z zerowym przychodem.
    pelny = _wiersz_jpk(
        1,
        nr_ksef=KSEF_FIKCYJNY,
        kod_kraju="PL",
        nr_id=NIP_FIKCYJNY,
        k7=Decimal("1000.00"),
        k9=Decimal("1000.00"),
        k10=Decimal("40000.00"),
        k11=Decimal("100.00"),
        k12=Decimal("2000.00"),
        k13=Decimal("3000.00"),
        k14=Decimal("5000.00"),
        k15=Decimal("50.00"),
        opis_br="Prace rozwojowe fikcyjne",
        k16b=Decimal("200.00"),
        uwagi="Uwaga testowa",
    )
    poprawa = _wiersz_jpk(2, k13=Decimal("-1200.00"), k14=Decimal("-1200.00"))
    zerowy = _wiersz_jpk(3, k8=Decimal("0.00"), k9=Decimal("0.00"))
    return (pelny, poprawa, zerowy)


# Przykład z opisu: spis 10 000,00, koszty 40 000,00 w K_10, wpis 5 000,00 i poprawa -1 200,00 w K_13.
# P_3 = 10 000,00 + 40 000,00 - 8 000,00 + 3 800,00 = 45 800,00.
def test_przyjecie_poprawa_przeniesiona_wchodzi_do_p3_przez_wiersze(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "40000.00", "FV 1/2027"))
    _dopisz(k, _wpis(date(2027, 4, 10), KolumnaKpir.POZOSTALE_WYDATKI, "5000.00", "FV 2/2027"))
    _dopisz(k, _wpis(date(2027, 5, 10), KolumnaKpir.POZOSTALE_WYDATKI, "-1200.00", "PRZ 1/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert dane.spis_poczatkowy == Decimal("10000.00")
    assert dane.spis_koncowy == Decimal("8000.00")
    assert dane.koszty == Decimal("45800.00")
    assert sum((w.k14 for w in dane.wiersze if w.k14 is not None), Decimal(0)) == Decimal("3800.00")


def test_plik_z_ksiegi_przechodzi_schemat_xsd(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, kasowa=True)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "40000.00", "FV 1/2027"))
    _dopisz(k, _wpis(date(2027, 4, 10), KolumnaKpir.POZOSTALE_WYDATKI, "5000.00", "FV 2/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    xml = jpk_pkpir_xml.buduj_xml(dane, ZEGAR_PO_ROKU)
    wynik = WalidatorXSD(jpk_pkpir_xml.SCHEMAT).waliduj(xml)
    assert wynik.ok, wynik.bledy
    assert b"<OsobaFizyczna>" in xml
    assert b"<Kasowy_PIT>1</Kasowy_PIT>" in xml


def test_jdg_pelny_plik_przechodzi_schemat_xsd() -> None:
    xml = jpk_pkpir_xml.buduj_xml(_dane(PODATNIK_JDG, _wiersze_pelne()), ZEGAR_PO_ROKU)
    wynik = WalidatorXSD(jpk_pkpir_xml.SCHEMAT).waliduj(xml)
    assert wynik.ok, wynik.bledy
    assert b"<OsobaFizyczna>" in xml
    assert b"<etd:ImiePierwsze>Jan</etd:ImiePierwsze>" in xml
    assert b"<CelZlozenia>2</CelZlozenia>" in xml
    assert b"<K_16A>Prace rozwojowe fikcyjne</K_16A>" in xml


def test_spolka_pelny_plik_przechodzi_schemat_xsd() -> None:
    xml = jpk_pkpir_xml.buduj_xml(_dane(PODATNIK_SPOLKA, _wiersze_pelne(), kasowy=False), ZEGAR_PO_ROKU)
    wynik = WalidatorXSD(jpk_pkpir_xml.SCHEMAT).waliduj(xml)
    assert wynik.ok, wynik.bledy
    assert b"<OsobaNiefizyczna>" in xml
    assert "<PelnaNazwa>Spółka Fikcyjna</PelnaNazwa>".encode() in xml
    assert b"<Kasowy_PIT>" not in xml


def test_kasowy_pit_pominiety_przy_braku_metody_kasowej() -> None:
    xml = jpk_pkpir_xml.buduj_xml(_dane(PODATNIK_JDG, _wiersze_pelne(), kasowy=False), ZEGAR_PO_ROKU)
    assert b"<Kasowy_PIT>" not in xml


def test_jdg_bez_imienia_daje_odmowe_schemat() -> None:
    bez_imienia = replace(PODATNIK_JDG, imie=None)
    odmowa = _odmowa_przy(lambda: jpk_pkpir_xml.buduj_xml(_dane(bez_imienia, _wiersze_pelne()), ZEGAR_PO_ROKU))
    assert odmowa.kod == "kpir.jpk_schemat"


def test_k16a_bez_k16b_daje_odmowe_schemat() -> None:
    wiersz = _wiersz_jpk(1, k7=Decimal("10.00"), k9=Decimal("10.00"), opis_br="Opis bez kwoty")
    odmowa = _odmowa_przy(lambda: jpk_pkpir_xml.buduj_xml(_dane(PODATNIK_JDG, (wiersz,)), ZEGAR_PO_ROKU))
    assert odmowa.kod == "kpir.jpk_schemat"


def test_wiersz_bez_dowodu_dostaje_numer_kpir(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", None))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert dane.wiersze[0].nr_dowodu == "KPIR/2027/1"


def test_kolumna_9_tylko_gdy_jest_przychod(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.SPRZEDAZ, "0.00", "FV 1/2027"))
    _dopisz(k, _wpis(date(2027, 3, 11), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 2/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert dane.wiersze[0].k9 == Decimal("0.00")
    assert dane.wiersze[1].k9 is None


@pytest.mark.parametrize(("kasowa", "znacznik"), [(True, True), (False, False)])
def test_metoda_kasowa_znacznik(k: Kontekst, monkeypatch: pytest.MonkeyPatch, kasowa: bool, znacznik: bool) -> None:
    _ustaw(monkeypatch, kasowa=kasowa)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert dane.kasowy_pit is znacznik
    assert (b"<Kasowy_PIT>1</Kasowy_PIT>" in jpk_pkpir_xml.buduj_xml(dane, ZEGAR_PO_ROKU)) is znacznik


def test_metoda_kasowa_bez_odpowiedzi_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch, kasowa=None)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027"))
    _zamknij(k, 2027, range(1, 13))
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False))
    assert odmowa.kod == "kpir.jpk_metoda_kasowa"


def test_otwarte_miesiace_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _zamknij(k, 2027, range(1, 12))
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False))
    assert odmowa.kod == "kpir.jpk_otwarte_miesiace"
    assert odmowa.komunikat == "Nie wszystkie miesiące roku są zamknięte: 12.2027."


def test_brak_spisu_zamykajacego_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _zamknij(k, 2027, range(1, 13))
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False))
    assert odmowa.kod == "kpir.jpk_brak_spisu"


def test_pusta_ksiega_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _zamknij(k, 2027, range(1, 13))
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False))
    assert odmowa.kod == "kpir.jpk_pusta_ksiega"


def test_brak_nazwy_kontrahenta_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027", nazwa=None, adres=None))
    _zamknij(k, 2027, range(1, 13))
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False))
    assert odmowa.kod == "kpir.jpk_brak_kontrahenta"
    assert odmowa.komunikat == "Brakuje nazwy albo adresu kontrahenta w pozycji 1."


def test_firma_od_15_maja_plik_od_dnia_rozpoczecia(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _firma(k, OkresCech(okno=Okno(od=date(2027, 5, 15), do=None), cechy=JDG_KPIR))
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.ROZPOCZECIE, date(2027, 5, 15), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 6, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027"))
    _zamknij(k, 2027, range(5, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert dane.od == date(2027, 5, 15)
    assert dane.do == date(2027, 12, 31)
    assert dane.spis_poczatkowy == Decimal("10000.00")
    assert dane.spisy_w_roku == ()


def test_spis_miesieczny_trafia_do_pkpirspis_bez_zmiany_p2(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.MIESIECZNY, date(2027, 3, 31), "1500.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    assert [(s.dzien, s.wartosc) for s in dane.spisy_w_roku] == [(date(2027, 3, 31), Decimal("1500.00"))]
    assert dane.spis_koncowy == Decimal("8000.00")


def test_rolnik_daje_odmowe(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    _ustaw(monkeypatch)
    odmowa = _odmowa_przy(lambda: usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=True))
    assert odmowa.kod == "kpir.jpk_rolnik"


def test_spolka_z_kpir_w_pliku_osoba_niefizyczna(k: Kontekst, monkeypatch: pytest.MonkeyPatch) -> None:
    k = _firma(k, OkresCech(okno=Okno(od=date(2027, 1, 1), do=None), cechy=SPOLKA_KPIR))
    _ustaw(monkeypatch, podatnik=PODATNIK_SPOLKA)
    _spis(k, RodzajSpisu.POCZATEK_ROKU, date(2027, 1, 1), "10000.00")
    _spis(k, RodzajSpisu.KONIEC_ROKU, date(2027, 12, 31), "8000.00")
    _dopisz(k, _wpis(date(2027, 3, 10), KolumnaKpir.ZAKUP_TOWAROW, "100.00", "FV 1/2027"))
    _zamknij(k, 2027, range(1, 13))
    dane = usluga_jpk_dane.zbierz_dane_jpk(k, 2027, CelZlozenia.PIERWSZE, rolnik=False)
    xml = jpk_pkpir_xml.buduj_xml(dane, ZEGAR_PO_ROKU)
    assert WalidatorXSD(jpk_pkpir_xml.SCHEMAT).waliduj(xml).ok
    assert b"<OsobaNiefizyczna>" in xml
