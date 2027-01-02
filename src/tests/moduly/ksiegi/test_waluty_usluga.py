"""Usługa walut (N08-2-4) na bazie tymczasowej: operacje 17 do 27 z opisu kroku i kurs z ostatniej tabeli NBP.

Wartości z opisu są w komentarzu nad każdym testem. Dekrety zapisuje usługa dekretu, więc reguły dekretu biorą w tym
udział. Tabele NBP podaje atrapa portu, a usługa szuka ostatniej tabeli tak jak rdzeń. Dane są fikcyjne.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.ksiegi import usluga
from eliczydlo.moduly.ksiegi.dane_dekret import (
    KursDekretu,
    PozycjaDekretu,
    RodzajDowodu,
    Strona,
    ZapiszDekret,
    ZrodloKursu,
)
from eliczydlo.moduly.ksiegi.dane_konto import DodajKonto, RodzajKonta, TypSalda, WczytajPlanWzorcowy
from eliczydlo.moduly.ksiegi.dane_okres import OtworzOkres, RodzajOkresu
from eliczydlo.moduly.ksiegi.dane_rozrachunki import OtworzRozrachunek
from eliczydlo.moduly.ksiegi.dane_waluty import (
    CofnijWycene,
    PytanieKursuOperacji,
    RodzajOperacjiWalutowej,
    SaldoRachunku,
    WycenWaluty,
    WynikWycenyWalut,
)
from eliczydlo.moduly.ksiegi.operacje_waluty import OPERACJE as OPERACJE_WALUT
from eliczydlo.moduly.rdzen.usluga_kurs import MAX_ZAPYTAN
from eliczydlo.operacje.deklaracja import Skutek
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.zegar import Zegar
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy
from tests.atrapy.porty import AtrapaNbp, atrapy_portow

PRZEPISY = wczytaj()
# Zegar po 15.11.2027, bo test poniedziałku pyta o tabelę z tego dnia, a NBP nie podaje kursu z przyszłości.
_ZEGAR = datetime(2027, 12, 1, 12, 0, tzinfo=UTC)
SPOLKA_ZOO = Cechy(
    forma=Forma.SPOLKA_ZOO,
    ksiega=Ksiega.KSIEGI_RACHUNKOWE,
    opodatkowanie=Opodatkowanie.CIT,
    vat=StatusVat.CZYNNY,
)
_DZIEN_BILANSOWY = date(2026, 12, 31)


def _odmowa(funkcja: Callable[[], object]) -> str:
    with pytest.raises(Odmowa) as blad:
        funkcja()
    return blad.value.kod


def _nbp(k: Kontekst) -> AtrapaNbp:
    nbp = k.porty.nbp
    assert isinstance(nbp, AtrapaNbp)
    return nbp


def _tabela(dzien: date, mid: str) -> bytes:
    # Odpowiedź NBP za dzień: kurs idzie jako liczba JSON, żeby Decimal zachował cyfry.
    return (
        f'[{{"table": "A", "no": "A/{dzien:%m%d}/26", "effectiveDate": "{dzien.isoformat()}", '
        f'"rates": [{{"currency": "euro", "code": "EUR", "mid": {mid}}}]}}]'
    ).encode()


def _kurs(k: Kontekst, dzien: date, mid: str) -> None:
    # Tabela A ogłoszona tego dnia. Usługa bierze ją z atrapy, gdy w bazie nie ma jeszcze tego dnia.
    _nbp(k).tabele[dzien] = _tabela(dzien, mid)


def _rok(k: Kontekst, nazwa: str, od: date, do: date) -> int:
    okres = usluga.otworz_okres(k, OtworzOkres(nazwa, od, do, RodzajOkresu.ZWYKLY, None, None))
    return okres.id


def _dekret_eur(
    k: Kontekst, dzien: date, pozycje: tuple[PozycjaDekretu, ...], kurs: str, numer: str
) -> int:
    wynik = usluga.zapisz_dekret(
        k,
        ZapiszDekret(
            data_operacji=dzien,
            data_ujecia=dzien,
            rodzaj_dowodu=RodzajDowodu.ZEWNETRZNY_OBCY,
            numer_dowodu=numer,
            data_dowodu=None,
            opis="Faktura w walucie",
            osoba_odpowiedzialna="Anna",
            pozycje=pozycje,
            kurs=KursDekretu(waluta="EUR", kurs=Decimal(kurs), dzien=dzien, tabela=None, zrodlo=ZrodloKursu.DOWOD),
        ),
    )
    return wynik.id


def _zapis(k: Kontekst, dekret_id: int, konto: str) -> int:
    wiersz = k.conn.execute(
        "SELECT z.id FROM zapis AS z JOIN konto AS kk ON kk.id = z.konto_id WHERE z.dekret_id = ? AND kk.numer = ?",
        (dekret_id, konto),
    ).fetchone()
    return int(wiersz[0])


def _naleznosc(k: Kontekst, kurs: str, kwota_pln: str) -> None:
    # Należność 1000 EUR z 1.12.2026 po kursie zakupu: Wn 200.A, przeciwstawnie Ma 700.
    dekret = _dekret_eur(
        k,
        date(2026, 12, 1),
        (
            PozycjaDekretu(konto="200.A", strona=Strona.WN, kwota=Decimal(kwota_pln), waluta="EUR", kwota_waluty=Decimal("1000.00")),
            PozycjaDekretu(konto="700", strona=Strona.MA, kwota=Decimal(kwota_pln), waluta="EUR", kwota_waluty=Decimal("1000.00")),
        ),
        kurs,
        "FV EUR 1",
    )
    usluga.otworz_rozrachunek(k, OtworzRozrachunek(zapis_id=_zapis(k, dekret, "200.A"), kontrahent_id=None, termin=None))


def _zobowiazanie(k: Kontekst, kurs: str, kwota_pln: str) -> None:
    # Zobowiązanie 1000 EUR z 10.12.2026: Wn 402, Ma 200.C. Kurs zakupu 4,2512 daje 4 251,20 zł.
    dekret = _dekret_eur(
        k,
        date(2026, 12, 10),
        (
            PozycjaDekretu(konto="402", strona=Strona.WN, kwota=Decimal(kwota_pln), waluta="EUR", kwota_waluty=Decimal("1000.00")),
            PozycjaDekretu(konto="200.C", strona=Strona.MA, kwota=Decimal(kwota_pln), waluta="EUR", kwota_waluty=Decimal("1000.00")),
        ),
        kurs,
        "FZ EUR 1",
    )
    usluga.otworz_rozrachunek(k, OtworzRozrachunek(zapis_id=_zapis(k, dekret, "200.C"), kontrahent_id=None, termin=None))


def _wycen(
    k: Kontekst,
    okres_id: int,
    rachunki: tuple[SaldoRachunku, ...] = (),
    konto_przychodow: str = "760",
    konto_kosztow: str = "402",
) -> WynikWycenyWalut:
    return usluga.wycen_waluty(
        k,
        WycenWaluty(
            okres_obrotowy_id=okres_id,
            konto_przychodow=konto_przychodow,
            konto_kosztow=konto_kosztow,
            rachunki=rachunki,
        ),
    )


def _wiersze_wyceny(k: Kontekst) -> list[tuple[int, int | None, int | None, int]]:
    wiersze = k.conn.execute(
        "SELECT id, dekret_wyceny_id, dekret_odwrocenia_id, skutek_gr FROM wycena_zobowiazania ORDER BY id"
    ).fetchall()
    return [(int(w[0]), w[1], w[2], int(w[3])) for w in wiersze]


def _wynik_roku(k: Kontekst, od: date, do: date) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    wynik = usluga.wycena_w_wyniku(k, Okres(od, do))
    return (wynik.wycena_przychody, wynik.wycena_koszty, wynik.odwrocenie_przychody, wynik.odwrocenie_koszty)


@pytest.fixture
def firma(tmp_path: Path) -> Iterator[Callable[[], Kontekst]]:
    conn = baza_testowa(tmp_path / "firma.sqlite")

    def otworz() -> Kontekst:
        f = Firma(
            id="firma-zoo",
            nazwa="Spółka testowa",
            okresy=(OkresCech(okno=Okno(od=date(2026, 1, 1), do=None), cechy=SPOLKA_ZOO),),
        )
        k = dataclasses.replace(
            kontekst_testowy(conn),
            firma=f,
            przepisy=PRZEPISY,
            zegar=Zegar(_ZEGAR),
            porty=atrapy_portow(nbp=AtrapaNbp()),
        )
        usluga.wczytaj_plan_wzorcowy(k, WczytajPlanWzorcowy())
        for numer in ("200.A", "200.B", "200.C"):
            usluga.dodaj_konto(k, DodajKonto(numer=numer, nazwa=f"Kontrahent {numer}", rodzaj=None, typ_salda=None, w_dniu=None))
        # Konta wynikowe o saldzie dwustronnym: zespół 4 to koszt, zespół 7 to przychód.
        for numer in ("499", "799"):
            usluga.dodaj_konto(
                k,
                DodajKonto(numer=numer, nazwa=f"Dwustronne {numer}", rodzaj=RodzajKonta.WYNIKOWE, typ_salda=TypSalda.DWUSTRONNE, w_dniu=False),
            )
        return k

    yield otworz
    conn.close()


def test_kurs_operacji_kupno_bez_kursu_odmawia_bez_nbp(firma: Callable[[], Kontekst]) -> None:
    # Przykład 2: kupno bez kursu z transakcji odmawia, zanim usługa sięgnie po tabelę NBP.
    k = firma()
    kod = _odmowa(
        lambda: usluga.kurs_operacji(
            k,
            PytanieKursuOperacji(
                waluta="EUR",
                rodzaj=RodzajOperacjiWalutowej.KUPNO_SPRZEDAZ_WALUT,
                dzien_operacji=date(2026, 12, 10),
                kwota_waluty=Decimal("1000"),
                kurs_zastosowany=None,
            ),
        )
    )
    assert kod == "ksiegi.brak_kursu_zastosowanego"
    assert _nbp(k).zapytania == []


def test_kurs_operacji_zastosowany_daje_4310(firma: Callable[[], Kontekst]) -> None:
    # Przykład 1: 1 000 po kursie 4,3100 daje 4 310,00 zł, a usługa nie potrzebuje tabeli NBP.
    k = firma()
    wynik = usluga.kurs_operacji(
        k,
        PytanieKursuOperacji(
            waluta="EUR",
            rodzaj=RodzajOperacjiWalutowej.KUPNO_SPRZEDAZ_WALUT,
            dzien_operacji=date(2026, 12, 10),
            kwota_waluty=Decimal("1000"),
            kurs_zastosowany=Decimal("4.3100"),
        ),
    )
    assert wynik.kwota("wartosc").wartosc == Decimal("4310.00")
    assert _nbp(k).zapytania == []


def test_kurs_operacji_poniedzialek_po_swiecie_bierze_tabele_z_piatku(firma: Callable[[], Kontekst]) -> None:
    # Operacja w poniedziałek 15.11.2027, po czwartkowym święcie 11.11. Dzień przed to niedziela 14.11, więc szukanie
    # idzie wstecz: 14.11 i 13.11 bez tabeli, tabela z piątku 12.11 po kursie 4,2505 daje 10 × 4,2505 = 42,51 zł.
    k = firma()
    _kurs(k, date(2027, 11, 12), "4.2505")
    wynik = usluga.kurs_operacji(
        k,
        PytanieKursuOperacji(
            waluta="EUR",
            rodzaj=RodzajOperacjiWalutowej.POZOSTALA,
            dzien_operacji=date(2027, 11, 15),
            kwota_waluty=Decimal("10.00"),
            kurs_zastosowany=None,
        ),
    )
    assert wynik.kwota("wartosc").wartosc == Decimal("42.51")
    assert _nbp(k).zapytania == [date(2027, 11, 14), date(2027, 11, 13), date(2027, 11, 12)]


def test_operacje_walut_sa_w_spisie_z_wlasnymi_kluczami() -> None:
    klucze = [operacja.klucz for operacja in OPERACJE_WALUT]
    assert klucze == ["ksiegi.kurs_operacji", "ksiegi.waluty_wycen", "ksiegi.waluty_wycene_cofnij"]
    assert OPERACJE_WALUT[0].skutek is Skutek.ODCZYT


# Przykład 17: wycena przykładu 10 (zobowiązanie 1000 EUR, strata 48,80) tworzy dekret z 31.12.2026 i odwrotny z 1.01.2027.
def test_17_wycena_tworzy_dekret_i_odwrocenie(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    wynik = _wycen(k, okres_2026)
    assert wynik.wycenione == 1
    assert wynik.koszty == Decimal("48.80")
    assert wynik.przychody == Decimal("0")
    (wiersz,) = _wiersze_wyceny(k)
    assert wiersz[3] == -4880
    daty = k.conn.execute(
        "SELECT data_ujecia FROM dekret WHERE id IN (?, ?) ORDER BY id", (wiersz[1], wiersz[2])
    ).fetchall()
    assert [d[0] for d in daty] == ["2026-12-31", "2027-01-01"]


# Przykład 18: druga wycena tych samych pozycji odmawia `ksiegi.wycena_istnieje`; po cofnięciu przechodzi.
def test_18_druga_wycena_odmawia_a_po_cofnieciu_przechodzi(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026)
    assert _odmowa(lambda: _wycen(k, okres_2026)) == "ksiegi.wycena_istnieje"
    (wiersz,) = _wiersze_wyceny(k)
    usluga.cofnij_wycene(k, CofnijWycene(wycena_id=wiersz[0], powod="Zła data kursu"))
    wynik = _wycen(k, okres_2026)
    assert wynik.wycenione == 1


# Przykład 19: pozycja z przykładu 12 (księgowa 4 300,00 przy bilansowej 4 300,00) zapisuje wiersz bez dekretów.
def test_19_skutek_zerowy_zapisuje_wiersz_bez_dekretow(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _naleznosc(k, "4.3000", "4300.00")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    wynik = _wycen(k, okres_2026)
    assert wynik.bez_roznicy == 1
    ((_, wycena, odwrocenie, skutek),) = _wiersze_wyceny(k)
    assert (wycena, odwrocenie, skutek) == (None, None, 0)
    dekrety = k.conn.execute("SELECT COUNT(*) FROM dekret WHERE numer_dowodu LIKE 'WYCENA%'").fetchone()
    assert dekrety[0] == 0


# Przykład 20: konto 030 to inwestycja długoterminowa, której ta wycena nie obejmuje. Odmowa przed pobraniem tabeli.
def test_20_konto_030_odmawia_bez_pobrania_tabeli(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    kod = _odmowa(
        lambda: _wycen(k, okres_2026, (SaldoRachunku(konto="030", waluta="EUR", kwota_waluty=Decimal("1000")),))
    )
    assert kod == "ksiegi.inwestycja_dlugoterminowa"
    assert _wiersze_wyceny(k) == []
    assert _nbp(k).zapytania == []


# Przykład 21: bez roku 2027 wycena odmawia `ksiegi.brak_nastepnego_okresu` i nie zapisuje nic ani nie pobiera tabeli.
def test_21_bez_nastepnego_roku_odmawia_bez_zapisu(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    assert _odmowa(lambda: _wycen(k, okres_2026)) == "ksiegi.brak_nastepnego_okresu"
    assert _wiersze_wyceny(k) == []
    dekrety = k.conn.execute("SELECT COUNT(*) FROM dekret WHERE numer_dowodu LIKE 'WYCENA%'").fetchone()
    assert dekrety[0] == 0
    assert _nbp(k).zapytania == []


# Przykład 22 z opisu mówi: kurs tylko z 30.12 przy pytaniu o 31.12 daje `rdzen.brak_kursu`. Polecenie zmienia tę regułę:
# wycena bierze ostatnią tabelę ogłoszoną nie później niż dzień bilansowy, czyli 30.12, a brak kursu to dopiero brak tabel
# w ostatnich dniach. Ten przykład wymaga rozstrzygnięcia przez lidera, bo jego wartość z opisu jest sprzeczna z regułą.
def test_22_31_12_bez_tabeli_bierze_tabele_z_30_12(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, date(2026, 12, 30), "4.3000")
    wynik = _wycen(k, okres_2026)
    assert wynik.koszty == Decimal("48.80")
    assert _nbp(k).zapytania == [_DZIEN_BILANSOWY, date(2026, 12, 30)]
    (tabela,) = k.conn.execute("SELECT data_kursu FROM wycena_zobowiazania").fetchall()
    assert tabela[0] == "2026-12-30"


def test_brak_tabel_w_ostatnich_dniach_daje_brak_kursu(firma: Callable[[], Kontekst]) -> None:
    # Bez żadnej tabeli w ostatnich dniach szukanie się kończy i wycena odmawia `rdzen.brak_kursu`.
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    assert _odmowa(lambda: _wycen(k, okres_2026)) == "rdzen.brak_kursu"
    assert len(_nbp(k).zapytania) == MAX_ZAPYTAN
    assert _wiersze_wyceny(k) == []


# Przykład 23: należność wyceniona o +1 000 daje w 2026 wycena_przychody 1 000 i resztę zero.
def test_23_wycena_w_wyniku_2026_daje_przychod_1000(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _naleznosc(k, "3.3000", "3300.00")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026)
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == (
        Decimal("1000.00"),
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
    )


# Przykład 24: w 2027 odwrocenie_przychody −1 000 i reszta zero.
def test_24_wycena_w_wyniku_2027_daje_odwrocenie_minus_1000(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _naleznosc(k, "3.3000", "3300.00")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026)
    assert _wynik_roku(k, date(2027, 1, 1), date(2027, 12, 31)) == (
        Decimal("0"),
        Decimal("0"),
        Decimal("-1000.00"),
        Decimal("0"),
    )


# Przykład 25: po cofnięciu wyceny oba lata mają cztery zera.
def test_25_po_cofnieciu_oba_lata_cztery_zera(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _naleznosc(k, "3.3000", "3300.00")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026)
    (wiersz,) = _wiersze_wyceny(k)
    usluga.cofnij_wycene(k, CofnijWycene(wycena_id=wiersz[0], powod="Pomyłka"))
    zera = (Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"))
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == zera
    assert _wynik_roku(k, date(2027, 1, 1), date(2027, 12, 31)) == zera


# Przykład 26: zobowiązanie ze stratą 48,80 daje w 2026 wycena_koszty 48,80, a w 2027 odwrocenie_koszty −48,80.
def test_26_zobowiazanie_ze_strata_daje_koszty_i_odwrocenie(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026)
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == (
        Decimal("0"),
        Decimal("48.80"),
        Decimal("0"),
        Decimal("0"),
    )
    assert _wynik_roku(k, date(2027, 1, 1), date(2027, 12, 31)) == (
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
        Decimal("-48.80"),
    )


# Przykład 27: rok bez wycen daje cztery zera.
def test_27_rok_bez_wycen_cztery_zera(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == (
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
    )


# Konto wynikowe o saldzie dwustronnym z zespołu 4 to koszt, choć saldo nie jest Wn ani Ma. Strata 48,80 idzie na koszt.
def test_konto_dwustronne_zespolu_4_to_koszt(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    _zobowiazanie(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026, konto_kosztow="499")
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == (
        Decimal("0"),
        Decimal("48.80"),
        Decimal("0"),
        Decimal("0"),
    )


# Konto dwustronne z zespołu 7 to przychód, więc zysk 48,80 idzie do przychodów.
def test_konto_dwustronne_zespolu_7_to_przychod(firma: Callable[[], Kontekst]) -> None:
    k = firma()
    okres_2026 = _rok(k, "2026", date(2026, 1, 1), _DZIEN_BILANSOWY)
    _rok(k, "2027", date(2027, 1, 1), date(2027, 12, 31))
    # Należność 1000 EUR zakupiona po 4,2512 to 4 251,20 zł, a na dzień bilansowy po 4,3000 to 4 300,00 zł: zysk 48,80.
    _naleznosc(k, "4.2512", "4251.20")
    _kurs(k, _DZIEN_BILANSOWY, "4.3000")
    _wycen(k, okres_2026, konto_przychodow="799")
    assert _wynik_roku(k, date(2026, 1, 1), _DZIEN_BILANSOWY) == (
        Decimal("48.80"),
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
    )
