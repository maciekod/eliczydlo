"""Plik JPK_PKPIR (3) 1-0 z danych roku: budowa XML w kolejności schematu i walidacja przed zwrotem.

Każdy zwrócony plik przechodzi schemat `JPK_PKPiR(3).xsd`. Błąd schematu zgłasza się jako `kpir.jpk_schemat`,
bo taki plik nie może trafić do urzędu.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from xml.sax.saxutils import escape

import xmlschema

from eliczydlo.core.config import SCHEMATY_XSD_DOMYSLNE
from eliczydlo.core.xsd import WalidatorXSD
from eliczydlo.moduly.kpir.dane_jpk import DaneJpk, WierszJpk
from eliczydlo.moduly.rdzen.dane_firma import DanePodatnika
from eliczydlo.silnik.odmowa import Odmowa

PRZESTRZEN_NAZW = "http://jpk.mf.gov.pl/wzor/2024/10/30/10302/"
# Dzieci OsobaFizyczna pochodzą z typu w StrukturyDanych, więc schemat chce je w tej przestrzeni.
PRZESTRZEN_ETD = "http://crd.gov.pl/xml/schematy/dziedzinowe/mf/2022/01/05/eD/DefinicjeTypy/"
SCHEMAT = SCHEMATY_XSD_DOMYSLNE / "JPK_PKPiR(3).xsd"
GROSZ = Decimal("0.01")
KOMUNIKAT_SCHEMATU = "Plik nie spełnia struktury JPK_PKPIR"
CO_DALEJ_SCHEMATU = "Popraw wskazane dane."


def buduj_xml(d: DaneJpk, wytworzono: datetime) -> bytes:
    linie = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<JPK xmlns="{PRZESTRZEN_NAZW}" xmlns:etd="{PRZESTRZEN_ETD}">',
        "<Naglowek>",
        '<KodFormularza kodSystemowy="JPK_PKPIR (3)" wersjaSchemy="1-0">JPK_PKPIR</KodFormularza>',
        "<WariantFormularza>3</WariantFormularza>",
        _el("CelZlozenia", d.cel.value),
        _el("DataWytworzeniaJPK", _czas_utc(wytworzono)),
        _el("DataOd", d.od.isoformat()),
        _el("DataDo", d.do.isoformat()),
        _el("KodUrzedu", d.kod_urzedu),
        "</Naglowek>",
        '<Podmiot1 rola="Podatnik">',
        *_identyfikacja(d.podatnik),
    ]
    # Znacznik podaje się tylko przy metodzie kasowej. Brak odpowiedzi odmawia już zbieranie danych, więc tu go nie ma.
    if d.kasowy_pit:
        linie.append(_el("Kasowy_PIT", "1"))
    linie += [
        "</Podmiot1>",
        "<PKPIRInfo>",
        _el("P_1", _kwota(d.spis_poczatkowy)),
        _el("P_2", _kwota(d.spis_koncowy)),
        _el("P_3", _kwota(d.koszty)),
        _el("P_4", _kwota(d.dochod)),
        "</PKPIRInfo>",
    ]
    for spis in d.spisy_w_roku:
        linie += [
            "<PKPIRSpis>",
            _el("P_5A", spis.dzien.isoformat()),
            _el("P_5B", _kwota(spis.wartosc)),
            "</PKPIRSpis>",
        ]
    for wiersz in d.wiersze:
        linie += _wiersz(wiersz)
    linie += [
        "<PKPIRCtrl>",
        _el("LiczbaWierszy", str(len(d.wiersze))),
        _el("SumaPrzychodow", _kwota(d.suma_przychodow)),
        "</PKPIRCtrl>",
        "</JPK>",
    ]
    xml = ("\n".join(linie) + "\n").encode("utf-8")
    _sprawdz_schemat(xml)
    return xml


def _identyfikacja(podatnik: DanePodatnika) -> list[str]:
    if not podatnik.osoba_fizyczna:
        return ["<OsobaNiefizyczna>", _el("NIP", podatnik.nip), _el("PelnaNazwa", podatnik.nazwa), "</OsobaNiefizyczna>"]
    if podatnik.imie is None or podatnik.nazwisko is None or podatnik.data_urodzenia is None:
        raise Odmowa(
            "kpir.jpk_schemat",
            f"{KOMUNIKAT_SCHEMATU}: brakuje imienia, nazwiska albo daty urodzenia podatnika.",
            CO_DALEJ_SCHEMATU,
        )
    return [
        "<OsobaFizyczna>",
        _el("etd:NIP", podatnik.nip),
        _el("etd:ImiePierwsze", podatnik.imie),
        _el("etd:Nazwisko", podatnik.nazwisko),
        _el("etd:DataUrodzenia", podatnik.data_urodzenia.isoformat()),
        "</OsobaFizyczna>",
    ]


def _wiersz(w: WierszJpk) -> list[str]:
    # Kolumny 16A i 16B idą razem w jednej grupie schematu, więc połowa pary to błąd danych.
    if (w.opis_br is None) != (w.k16b is None):
        raise Odmowa(
            "kpir.jpk_schemat",
            f"{KOMUNIKAT_SCHEMATU}: pozycja {w.lp} ma tylko jedną z kolumn 16A i 16B.",
            CO_DALEJ_SCHEMATU,
        )
    linie = ["<PKPIRWiersz>", _el("K_1", str(w.lp)), _el("K_2", w.data.isoformat()), _el("K_3A", w.nr_dowodu)]
    if w.nr_ksef is not None:
        linie.append(_el("K_3B", w.nr_ksef))
    if w.kod_kraju is not None and w.nr_id is not None:
        linie += [_el("K_4A", w.kod_kraju), _el("K_4B", w.nr_id)]
    linie += [_el("K_5A", w.nazwa), _el("K_5B", w.adres), _el("K_6", w.opis)]
    kolumny: tuple[tuple[str, Decimal | None], ...] = (
        ("K_7", w.k7),
        ("K_8", w.k8),
        ("K_9", w.k9),
        ("K_10", w.k10),
        ("K_11", w.k11),
        ("K_12", w.k12),
        ("K_13", w.k13),
        ("K_14", w.k14),
        ("K_15", w.k15),
    )
    for znacznik, kwota in kolumny:
        if kwota is not None:
            linie.append(_el(znacznik, _kwota(kwota)))
    if w.opis_br is not None and w.k16b is not None:
        linie += [_el("K_16A", w.opis_br), _el("K_16B", _kwota(w.k16b))]
    if w.uwagi is not None:
        linie.append(_el("K_17", w.uwagi))
    linie.append("</PKPIRWiersz>")
    return linie


def _el(nazwa: str, tekst: str) -> str:
    return f"<{nazwa}>{escape(tekst)}</{nazwa}>"


def _kwota(kwota: Decimal) -> str:
    return f"{kwota.quantize(GROSZ):f}"


def _czas_utc(teraz: datetime) -> str:
    return teraz.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S") + "Z"


@cache
def _walidator() -> WalidatorXSD:
    return WalidatorXSD(SCHEMAT)


def _sprawdz_schemat(xml: bytes) -> None:
    try:
        wynik = _walidator().waliduj(xml)
    except xmlschema.XMLSchemaException as blad:
        raise Odmowa("kpir.jpk_schemat", f"{KOMUNIKAT_SCHEMATU}: {blad}".splitlines()[0], CO_DALEJ_SCHEMATU) from blad
    if not wynik.ok:
        opis = wynik.bledy[0].splitlines()[0]
        raise Odmowa("kpir.jpk_schemat", f"{KOMUNIKAT_SCHEMATU}: {opis}", CO_DALEJ_SCHEMATU)
