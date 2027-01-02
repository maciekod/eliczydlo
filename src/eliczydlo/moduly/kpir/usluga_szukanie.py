"""Szukanie wpisu KPiR, do którego przypina się dokument. SQL czyta `baza_szukanie`, a kolejność liczy się tutaj."""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.kpir import baza_szukanie
from eliczydlo.moduly.rdzen.dane_dokumenty import CelDokumentu, SzukajWpisu, TrafienieWpisu, klucz_wyszukiwania
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy


def wpisy_do_dokumentu(k: Kontekst, p: SzukajWpisu) -> tuple[TrafienieWpisu, ...]:
    """Wpisy KPiR do wskazania, najbliższe kryteriom pierwsze, obcięte do `p.limit`."""
    _sprawdz_cel(p.cel)
    trafienia = sorted((_trafienie(w) for w in baza_szukanie.czynne(k.conn)), key=lambda t: klucz_wyszukiwania(p, t))
    return tuple(trafienia[: p.limit])


def wpis_dokumentu(k: Kontekst, cel: CelDokumentu, wiersz_id: int) -> TrafienieWpisu | None:
    """Ten sam wpis co w wyszukiwaniu. Brak wpisu i wpis zniesiony stornem to `None`."""
    _sprawdz_cel(cel)
    wiersz = baza_szukanie.czynny(k.conn, wiersz_id)
    return None if wiersz is None else _trafienie(wiersz)


def _sprawdz_cel(cel: CelDokumentu) -> None:
    if cel is not CelDokumentu.KPIR_WPIS:
        raise ValueError(f"Wpis typu {cel.value} czyta inny krok: błąd programu.")


def _trafienie(w: baza_szukanie.WierszWpisu) -> TrafienieWpisu:
    wpis_id, numer_dowodu, numer_ksef, opis, data_ujecia, suma_gr = w
    return TrafienieWpisu(
        cel=CelDokumentu.KPIR_WPIS,
        wiersz_id=wpis_id,
        # Numer dowodu, a gdy go nie ma, numer KSeF.
        numer=numer_dowodu or numer_ksef or "",
        opis=opis,
        dzien=date.fromisoformat(data_ujecia),
        # Kolumny KPiR mają znak, a wpis do wskazania ma kwotę bez znaku.
        kwota=abs(z_groszy(suma_gr)),
        zaksiegowany=True,
    )
