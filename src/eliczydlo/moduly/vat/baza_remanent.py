"""SQL remanentu VAT: czynne wpisy dotychczasowego rozliczenia remanentu. Bez reguł i bez dziennika."""

from __future__ import annotations

import sqlite3

from eliczydlo.silnik.baza.odczyt import sql_czynne


def czynne_remanenty(conn: sqlite3.Connection) -> tuple[int, ...]:
    # Wpis remanentu to wewnętrzny dowód z numerem REMANENT-, a nowe rozliczenie zastępuje wszystkie czynne.
    rekordy: list[tuple[int]] = conn.execute(
        f"SELECT w.id FROM {sql_czynne('vat_wpis')} AS w "
        "WHERE w.rodzaj = 'wewnetrzny' AND w.dowod LIKE 'REMANENT-%' ORDER BY w.id"
    ).fetchall()
    return tuple(rekord[0] for rekord in rekordy)
