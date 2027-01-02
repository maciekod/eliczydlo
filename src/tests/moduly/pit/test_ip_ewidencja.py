"""Ewidencja IP Box na bazie SQLite: prawa, zapisy, storna, wskaźnik nexus, formy firmy i uwagi wobec ksiąg.

Oczekiwane wartości są przepisane z przykładów W1-W13, a nie liczone usługą. Dane są fikcyjne.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eliczydlo.moduly.pit import usluga_prawa_ip as usluga
from eliczydlo.moduly.pit.dane_ipbox import (
    DodajPrawo,
    DodajZapisIp,
    PokazEwidencjeIp,
    PowodUtraty,
    RodzajPrawa,
    RodzajZapisuIp,
    StornujZapisIp,
    TytulPrawa,
    Ujecie,
    ZakonczPrawo,
    ZrodloIp,
)
from eliczydlo.moduly.pit.dane_ulgi import OknoUdzialu
from eliczydlo.moduly.pit.operacje_ipbox import _zakoncz_prawo
from eliczydlo.silnik.firma import Cechy, Firma, Forma, Ksiega, OkresCech, Opodatkowanie, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from tests.atrapy.kontekst import baza_testowa, kontekst_testowy


@pytest.fixture
def k(tmp_path: Path) -> Iterator[Kontekst]:
    conn = baza_testowa(tmp_path / "ip.sqlite")
    yield _z_firma(kontekst_testowy(conn), Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.CZYNNY)
    conn.close()


def _z_firma(k: Kontekst, forma: Forma, ksiega: Ksiega, opodatkowanie: Opodatkowanie, vat: StatusVat) -> Kontekst:
    cechy = Cechy(forma=forma, ksiega=ksiega, opodatkowanie=opodatkowanie, vat=vat)
    firma = Firma(
        id="firma-testowa",
        nazwa="Firma testowa",
        okresy=(OkresCech(okno=Okno(od=date(2026, 1, 1), do=None), cechy=cechy),),
    )
    return replace(k, firma=firma)


def _prawo(
    k: Kontekst,
    *,
    tytul: TytulPrawa = TytulPrawa.PRAWO,
    rodzaj: RodzajPrawa = RodzajPrawa.PROGRAM,
    ujecie: Ujecie = Ujecie.PRAWO,
    br: bool = True,
    poczatek: date = date(2026, 1, 1),
) -> int:
    return usluga.dodaj_prawo(
        k,
        DodajPrawo(
            nazwa="Program własny",
            rodzaj=rodzaj,
            tytul=tytul,
            ujecie=ujecie,
            wytworzone_w_br=br,
            dzien_poczatku=poczatek,
        ),
    )


def _zapis(
    k: Kontekst,
    prawo_id: int,
    *,
    rodzaj: RodzajZapisuIp = RodzajZapisuIp.KOSZT,
    zrodlo: ZrodloIp | None = None,
    kwota: str = "400",
    data: date = date(2026, 3, 1),
    bezposredni: bool | None = None,
) -> int:
    return usluga.dodaj_zapis(
        k,
        DodajZapisIp(
            prawo_id=prawo_id,
            data=data,
            rodzaj=rodzaj,
            zrodlo=zrodlo,
            kwota=Decimal(kwota),
            opis="Zapis testowy",
            bezposredni=bezposredni,
        ),
    )


def _rok(k: Kontekst, rok: int = 2026) -> tuple[Decimal, Decimal, Decimal]:
    wiersz = usluga.ewidencja_ip(k, PokazEwidencjeIp(rok)).wiersze[0]
    return wiersz.przychod, wiersz.koszt, wiersz.dochod


def _kod(blad: pytest.ExceptionInfo[Odmowa]) -> str:
    return blad.value.kod


# W1: przychód 1 000 z licencji i koszt 400 dają dochód 600.
def test_w1_dochod_przychod_minus_koszt(k: Kontekst) -> None:
    pid = _prawo(k)
    _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="1000")
    _zapis(k, pid, kwota="400")
    assert _rok(k)[2] == Decimal("600")


# W2: storno przychodu z W1 i nowy przychód 900 dają dochód 500.
def test_w2_storno_przychodu_zmienia_dochod(k: Kontekst) -> None:
    pid = _prawo(k)
    przychod = _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="1000")
    _zapis(k, pid, kwota="400")
    usluga.storno_zapisu(k, StornujZapisIp(zapis_id=przychod, powod="Pomyłka w kwocie"))
    _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="900")
    assert _rok(k)[2] == Decimal("500")


# W3: nexus A z 2026 r. i 2027 r. Wskaźnik liczy się narastająco do końca roku.
def test_w3_nexus_narastajaco_do_konca_roku(k: Kontekst) -> None:
    pid = _prawo(k)
    _zapis(k, pid, rodzaj=RodzajZapisuIp.NEXUS_A, kwota="100", data=date(2026, 5, 1), bezposredni=True)
    _zapis(k, pid, rodzaj=RodzajZapisuIp.NEXUS_A, kwota="20", data=date(2027, 2, 1), bezposredni=True)
    okno = (OknoUdzialu(Okno(date(2027, 1, 1), date(2027, 12, 31)), 1, 1),)
    assert usluga.kwoty_prawa(k, pid, 2027, okno).nexus_a == Decimal("120")
    okno_2026 = (OknoUdzialu(Okno(date(2026, 1, 1), date(2026, 12, 31)), 1, 1),)
    assert usluga.kwoty_prawa(k, pid, 2026, okno_2026).nexus_a == Decimal("100")


# W4: prawo bez własnych prac B+R i licencja wyłączna bez B+R są odmową z tym samym kodem.
@pytest.mark.parametrize("tytul", [TytulPrawa.PRAWO, TytulPrawa.LICENCJA_WYLACZNA], ids=["prawo", "licencja"])
def test_w4_bez_wlasnych_br_odmowa(k: Kontekst, tytul: TytulPrawa) -> None:
    with pytest.raises(Odmowa) as blad:
        _prawo(k, tytul=tytul, br=False)
    assert _kod(blad) == "pit.ip_prawo_bez_br"


# W5: koszt nexus bez oznaczenia bezpośredniego odmawia, także przy None.
@pytest.mark.parametrize("bezposredni", [False, None], ids=["false", "none"])
def test_w5_koszt_posredni_odmowa(k: Kontekst, bezposredni: bool | None) -> None:
    pid = _prawo(k)
    with pytest.raises(Odmowa) as blad:
        _zapis(k, pid, rodzaj=RodzajZapisuIp.NEXUS_B, bezposredni=bezposredni)
    assert _kod(blad) == "pit.ip_koszt_posredni"


# W6: przychód bez źródła odmawia.
def test_w6_przychod_bez_zrodla(k: Kontekst) -> None:
    pid = _prawo(k)
    with pytest.raises(Odmowa) as blad:
        _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=None, kwota="1000")
    assert _kod(blad) == "pit.ip_brak_zrodla"


# W7: przychód z datą przed początkiem prawa odmawia, w dniu początku przechodzi.
def test_w7_przychod_przed_poczatkiem_prawa(k: Kontekst) -> None:
    pid = _prawo(k, tytul=TytulPrawa.EKSPEKTATYWA, poczatek=date(2026, 3, 10))
    with pytest.raises(Odmowa) as blad:
        _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="100", data=date(2026, 3, 9))
    assert _kod(blad) == "pit.ip_przed_poczatkiem"
    _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="100", data=date(2026, 3, 10))


# W8: odmowa dla uzyskanego patentu nie zamyka prawa.
def test_w8_odmowa_dla_uzyskanego_prawa(k: Kontekst) -> None:
    pid = _prawo(k, tytul=TytulPrawa.PRAWO, rodzaj=RodzajPrawa.PATENT)
    with pytest.raises(Odmowa) as blad:
        usluga.zakoncz_prawo(k, ZakonczPrawo(prawo_id=pid, dzien=date(2026, 6, 1), powod=PowodUtraty.ODMOWA))
    assert _kod(blad) == "pit.ip_bez_zwiazku"


# W9: każdy rodzaj prawa, tytuł, ujęcie, rodzaj zapisu i źródło, a także zakończenie z każdego powodu.
def test_w9_wszystkie_rodzaje_zapisuja_sie(k: Kontekst) -> None:
    for rodzaj in RodzajPrawa:
        _prawo(k, rodzaj=rodzaj)
    for ujecie in Ujecie:
        _prawo(k, ujecie=ujecie)
    zgloszone = [_prawo(k, tytul=TytulPrawa.EKSPEKTATYWA, poczatek=date(2026, 1, 1)) for _ in PowodUtraty]
    for tytul in TytulPrawa:
        _prawo(k, tytul=tytul)
    pid = zgloszone[0]
    _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="10")
    for zrodlo in ZrodloIp:
        _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=zrodlo, kwota="1")
    for rodzaj in (RodzajZapisuIp.KOSZT, RodzajZapisuIp.NEXUS_A, RodzajZapisuIp.NEXUS_B, RodzajZapisuIp.NEXUS_C, RodzajZapisuIp.NEXUS_D):
        _zapis(k, pid, rodzaj=rodzaj, bezposredni=True if rodzaj is not RodzajZapisuIp.KOSZT else None)
    for prawo_id, powod in zip(zgloszone, PowodUtraty, strict=True):
        usluga.zakoncz_prawo(k, ZakonczPrawo(prawo_id=prawo_id, dzien=date(2026, 6, 1), powod=powod))
    assert len(usluga.prawa_ip(k)) == len(RodzajPrawa) + len(Ujecie) + len(zgloszone) + len(TytulPrawa) - 3


# W10a: księgi rachunkowe bez założonych kont. Program pokazuje uwagę o braku kont.
def test_w10a_ksiegi_bez_kont_uwaga(k: Kontekst) -> None:
    kk = _z_firma(k, Forma.JDG, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.LINIOWY, StatusVat.CZYNNY)
    _prawo(kk)
    _zapis(kk, _prawo(kk), rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="1000")
    uwagi = usluga.ewidencja_ip(kk, PokazEwidencjeIp(2026)).uwagi
    assert len(uwagi) == 2
    assert all("nie ma kont w księgach" in uwaga for uwaga in uwagi)


# W11: KPiR bez porównania i bez uwagi.
def test_w11_kpir_bez_uwag(k: Kontekst) -> None:
    pid = _prawo(k)
    _zapis(k, pid, rodzaj=RodzajZapisuIp.PRZYCHOD, zrodlo=ZrodloIp.LICENCJA, kwota="1000")
    assert usluga.ewidencja_ip(k, PokazEwidencjeIp(2026)).uwagi == ()


# W12: dodanie prawa w formach, których IP Box nie obsługuje, odmawia z kodem formy; spółka cywilna z KPiR przechodzi.
@pytest.mark.parametrize(
    ("forma", "ksiega", "opodatkowanie", "vat", "kod"),
    [
        pytest.param(Forma.JDG, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT, StatusVat.ZWOLNIONY,
                     "pit.ip_box_ryczalt", id="jdg-ryczalt"),
        pytest.param(Forma.SPOLKA_CYWILNA, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.U_WSPOLNIKOW, StatusVat.CZYNNY,
                     "pit.ip_box_ryczalt", id="spolka-cywilna-ryczalt"),
        pytest.param(Forma.SPOLKA_ZOO, Ksiega.KSIEGI_RACHUNKOWE, Opodatkowanie.CIT, StatusVat.CZYNNY,
                     "pit.ip_box_spolka", id="spolka-zoo"),
    ],
)
def test_w12_forma_odmowa(k: Kontekst, forma: Forma, ksiega: Ksiega, opodatkowanie: Opodatkowanie,
                          vat: StatusVat, kod: str) -> None:
    kk = _z_firma(k, forma, ksiega, opodatkowanie, vat)
    with pytest.raises(Odmowa) as blad:
        _prawo(kk)
    assert _kod(blad) == kod


def test_w12_spolka_cywilna_z_kpir_przechodzi(k: Kontekst) -> None:
    kk = _z_firma(k, Forma.SPOLKA_CYWILNA, Ksiega.KPIR, Opodatkowanie.U_WSPOLNIKOW, StatusVat.CZYNNY)
    assert _prawo(kk) > 0


# W13: zakończenie zgłoszonego prawa po przejściu na ryczałt przechodzi, a zdanie mówi o rozliczeniu z doradcą.
def test_w13_zakonczenie_na_ryczalcie_zdanie(k: Kontekst) -> None:
    kk = _z_firma(k, Forma.JDG, Ksiega.KPIR, Opodatkowanie.SKALA, StatusVat.CZYNNY)
    pid = _prawo(kk, tytul=TytulPrawa.EKSPEKTATYWA)
    kr = _z_firma(k, Forma.JDG, Ksiega.EWIDENCJA_RYCZALTU, Opodatkowanie.RYCZALT, StatusVat.ZWOLNIONY)
    wynik = _zakoncz_prawo(kr, ZakonczPrawo(prawo_id=pid, dzien=date(2026, 12, 31), powod=PowodUtraty.WYCOFANIE))
    assert "Podatek 5 % z wcześniejszych lat trzeba rozliczyć z doradcą." in wynik.zdanie


def test_zakonczenie_dwa_razy_odmowa(k: Kontekst) -> None:
    pid = _prawo(k, tytul=TytulPrawa.EKSPEKTATYWA)
    usluga.zakoncz_prawo(k, ZakonczPrawo(prawo_id=pid, dzien=date(2026, 6, 1), powod=PowodUtraty.WYCOFANIE))
    with pytest.raises(Odmowa) as blad:
        usluga.zakoncz_prawo(k, ZakonczPrawo(prawo_id=pid, dzien=date(2026, 7, 1), powod=PowodUtraty.WYCOFANIE))
    assert _kod(blad) == "pit.ip_prawo_zakonczone"


def test_kwota_zero_odmowa(k: Kontekst) -> None:
    pid = _prawo(k)
    with pytest.raises(Odmowa) as blad:
        _zapis(k, pid, kwota="0")
    assert _kod(blad) == "pit.ip_kwota_niedodatnia"
