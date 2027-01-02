"""SQL szukania wpisów KPiR do przypięcia dokumentu. Czyta czynne wpisy bez ograniczenia do miesiąca."""

from __future__ import annotations

import sqlite3

from eliczydlo.silnik.baza.odczyt import sql_czynne

TABELA = "kpir_wpis"

# Kolejność kolumn: id, numer dowodu, numer KSeF, opis, dzień ujęcia i suma kwot kolumn w groszach.
type WierszWpisu = tuple[int, str | None, str | None, str, str, int]


def _zapytanie() -> str:
    # Storno zdejmuje wpis z sumy, więc wpis, który storno zniosło, nie jest do wskazania.
    # `sql_czynne` tego nie wyklucza, bo liczy się z parą wpisu i storna.
    return (
        "SELECT w.id, w.numer_dowodu, w.numer_ksef, w.opis, w.data_ujecia, "
        "(SELECT COALESCE(SUM(k.kwota_gr), 0) FROM kpir_wpis_kwota AS k WHERE k.wpis_id = w.id) "
        f"FROM {sql_czynne(TABELA)} AS w "
        "WHERE w.rodzaj_zapisu <> 'storno' AND NOT EXISTS "
        f"(SELECT 1 FROM {TABELA} AS c WHERE c.koryguje_id = w.id AND c.rodzaj_zapisu = 'storno')"
    )


def czynne(conn: sqlite3.Connection) -> list[WierszWpisu]:
    """Wszystkie czynne wpisy KPiR, od najstarszego id."""
    return conn.execute(_zapytanie() + " ORDER BY w.id").fetchall()


def czynny(conn: sqlite3.Connection, wpis_id: int) -> WierszWpisu | None:
    """Czynny wpis o tym id. Brak wiersza albo wpis zniesiony stornem to `None`."""
    wiersz: WierszWpisu | None = conn.execute(_zapytanie() + " AND w.id = ?", (wpis_id,)).fetchone()
    return wiersz
