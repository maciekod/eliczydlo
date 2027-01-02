"""Tabele odczytów podatkowych: obroty kont wynikowych i VAT z przychodów w okresie.

Reguł i odmów tu nie ma. Każde zapytanie wykonuje się raz na wywołanie.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from eliczydlo.moduly.ksiegi.dane_konto import TypSalda

# Obroty w groszach po numerze konta i typie salda. Dekret roboczy się nie liczy. Storno ma kwotę ujemną
# przy tej samej stronie, więc wchodzi do sumy bez osobnej gałęzi.
_OBROTY_WYNIKOWYCH = (
    "SELECT kt.numer, kt.typ_salda, "
    "COALESCE(SUM(CASE WHEN z.strona = 'MA' THEN z.kwota_gr ELSE 0 END), 0), "
    "COALESCE(SUM(CASE WHEN z.strona = 'WN' THEN z.kwota_gr ELSE 0 END), 0) "
    "FROM zapis AS z "
    "JOIN dekret AS d ON d.id = z.dekret_id "
    "JOIN konto AS kt ON kt.id = z.konto_id "
    "WHERE kt.rodzaj = 'WYNIKOWE' AND d.zatwierdzono IS NOT NULL "
    "AND d.data_ujecia >= ? AND d.data_ujecia <= ? "
    "AND d.zrodlo <> 'PRZENIESIENIE_WYNIKU' "
    "GROUP BY kt.numer, kt.typ_salda ORDER BY kt.numer"
)

# VAT 221 z dekretów, które mają zapis na koncie wynikowym, oraz z wpłat zaliczek sprzedaży razem z ich stornami.
# Zaliczka nie ma przychodu na koncie wynikowym, więc bez tej gałęzi jej VAT by zginął w roku zaliczki.
_VAT_Z_PRZYCHODOW = (
    "SELECT z.strona, COALESCE(SUM(z.kwota_gr), 0) "
    "FROM zapis AS z "
    "JOIN dekret AS d ON d.id = z.dekret_id "
    "JOIN konto AS kt ON kt.id = z.konto_id "
    "WHERE d.zatwierdzono IS NOT NULL AND d.data_ujecia >= ? AND d.data_ujecia <= ? "
    "AND d.zrodlo <> 'PRZENIESIENIE_WYNIKU' "
    "AND (kt.numer = '221' OR kt.numer LIKE '221.%') "
    "AND (EXISTS (SELECT 1 FROM zapis AS w JOIN konto AS kw ON kw.id = w.konto_id "
    "WHERE w.dekret_id = d.id AND kw.rodzaj = 'WYNIKOWE') "
    "OR d.id IN (SELECT dp.dekret_id FROM dekret_pomocniczy_faktury AS dp WHERE dp.rola = 'wplata_zaliczki') "
    "OR d.id IN (SELECT s.id FROM dekret AS s WHERE s.rodzaj_zapisu = 'storno' "
    "AND s.koryguje_id IN (SELECT dp.dekret_id FROM dekret_pomocniczy_faktury AS dp "
    "WHERE dp.rola = 'wplata_zaliczki'))) "
    "GROUP BY z.strona"
)


@dataclass(frozen=True, slots=True)
class ObrotKonta:
    numer: str
    typ_salda: TypSalda
    ma_gr: int
    wn_gr: int


def obroty_wynikowych(conn: sqlite3.Connection, od: date, do: date) -> tuple[ObrotKonta, ...]:
    wiersze: list[tuple[str, str, int, int]] = conn.execute(
        _OBROTY_WYNIKOWYCH, (od.isoformat(), do.isoformat())
    ).fetchall()
    return tuple(
        ObrotKonta(numer=numer, typ_salda=TypSalda[typ], ma_gr=ma, wn_gr=wn)
        for numer, typ, ma, wn in wiersze
    )


def vat_z_przychodow(conn: sqlite3.Connection, od: date, do: date) -> dict[str, int]:
    """Sumy w groszach po stronie (`WN` albo `MA`) dla VAT z przychodów w okresie."""
    wiersze: list[tuple[str, int]] = conn.execute(_VAT_Z_PRZYCHODOW, (od.isoformat(), do.isoformat())).fetchall()
    return dict(wiersze)
