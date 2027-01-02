"""Operacja zwolnienia lekarskiego jednym zapisem: płaski formularz i zapis przez usługę. Bez reguł i SQL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Never

from eliczydlo.moduly.place.dane_choroba import PolecenieChoroby
from eliczydlo.moduly.place.dane_nieobecnosci import PrzyczynaChoroby
from eliczydlo.moduly.place.dane_platnik import DaneWyplacajacego, Wyplacajacy
from eliczydlo.moduly.place.dane_podstawa_zasilku import UzupelnieniePodstawy
from eliczydlo.moduly.place.dane_zwolnienie import PodgladZwolnienia, WynikZwolnienia, ZapiszZwolnienie
from eliczydlo.moduly.place.usluga_zwolnienie import podglad_zapisz_zwolnienie, zapisz_zwolnienie
from eliczydlo.operacje.deklaracja import KolumnaWyniku, KrokPotwierdzenia, Operacja, PoleWejscia, Skutek, WynikKarta
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.okres import Okres


@dataclass(frozen=True, slots=True)
class FormaZwolnienia:
    umowa_id: int
    od: date
    do: date
    przyczyna: PrzyczynaChoroby
    bez_wyczekiwania: bool
    zasilek_trwa_z_poprzedniego_roku: bool | None
    dni_okresu_zasilkowego: int
    dni_bez_prawa: int
    stawka_zakladowa: Decimal | None
    wynagrodzenie_pelnego_miesiaca: Decimal | None
    minimalne_ma_zastosowanie: bool | None
    po_ustaniu: bool
    zus_od_poprzedniego_roku: bool
    liczba_ubezpieczonych: int | None
    godziny_przepracowane: Decimal
    godziny_wymiaru: Decimal
    dni_przepracowane: int
    dni_wymiaru: int
    lista_id: int | None
    data_wyplaty: date | None


def _polecenie(f: FormaZwolnienia) -> ZapiszZwolnienie:
    # Formularz nie ma list płac, więc podstawę daje wpisane wynagrodzenie za pełny miesiąc.
    choroba = PolecenieChoroby(
        umowa_id=f.umowa_id,
        okres=Okres(f.od, f.do),
        przyczyna=f.przyczyna,
        bez_wyczekiwania=f.bez_wyczekiwania,
        zasilek_trwa_z_poprzedniego_roku=f.zasilek_trwa_z_poprzedniego_roku,
        dni_okresu_zasilkowego=f.dni_okresu_zasilkowego,
        dni_bez_prawa=f.dni_bez_prawa,
        stawka_zakladowa=f.stawka_zakladowa,
        podstawa=UzupelnieniePodstawy(
            miesiace=(),
            wynagrodzenie_pelnego_miesiaca=f.wynagrodzenie_pelnego_miesiaca,
            kwartalne=None,
            roczne=None,
            minimalne_ma_zastosowanie=f.minimalne_ma_zastosowanie,
        ),
    )
    wyplacajacy = DaneWyplacajacego(
        po_ustaniu=f.po_ustaniu,
        zus_od_poprzedniego_roku=f.zus_od_poprzedniego_roku,
        liczba_ubezpieczonych=f.liczba_ubezpieczonych,
    )
    return ZapiszZwolnienie(
        choroba=choroba,
        wyplacajacy=wyplacajacy,
        godziny_przepracowane=f.godziny_przepracowane,
        godziny_wymiaru=f.godziny_wymiaru,
        dni_przepracowane=f.dni_przepracowane,
        dni_wymiaru=f.dni_wymiaru,
        lista_id=f.lista_id,
        data_wyplaty=f.data_wyplaty,
    )


def _podglad(k: Kontekst, f: FormaZwolnienia) -> PodgladZwolnienia:
    return podglad_zapisz_zwolnienie(k, _polecenie(f))


def _zapisz(k: Kontekst, f: FormaZwolnienia) -> WynikZwolnienia:
    return zapisz_zwolnienie(k, _polecenie(f))


def _zdanie_zapisu(w: WynikZwolnienia) -> str:
    return f"Zapisano zwolnienie na liście nr {w.lista_id}."


def _pytanie_zapisu(p: PodgladZwolnienia) -> str:
    if p.nowa_lista:
        return f"Założyć nową listę z wypłatą {p.data_wyplaty:%d.%m.%Y}?"
    return f"Wpisać zwolnienie na listę nr {p.lista_id} z wypłatą {p.data_wyplaty:%d.%m.%Y}?"


_NAZWY_PRZYCZYNY: tuple[tuple[PrzyczynaChoroby, str], ...] = tuple((r, r.name) for r in PrzyczynaChoroby)
_NAZWY_WYPLACAJACEGO: tuple[tuple[Wyplacajacy, str], ...] = (
    (Wyplacajacy.PLATNIK, "Płatnik składek"),
    (Wyplacajacy.ZUS, "ZUS"),
)

type OperacjaZwolnienia = Operacja[FormaZwolnienia, WynikZwolnienia, Never, PodgladZwolnienia]

OPERACJE_ZWOLNIENIA: tuple[OperacjaZwolnienia, ...] = (
    Operacja(
        klucz="place.zwolnienie_zapisz",
        nazwa="Zwolnienie lekarskie jednym zapisem",
        opis=(
            "Zapisuje zwolnienie za jeden miesiąc: zasiłek, wynagrodzenie z listy, ewidencję i nieobecność na liście. "
            "Nic nie wysyła."
        ),
        skutek=Skutek.ZAPIS,
        polecenie=FormaZwolnienia,
        wykonaj=_zapisz,
        pola=(
            PoleWejscia(nazwa="umowa_id", etykieta="Numer umowy"),
            PoleWejscia(nazwa="od", etykieta="Pierwszy dzień zwolnienia"),
            PoleWejscia(nazwa="do", etykieta="Ostatni dzień zwolnienia"),
            PoleWejscia(nazwa="przyczyna", etykieta="Przyczyna niezdolności", nazwy=_NAZWY_PRZYCZYNY),
            PoleWejscia(nazwa="bez_wyczekiwania", etykieta="Bez wyczekiwania"),
            PoleWejscia(
                nazwa="zasilek_trwa_z_poprzedniego_roku",
                etykieta="Zasiłek trwa z poprzedniego roku",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="dni_okresu_zasilkowego", etykieta="Dni wykorzystanego okresu zasiłkowego"),
            PoleWejscia(nazwa="dni_bez_prawa", etykieta="Dni bez prawa do zasiłku"),
            PoleWejscia(nazwa="stawka_zakladowa", etykieta="Stawka z przepisów zakładowych", nieobowiazkowe=True),
            PoleWejscia(
                nazwa="wynagrodzenie_pelnego_miesiaca",
                etykieta="Wynagrodzenie za pełny miesiąc",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="minimalne_ma_zastosowanie", etykieta="Minimalne wynagrodzenie ma zastosowanie", nieobowiazkowe=True),
            PoleWejscia(nazwa="po_ustaniu", etykieta="Zasiłek po ustaniu tytułu ubezpieczenia"),
            PoleWejscia(nazwa="zus_od_poprzedniego_roku", etykieta="ZUS wypłaca zasiłek trwający z poprzedniego roku"),
            PoleWejscia(
                nazwa="liczba_ubezpieczonych",
                etykieta="Liczba ubezpieczonych, puste znaczy policz",
                nieobowiazkowe=True,
            ),
            PoleWejscia(nazwa="godziny_przepracowane", etykieta="Godziny przepracowane w miesiącu"),
            PoleWejscia(nazwa="godziny_wymiaru", etykieta="Godziny wymiaru w miesiącu"),
            PoleWejscia(nazwa="dni_przepracowane", etykieta="Dni przepracowane w miesiącu"),
            PoleWejscia(nazwa="dni_wymiaru", etykieta="Dni wymiaru w miesiącu"),
            PoleWejscia(nazwa="lista_id", etykieta="Numer listy, puste znaczy wybierz sam", nieobowiazkowe=True),
            PoleWejscia(nazwa="data_wyplaty", etykieta="Dzień wypłaty, puste znaczy z listy", nieobowiazkowe=True),
        ),
        wynik=WynikKarta(zdanie=_zdanie_zapisu),
        potwierdzenie=KrokPotwierdzenia(
            podglad=_podglad,
            pytanie=_pytanie_zapisu,
            dane=(
                KolumnaWyniku(nazwa="lista_id", naglowek="Lista"),
                KolumnaWyniku(nazwa="data_wyplaty", naglowek="Dzień wypłaty"),
                KolumnaWyniku(nazwa="wynagrodzenie", naglowek="Wynagrodzenie chorobowe"),
                KolumnaWyniku(nazwa="zasilek", naglowek="Zasiłek na liście"),
                KolumnaWyniku(nazwa="wyplaca", naglowek="Kto wypłaca zasiłek", nazwy=_NAZWY_WYPLACAJACEGO),
            ),
            przycisk="Zapisz zwolnienie",
        ),
        cofniecie="Cofnij wpisy nieobecności tego zwolnienia i usuń osobę z roboczej listy.",
        ekran="/place/nieobecnosci",
    ),
)
