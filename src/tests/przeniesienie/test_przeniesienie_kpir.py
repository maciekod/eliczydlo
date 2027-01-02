"""Przeniesienie księgi KPiR, spisów i poprawek ze starej bazy (N03-1-13) na syntetycznej bazie.

Stara baza ma tylko kolumny, których używa opis `opisy/kpir.toml`, w tych samych nazwach co `stary_schemat.tsv`.
Dane są fikcyjne. Każdy test bierze jeden przypadek z opisu: wpis z kwotą, poprawę, spis, naturę i wyłączenie.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import eliczydlo
from eliczydlo.przeniesienie.budowa import CO_DALEJ_OBCY_PODMIOT
from eliczydlo.przeniesienie.dowod import dowod
from eliczydlo.przeniesienie.ladowanie import WynikLadowania, zaladuj
from eliczydlo.przeniesienie.opis import wczytaj
from eliczydlo.przeniesienie.zrodlo import Zrodlo
from eliczydlo.silnik.baza import migruj, otworz
from eliczydlo.silnik.zegar import Zegar

KORZEN = Path(eliczydlo.__file__).resolve().parent
OPIS = KORZEN / "przeniesienie" / "opisy" / "kpir.toml"
ZEGAR = Zegar(datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc))

# Stara baza z kolumnami, które czyta opis. Kolumny 11 i 16 to sumy, więc ich tu nie ma.
STARA_BAZA = """
CREATE TABLE podmiot (id INTEGER PRIMARY KEY, entity_id TEXT);
CREATE TABLE kpir_wpis (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rok INTEGER NOT NULL,
  lp INTEGER NOT NULL,
  miesiac TEXT NOT NULL,
  data_zdarzenia TEXT NOT NULL,
  kol3_nr_ksef TEXT,
  kol4_nr_dowodu TEXT,
  kol5_id_podatkowy_kraj TEXT,
  kol6_nazwa TEXT,
  kol7_adres TEXT,
  kol8_opis TEXT NOT NULL,
  kol9_wartosc_sprzedanych_towarow TEXT,
  kol10_pozostale_przychody TEXT,
  kol12_zakup_towarow TEXT,
  kol13_koszty_uboczne_zakupu TEXT,
  kol14_wynagrodzenia TEXT,
  kol15_pozostale_wydatki TEXT,
  kol17_wolna TEXT,
  kol18_koszty_br TEXT,
  kol19_uwagi TEXT,
  zrodlo_typ TEXT,
  zrodlo_id INTEGER,
  miesiac_zamkniety INTEGER,
  utworzono_ts TEXT NOT NULL,
  storno_faktury_zakupu_id INTEGER,
  samochod_rodzaj TEXT,
  samochod_wartosc_ubezpieczenia TEXT,
  entity_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE poprawa_kosztu_zakupu (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kpir_wpis_id INTEGER NOT NULL,
  faktura_zakupu_id INTEGER,
  miesiac_pierwotny TEXT,
  kwota TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE remanent (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rok INTEGER NOT NULL,
  typ TEXT NOT NULL,
  data TEXT NOT NULL,
  wartosc TEXT NOT NULL,
  sciezka_dokumentu TEXT,
  kpir_wpis_id INTEGER,
  utworzono_ts TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE pozycja_remanentu (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  remanent_id INTEGER NOT NULL,
  lp INTEGER NOT NULL,
  nazwa TEXT NOT NULL,
  ilosc TEXT NOT NULL,
  jm TEXT NOT NULL,
  cena_jednostkowa TEXT NOT NULL,
  wartosc TEXT NOT NULL,
  utworzono_ts TEXT NOT NULL,
  stawka_vat TEXT,
  zbior TEXT,
  entity_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE wynagrodzenie_natura (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kpir_wpis_id INTEGER NOT NULL,
  kwota TEXT NOT NULL,
  utworzono TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE wylaczenie_ze_skladki (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rok INTEGER NOT NULL,
  miesiac TEXT NOT NULL,
  przychod TEXT,
  koszt TEXT,
  podstawa_prawna TEXT NOT NULL,
  opis TEXT NOT NULL,
  srodek_trwaly_id INTEGER,
  kpir_wpis_id INTEGER,
  utworzono_ts TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT ''
);
"""


def _stara(plik: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(plik)
    conn.executescript(STARA_BAZA)
    return conn


def _wpis(
    stara: sqlite3.Connection,
    *,
    rok: int = 2027,
    lp: int = 1,
    data: str = "2027-01-10",
    opis: str = "Zakup towaru",
    zrodlo_typ: str | None = None,
    zrodlo_id: int | None = None,
    **kolumny: str | None,
) -> int:
    dane = {"kol9_wartosc_sprzedanych_towarow": None, "kol12_zakup_towarow": None, **kolumny}
    kolumny_sql = ", ".join(dane)
    znaki = ", ".join("?" for _ in dane)
    cur = stara.execute(
        f"INSERT INTO kpir_wpis (rok, lp, miesiac, data_zdarzenia, kol8_opis, zrodlo_typ, zrodlo_id, utworzono_ts, "
        f"{kolumny_sql}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, {znaki})",
        (rok, lp, data[:7], data, opis, zrodlo_typ, zrodlo_id, "2027-01-10T08:00:00.000Z", *dane.values()),
    )
    stara.commit()
    return int(cur.lastrowid or 0)


def _przenies(tmp_path: Path, stara_plik: Path, nazwa: str) -> tuple[WynikLadowania, Path]:
    nowa = tmp_path / f"{nazwa}.sqlite"
    conn = otworz(nowa)
    migruj(conn, teraz=ZEGAR.teraz())
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN IMMEDIATE")
    zrodlo = Zrodlo(
        polaczenie=sqlite3.connect(f"{stara_plik.resolve().as_uri()}?mode=ro", uri=True),
        konfiguracja={},
    )
    try:
        wynik = zaladuj(zrodlo, conn, ("kpir",), (), ZEGAR)
        conn.execute("COMMIT")
    finally:
        zrodlo.zamknij()
        conn.close()
    return wynik, nowa


def _dowod(stara: Path, nowa: Path, wynik: WynikLadowania):  # type: ignore[no-untyped-def]
    return dowod(stara, nowa, (wczytaj(OPIS),), przyjete=wynik.przyjete)


def _zapytanie(nowa: Path, sql: str) -> list[tuple[object, ...]]:
    conn = sqlite3.connect(nowa)
    try:
        return list(conn.execute(sql).fetchall())
    finally:
        conn.close()


def test_opis_pokrywa_kolumny_starych_tabel_kpir(tmp_path: Path) -> None:
    stara = _stara(tmp_path / "stara.sqlite")
    kolumny = {
        t: {r[1] for r in stara.execute(f"PRAGMA table_info({t})")}
        for t in ("kpir_wpis", "poprawa_kosztu_zakupu", "remanent", "pozycja_remanentu", "wynagrodzenie_natura", "wylaczenie_ze_skladki")
    }
    stara.close()
    opis = {t.stara: t for t in wczytaj(OPIS).tabele}
    for tabela, nazwy in kolumny.items():
        # Każda kolumna starej tabeli ma los w opisie: odtwarzana albo wymieniona w `nieodtworzone` z powodem.
        z_losem = set(opis[tabela].kolumny) | set(opis[tabela].nieodtworzone)
        assert nazwy <= z_losem, f"{tabela}: bez losu {sorted(nazwy - z_losem)}"


def test_wpis_z_kwota_zakupu_dostaje_kwote_w_kolumnie_kosztu(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    _wpis(stara, kol12_zakup_towarow="123.45", zrodlo_typ=None)
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "zakup")

    assert wynik.odmowy == ()
    assert _zapytanie(nowa, "SELECT kolumna, kwota_gr FROM kpir_wpis_kwota") == [("zakup_towarow", 12345)]
    assert _zapytanie(nowa, "SELECT zrodlo, rodzaj_dowodu FROM kpir_wpis") == [("reczny", "dowod_wewnetrzny")]


def test_faktura_zakupu_z_id_przechodzi_na_zrodlo_faktury(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    _wpis(stara, kol12_zakup_towarow="50.00", zrodlo_typ="faktura_zakupu", zrodlo_id=7)
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "faktura")

    assert wynik.odmowy == ()
    assert _zapytanie(nowa, "SELECT zrodlo, zrodlo_id FROM kpir_wpis") == [("faktura_zakupu", 7)]


def test_nieznane_zrodlo_daje_sprawe_a_nie_domysl(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    _wpis(stara, kol12_zakup_towarow="10.00", zrodlo_typ="cos_innego", zrodlo_id=3)
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "nieznane")

    assert [s.kod for s in wynik.sprawy] == ["kpir.stare_zrodlo"]
    assert _zapytanie(nowa, "SELECT COUNT(*) FROM kpir_wpis") == [(0,)]


def test_poprawa_kosztu_idzie_do_kolumny_wybranej_przez_uzytkownika(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    wpis = _wpis(stara, kol12_zakup_towarow="100.00")
    stara.execute(
        "INSERT INTO poprawa_kosztu_zakupu (kpir_wpis_id, miesiac_pierwotny, kwota) VALUES (?, ?, ?)",
        (wpis, "2027-01", "-5.00"),
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "poprawa")

    assert [s.kod for s in wynik.sprawy] == ["kpir.stara_poprawa_bez_kolumny"]
    assert _zapytanie(nowa, "SELECT COUNT(*) FROM kpir_wpis_kwota WHERE kwota_gr = -500") == [(0,)]


def test_spis_z_natury_i_pozycja_przechodza_z_wartoscia(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    stara.execute(
        "INSERT INTO remanent (id, rok, typ, data, wartosc, utworzono_ts) VALUES (1, 2026, 'koncowy', '2026-12-31', '30.00', '2026-12-31T12:00:00.000Z')"
    )
    stara.execute(
        "INSERT INTO pozycja_remanentu (remanent_id, lp, nazwa, ilosc, jm, cena_jednostkowa, wartosc, utworzono_ts) "
        "VALUES (1, 1, 'Towar 001', '1', 'szt', '30.00', '30.00', '2026-12-31T12:00:00.000Z')"
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "spis")

    assert [s.kod for s in wynik.sprawy] == []
    assert _zapytanie(nowa, "SELECT rodzaj, dzien FROM remanent") == [("koniec_roku", "2026-12-31")]
    assert _zapytanie(nowa, "SELECT numer, wartosc_gr FROM remanent_pozycja") == [(1, 3000)]


def test_spis_nieznanego_typu_daje_sprawe(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    stara.execute(
        "INSERT INTO remanent (id, rok, typ, data, wartosc, utworzono_ts) VALUES (1, 2026, 'dziwny', '2026-06-30', '0.00', '2026-06-30T12:00:00.000Z')"
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "spis_dziwny")

    assert [s.kod for s in wynik.sprawy] == ["kpir.spis_nierozpoznany"]
    assert _zapytanie(nowa, "SELECT COUNT(*) FROM remanent") == [(0,)]


def test_natura_trafia_do_kolumny_w_tym_natura_wpisu(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    wpis = _wpis(stara, kol14_wynagrodzenia="1000.00")
    stara.execute(
        "INSERT INTO wynagrodzenie_natura (kpir_wpis_id, kwota, utworzono) VALUES (?, ?, ?)",
        (wpis, "200.00", "2027-01-10T08:00:00.000Z"),
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "natura")

    assert wynik.odmowy == ()
    assert _zapytanie(nowa, "SELECT w_tym_natura_gr FROM kpir_wpis") == [(20000,)]


def test_wylaczenie_ze_srodkiem_odmawia_bez_zgadywania_numeru(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    stara.execute(
        "INSERT INTO wylaczenie_ze_skladki (rok, miesiac, przychod, podstawa_prawna, opis, srodek_trwaly_id, utworzono_ts) "
        "VALUES (2027, '2027-03', '500.00', 'art. 18', 'zbycie', 9, '2027-03-31T12:00:00.000Z')"
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "wylaczenie_srodek")

    assert [o.kod for o in wynik.odmowy] == ["kpir.wylaczenie_czeka_na_srodek"]
    assert _zapytanie(nowa, "SELECT COUNT(*) FROM kwota_wpisana") == [(0,)]


def test_wylaczenie_bez_srodka_zapisuje_kwote_z_okresem_miesiaca(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    stara.execute(
        "INSERT INTO wylaczenie_ze_skladki (rok, miesiac, przychod, podstawa_prawna, opis, utworzono_ts) "
        "VALUES (2027, '2027-02', '250.00', 'art. 18', 'zbycie', '2027-02-28T12:00:00.000Z')"
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "wylaczenie")

    assert wynik.odmowy == ()
    assert _zapytanie(nowa, 'SELECT rodzaj, od, "do", kwota_gr FROM kwota_wpisana') == [
        ("zus.zbycie_przychod_wylaczony", "2027-02-01", "2027-02-28", 25000)
    ]


def test_cudzy_wpis_odmawia_z_rada_o_podmiocie(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    stara.execute("INSERT INTO podmiot (id, entity_id) VALUES (1, 'FIRMA-A')")
    stara.execute(
        "INSERT INTO kpir_wpis (rok, lp, miesiac, data_zdarzenia, kol8_opis, kol12_zakup_towarow, utworzono_ts, entity_id) "
        "VALUES (2027, 1, '2027-01', '2027-01-10', 'obcy', '10.00', '2027-01-10T08:00:00.000Z', 'FIRMA-B')"
    )
    stara.commit()
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "obcy")

    assert [o.kod for o in wynik.odmowy] == ["przeniesienie.obcy_podmiot"]
    assert wynik.odmowy[0].co_dalej == CO_DALEJ_OBCY_PODMIOT
    assert _zapytanie(nowa, "SELECT COUNT(*) FROM kpir_wpis") == [(0,)]


def test_dowod_pokazuje_sume_przychodu_i_zgodnosc_wpisow(tmp_path: Path) -> None:
    stara_plik = tmp_path / "stara.sqlite"
    stara = _stara(stara_plik)
    _wpis(stara, kol9_wartosc_sprzedanych_towarow="200.00", kol10_pozostale_przychody="50.00")
    stara.close()

    wynik, nowa = _przenies(tmp_path, stara_plik, "dowod")
    sumy = {s.nazwa: s for t in _dowod(stara_plik, nowa, wynik) for s in t.sumy}

    assert sumy["KPiR: liczba wpisów"].zgodna
