"""Operacje prawa do zwolnienia przychodów: wynik i odmowa każdej operacji na bazie w pamięci.

Oczekiwane wartości są przepisane z opisów operacji, a nie liczone funkcjami, które testujemy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from eliczydlo.moduly.pit.dane_zwolnienia import (
    CofnijTytul,
    Plec,
    PokazZwolnienieRoku,
    TytulZwolnienia,
    ZapiszPlatnikow,
    ZapiszPowrot,
    ZapiszRodzine,
    ZapiszSenior,
)
from eliczydlo.moduly.pit.operacje_zwolnienia import OPERACJE_PRAWA_ZWOLNIENIA, dostepnosc_zwolnienia
from eliczydlo.moduly.pit import usluga_zwolnienia as usluga
from eliczydlo.przepisy.zbior import wczytaj
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Przepisy
from eliczydlo.silnik.porty import Porty
from eliczydlo.silnik.slad import Obliczenie
from eliczydlo.silnik.wybor import Stan
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy

ROK = 2026
DZIEN = date(ROK, 12, 31)
Wykonaj = Callable[[Kontekst, object], Obliczenie]


@pytest.fixture(scope="module")
def przepisy() -> Przepisy:
    return wczytaj()


@pytest.fixture
def k(tmp_path: Path, przepisy: Przepisy) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "zwolnienie_operacje.sqlite")
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "INSERT INTO podmiot (id, nip, data_rozpoczecia, utworzono) VALUES (1, '1234567890', '2026-01-01', '')"
    )
    conn.commit()
    yield replace(kontekst_testowy(conn), przepisy=przepisy, porty=Porty.zabronione())
    conn.close()


@pytest.fixture(autouse=True)
def atrapy(monkeypatch: pytest.MonkeyPatch) -> None:
    # Bez przychodów z ksiąg i bez kwot PIT-11: operacje testuje się na zapisach, nie na cudzych modułach.
    def osoba(_k: Kontekst, wspolnik_id: str | None) -> int | None:
        return None if wspolnik_id is None else int(wspolnik_id)

    monkeypatch.setattr(usluga, "osoba_wspolnika", osoba)
    monkeypatch.setattr("eliczydlo.moduly.kpir.usluga.przychody_dni", lambda _k, _okres: ())


def _operacja(klucz: str) -> Wykonaj:
    for operacja in OPERACJE_PRAWA_ZWOLNIENIA:
        if operacja.klucz == klucz:
            return cast("Wykonaj", operacja.wykonaj)
    raise KeyError(klucz)


def _firma_zoo(k: Kontekst) -> Kontekst:
    cechy = Cechy(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY)
    return replace(k, firma=Firma(id="zoo", nazwa="Spółka", okresy=(OkresCech(Okno(date(ROK, 1, 1), None), cechy),)))


def _prawo(obliczenie: Obliczenie) -> bool:
    return obliczenie.ustalenie("prawo").wartosc is True


# Każdy zapis zwraca stan prawa, a odczyt zwraca kwoty roku. Zapis przy pustym płatniku nie wymaga kwot roku.
def test_powrot_zapis_daje_prawo(k: Kontekst) -> None:
    wynik = _operacja("pit.zwolnienie_powrot")(k, ZapiszPowrot(ROK, ROK - 1, False, True, None))
    assert _prawo(wynik) is True


def test_powrot_bez_warunkow_zapis_daje_brak_prawa(k: Kontekst) -> None:
    wynik = _operacja("pit.zwolnienie_powrot")(k, ZapiszPowrot(ROK, ROK - 1, False, False, None))
    assert _prawo(wynik) is False


def test_rodzina_zapis_daje_prawo(k: Kontekst) -> None:
    assert _prawo(_operacja("pit.zwolnienie_rodzina")(k, ZapiszRodzine(ROK, 4, None))) is True


def test_rodzina_z_trzema_dziecmi_nie_daje_prawa(k: Kontekst) -> None:
    assert _prawo(_operacja("pit.zwolnienie_rodzina")(k, ZapiszRodzine(ROK, 3, None))) is False


def test_senior_zapis_daje_prawo(k: Kontekst) -> None:
    wynik = _operacja("pit.zwolnienie_senior")(
        k, ZapiszSenior(ROK, Plec.KOBIETA, date(1966, 6, 15), True, False, None)
    )
    assert _prawo(wynik) is True


def test_senior_pobierajacy_emeryture_odmawia_prawa(k: Kontekst) -> None:
    wynik = _operacja("pit.zwolnienie_senior")(
        k, ZapiszSenior(ROK, Plec.KOBIETA, date(1966, 6, 15), True, True, None)
    )
    assert _prawo(wynik) is False


def test_platnicy_zapis_zwraca_stan(k: Kontekst) -> None:
    wynik = _operacja("pit.zwolnienie_platnicy")(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    assert wynik.ustalenie("prawo").wartosc is False


def test_platnicy_ponad_limit_odmawia(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        _operacja("pit.zwolnienie_platnicy")(k, ZapiszPlatnikow(ROK, Decimal("85529"), None))
    assert blad.value.kod == "pit.zwolnienie_u_platnikow_ponad_limit"


def test_cofnij_zapisany_tytul(k: Kontekst) -> None:
    _operacja("pit.zwolnienie_rodzina")(k, ZapiszRodzine(ROK, 4, None))
    wynik = _operacja("pit.zwolnienie_cofnij")(k, CofnijTytul(ROK, TytulZwolnienia.RODZINA, "Pomyłka.", None))
    assert _prawo(wynik) is False


def test_cofnij_nieistniejacy_tytul_odmawia(k: Kontekst) -> None:
    with pytest.raises(Odmowa) as blad:
        _operacja("pit.zwolnienie_cofnij")(k, CofnijTytul(ROK, TytulZwolnienia.POWROT, "Brak tytułu.", None))
    assert blad.value.kod == "pit.zwolnienie_brak_tytulu"


def test_odczyt_pokazuje_limit(k: Kontekst) -> None:
    _operacja("pit.zwolnienie_rodzina")(k, ZapiszRodzine(ROK, 4, None))
    _operacja("pit.zwolnienie_platnicy")(k, ZapiszPlatnikow(ROK, Decimal(0), None))
    wynik = _operacja("pit.zwolnienie")(k, PokazZwolnienieRoku(ROK, None))
    assert wynik.kwota("limit_pozostaly").wartosc == Decimal("85528")


@pytest.mark.parametrize(
    "klucz",
    [
        "pit.zwolnienie_powrot",
        "pit.zwolnienie_rodzina",
        "pit.zwolnienie_senior",
        "pit.zwolnienie_platnicy",
        "pit.zwolnienie_cofnij",
        "pit.zwolnienie",
    ],
)
def test_spolka_z_oo_dostaje_odmowe_bez_osoby(k: Kontekst, klucz: str) -> None:
    # Spółka z o.o. płaci CIT, więc zwolnienie z pkt 152 do 154 jej nie dotyczy. Odmowa idzie z reguły.
    k = _firma_zoo(k)
    polecenia: dict[str, object] = {
        "pit.zwolnienie_powrot": ZapiszPowrot(ROK, ROK - 1, False, True, None),
        "pit.zwolnienie_rodzina": ZapiszRodzine(ROK, 4, None),
        "pit.zwolnienie_senior": ZapiszSenior(ROK, Plec.KOBIETA, date(1966, 6, 15), True, False, None),
        "pit.zwolnienie_platnicy": ZapiszPlatnikow(ROK, Decimal(0), None),
        "pit.zwolnienie_cofnij": CofnijTytul(ROK, TytulZwolnienia.RODZINA, "Pomyłka.", None),
        "pit.zwolnienie": PokazZwolnienieRoku(ROK, None),
    }
    with pytest.raises(Odmowa) as blad:
        _operacja(klucz)(k, polecenia[klucz])
    assert blad.value.kod == "pit.podatnik_nie_osoba"


def test_dostepnosc_liczy_na_skali_i_nie_dotyczy_spolki_zoo(k: Kontekst) -> None:
    assert dostepnosc_zwolnienia(k, DZIEN).stan is Stan.LICZY
    assert dostepnosc_zwolnienia(_firma_zoo(k), DZIEN).stan is Stan.NIE_DOTYCZY
