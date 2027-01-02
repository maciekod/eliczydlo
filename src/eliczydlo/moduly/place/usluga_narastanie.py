"""Stan osoby przed liczoną pozycją: składki, podstawy, koszty, dochód, składka zdrowotna i PPK.

Dane biorą się z zatwierdzonych list (bez łańcucha korekt liczonej listy) i z pozycji tej samej listy policzonych
wcześniej. Nic nie zapisuje.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import assert_never

from eliczydlo.moduly.place import baza_narastanie as baza
from eliczydlo.moduly.place.dane import RodzajPodatku
from eliczydlo.moduly.place.dane_lista import Skladnik
from eliczydlo.moduly.place.dane_narastanie import PozycjaStanu, StanOsoby
from eliczydlo.moduly.place.dane_przychod import KwotaSkladnika
from eliczydlo.moduly.place.dane_skladki import SkladkiMiesiaca
from eliczydlo.moduly.place.dane_umowa import RodzajUmowy
from eliczydlo.moduly.place.dane_zasilki_odczyt import GrupaZasilku, grupa_zasilku
from eliczydlo.moduly.place.usluga_umowy import umowa
from eliczydlo.moduly.place.usluga_zasilki_odczyt import zasilki_wyplacone
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres

# Symbol tytułu ubezpieczenia pracownika. Zlecenie z własnym pracodawcą liczy się razem z etatem.
_KOD_JAK_PRACOWNIK = "0110"

# Składniki, których brak jest normalny: składka, której ubezpieczenie nie obowiązuje, albo fundusz, którego
# stopy nie ma w roku. Brak wiersza znaczy wtedy zero. Pozostałe składniki (podstawy, dochód, koszty,
# zdrowotna) zawsze są w zapisanej pozycji, więc ich brak to brak kwoty z listy i odmowa.
_OPCJONALNE: frozenset[Skladnik] = frozenset(
    {
        Skladnik.EKWIWALENT,
        Skladnik.WYNAGRODZENIE_CHOROBOWE,
        Skladnik.NATURA,
        Skladnik.ZASILKI,
        Skladnik.PRZYCHOD_AUTORSKI,
        Skladnik.PPK_PRZYCHOD,
        Skladnik.PPK_PRACODAWCA,
        Skladnik.KUP_AUTORSKI,
        Skladnik.ZWOLNIONE_WYNAGRODZENIE,
        Skladnik.ZWOLNIONY_ZASILEK,
        Skladnik.EMERYTALNA_UBEZPIECZONY,
        Skladnik.EMERYTALNA_PLATNIK,
        Skladnik.RENTOWA_UBEZPIECZONY,
        Skladnik.RENTOWA_PLATNIK,
        Skladnik.CHOROBOWA,
        Skladnik.PODSTAWA_WYPADKOWA,
        Skladnik.WYPADKOWA,
        Skladnik.FEP,
        Skladnik.FP_FS,
        Skladnik.FGSP,
        Skladnik.PODSTAWA_DO_PROGU,
    }
)


def stan_osoby(
    k: Kontekst,
    lista_id: int,
    umowa_id: int,
    kod_tytulu: str | None,
    wczesniejsze: tuple[PozycjaStanu, ...],
) -> StanOsoby:
    """Stan osoby przed liczoną pozycją: zatwierdzone listy i pozycje tej listy policzone wcześniej."""
    wyplata = date.fromisoformat(baza.lista_wyplata(k.conn, lista_id))
    u = umowa(k, umowa_id, wyplata)
    zatwierdzone = _zatwierdzone(k, u.osoba_id, lista_id, wyplata)
    pozycje = tuple(p for p, _ in zatwierdzone) + wczesniejsze
    return stan_z_pozycji(
        pozycje=pozycje,
        zatwierdzone_ppk=tuple((p, miesiac) for p, miesiac in zatwierdzone),
        umowa_id=umowa_id,
        kod_tytulu=kod_tytulu,
        wyplata=wyplata,
        rodzaj_liczonej=u.rodzaj,
        zasilki_roku=_zasilki_roku(k, u.osoba_id, wyplata, lista_id),
    )


def stan_z_pozycji(
    *,
    pozycje: tuple[PozycjaStanu, ...],
    zatwierdzone_ppk: tuple[tuple[PozycjaStanu, date], ...],
    umowa_id: int,
    kod_tytulu: str | None,
    wyplata: date,
    rodzaj_liczonej: RodzajUmowy,
    zasilki_roku: Decimal,
) -> StanOsoby:
    """Rachunek stanu z gotowych pozycji. `zatwierdzone_ppk` to pozycje z zatwierdzonych list i miesiąc przychodu PPK."""
    grupa = _grupa(rodzaj_liczonej)
    w_miesiacu = tuple(p for p in pozycje if _ten_miesiac(p.data_wyplaty, wyplata))
    w_roku = tuple(p for p in pozycje if p.data_wyplaty.year == wyplata.year)
    przed_miesiacem = tuple(p for p in w_roku if p.data_wyplaty.month < wyplata.month)
    grupa_miesiac = tuple(p for p in w_miesiacu if _grupa(p.rodzaj_umowy) is grupa)
    grupa_przed = tuple(p for p in przed_miesiacem if _grupa(p.rodzaj_umowy) is grupa)

    # Składka zdrowotna dla powołania nie ma składek ubezpieczonego, więc jej suma to zero.
    if grupa is RodzajUmowy.POWOLANIE:
        zdrowotna_skladki = Decimal(0)
    else:
        zdrowotna_skladki = (
            _suma(grupa_miesiac, Skladnik.EMERYTALNA_UBEZPIECZONY)
            + _suma(grupa_miesiac, Skladnik.RENTOWA_UBEZPIECZONY)
            + _suma(grupa_miesiac, Skladnik.CHOROBOWA)
        )

    skladki = SkladkiMiesiaca(
        podstawa_er=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.PODSTAWA_ER),
        podstawa_chorobowa=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.PODSTAWA_CHOROBOWA),
        podstawa_wypadkowa=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.PODSTAWA_WYPADKOWA),
        emerytalna_ubezpieczony=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.EMERYTALNA_UBEZPIECZONY),
        emerytalna_platnik=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.EMERYTALNA_PLATNIK),
        rentowa_ubezpieczony=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.RENTOWA_UBEZPIECZONY),
        rentowa_platnik=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.RENTOWA_PLATNIK),
        chorobowa=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.CHOROBOWA),
        wypadkowa=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.WYPADKOWA),
        fep=_suma(_kod(w_miesiacu, kod_tytulu), Skladnik.FEP),
    )
    return StanOsoby(
        skladki=skladki,
        podstawa_er_w_roku=_suma(w_roku, Skladnik.PODSTAWA_ER) + zasilki_roku,
        podstawa_umowy_w_miesiacu=_suma(
            tuple(p for p in w_miesiacu if p.stosunek_id == umowa_id), Skladnik.PODSTAWA_SKLADEK
        ),
        podstawa_wczesniejszych_zlecen=_suma(
            tuple(p for p in w_miesiacu if p.kod_tytulu == _KOD_JAK_PRACOWNIK and p.stosunek_id != umowa_id),
            Skladnik.PODSTAWA_SKLADEK,
        ),
        fundusze_podstawa=_suma(
            tuple(p for p in w_miesiacu if p.zwolniona_fp is not True), Skladnik.PODSTAWA_SKLADEK
        ),
        fundusze_do_progu=_suma(w_miesiacu, Skladnik.PODSTAWA_DO_PROGU),
        fp_fs=_suma(w_miesiacu, Skladnik.FP_FS),
        fgsp=_suma(w_miesiacu, Skladnik.FGSP),
        wykorzystano_zwolnienie=_suma(w_roku, Skladnik.ZWOLNIONE_WYNAGRODZENIE)
        + _suma(w_roku, Skladnik.ZWOLNIONY_ZASILEK),
        zwolnione_etat_w_roku=_suma(
            tuple(p for p in w_roku if p.rodzaj_umowy is RodzajUmowy.UMOWA_O_PRACE), Skladnik.ZWOLNIONE_WYNAGRODZENIE
        ),
        kup_w_miesiacu=_suma(tuple(p for p in w_miesiacu if p.stosunek_id == umowa_id), Skladnik.KUP),
        kup_w_roku=_suma(tuple(p for p in w_roku if p.rodzaj_umowy is rodzaj_liczonej), Skladnik.KUP),
        kup_autorskie_w_roku=_suma(w_roku, Skladnik.KUP_AUTORSKI),
        dochod_w_roku=_suma(
            tuple(p for p in w_roku if p.rodzaj_umowy is RodzajUmowy.UMOWA_O_PRACE), Skladnik.DOCHOD
        ),
        dochod_31c_w_roku=_suma(
            tuple(p for p in w_roku if p.rodzaj_podatku is RodzajPodatku.ZALICZKA), Skladnik.DOCHOD
        ),
        pomniejszenie_w_miesiacu=_suma(w_miesiacu, Skladnik.POMNIEJSZENIE),
        bez_zwolnienia_przed_miesiacem=_suma(grupa_przed, Skladnik.DOCHOD_BEZ_ZWOLNIENIA),
        bez_zwolnienia_w_miesiacu=_suma(grupa_miesiac, Skladnik.DOCHOD_BEZ_ZWOLNIENIA),
        zdrowotna_przychod=_suma(grupa_miesiac, Skladnik.BRUTTO)
        + _suma(grupa_miesiac, Skladnik.WYNAGRODZENIE_CHOROBOWE)
        + _suma(grupa_miesiac, Skladnik.EKWIWALENT)
        + _suma(grupa_miesiac, Skladnik.NATURA),
        zdrowotna_skladki=zdrowotna_skladki,
        zdrowotna=_suma(grupa_miesiac, Skladnik.ZDROWOTNA),
        ppk_przychod=_ppk_przychod(zatwierdzone_ppk, umowa_id, wyplata),
    )


def _zatwierdzone(
    k: Kontekst, osoba_id: int, lista_id: int, wyplata: date
) -> tuple[tuple[PozycjaStanu, date], ...]:
    """Pozycje z zatwierdzonych list i miesiąc przychodu PPK każdej z nich."""
    wiersze = baza.zatwierdzone_pozycje(k.conn, osoba_id, wyplata.isoformat(), lista_id)
    ids = tuple(int(w[0]) for w in wiersze)
    skladniki = baza.skladniki_pozycji(k.conn, ids)
    wynik: list[tuple[PozycjaStanu, date]] = []
    for wiersz in wiersze:
        (pozycja_id, wyplata_iso, przekazanie_iso, umowa_placowa_id, rodzaj, kod, rodzaj_podatku, fp) = wiersz
        data_wyplaty = date.fromisoformat(str(wyplata_iso))
        rodzaj_umowy = (
            umowa(k, int(umowa_placowa_id), data_wyplaty).rodzaj
            if rodzaj is None
            else RodzajUmowy[str(rodzaj).upper()]
        )
        pozycja = PozycjaStanu(
            umowa_id=int(umowa_placowa_id),
            stosunek_id=int(umowa_placowa_id),
            rodzaj_umowy=rodzaj_umowy,
            kod_tytulu=None if kod is None else str(kod),
            rodzaj_podatku=None if rodzaj_podatku is None else RodzajPodatku[str(rodzaj_podatku).upper()],
            data_wyplaty=data_wyplaty,
            zwolniona_fp=None if fp is None else bool(fp),
            skladniki=tuple(
                KwotaSkladnika(Skladnik[nazwa.upper()], z_groszy(grosze))
                for nazwa, grosze in skladniki.get(int(pozycja_id), {}).items()
            ),
        )
        # Przychód PPK liczy się od miesiąca przekazania do instytucji, a bez niego od terminu wpłaty z dnia wypłaty.
        przychod = date.fromisoformat(str(przekazanie_iso)) if przekazanie_iso is not None else _termin_ppk(k, data_wyplaty)
        wynik.append((pozycja, date(przychod.year, przychod.month, 1)))
    return tuple(wynik)


def _termin_ppk(k: Kontekst, wyplata: date) -> date:
    return k.przepisy.termin("place.termin_wplaty_ppk", wyplata).dzien


def _zasilki_roku(k: Kontekst, osoba_id: int, wyplata: date, lista_id: int) -> Decimal:
    """Zasiłki macierzyńskie wypłacone przez firmę w roku do dnia wypłaty. Zasiłki tej listy i jej korekt pomija."""
    pomijane = baza.lancuch_korekt(k.conn, lista_id)
    suma = Decimal(0)
    for miesiac in range(1, wyplata.month + 1):
        ostatni = calendar.monthrange(wyplata.year, miesiac)[1]
        okres = Okres(date(wyplata.year, miesiac, 1), date(wyplata.year, miesiac, ostatni))
        for zasilek in zasilki_wyplacone(k, okres):
            if zasilek.osoba_id != osoba_id or zasilek.data_wyplaty > wyplata:
                continue
            if zasilek.lista_id is not None and zasilek.lista_id in pomijane:
                continue
            if grupa_zasilku(zasilek.kod) is GrupaZasilku.MACIERZYNSKI:
                suma += zasilek.kwota
    return suma


def _ppk_przychod(zatwierdzone: tuple[tuple[PozycjaStanu, date], ...], umowa_id: int, wyplata: date) -> Decimal:
    """PPK pracodawcy z wcześniejszych list tego stosunku, których miesiąc przychodu nie jest późniejszy niż miesiąc
    wypłaty, minus PPK już zapisane w wypłatach tego stosunku. Wpłata przekazana po zatwierdzeniu trafia do następnej."""
    miesiac_wyplaty = date(wyplata.year, wyplata.month, 1)
    naliczone = Decimal(0)
    zapisane = Decimal(0)
    for pozycja, miesiac in zatwierdzone:
        if pozycja.stosunek_id != umowa_id:
            continue
        zapisane += _suma((pozycja,), Skladnik.PPK_PRZYCHOD)
        if miesiac <= miesiac_wyplaty:
            naliczone += _suma((pozycja,), Skladnik.PPK_PRACODAWCA)
    return naliczone - zapisane


def _suma(pozycje: Iterable[PozycjaStanu], skladnik: Skladnik) -> Decimal:
    """Suma składnika. Brak składnika nieopcjonalnego to brak kwoty z listy, a nie zero."""
    suma = Decimal(0)
    for pozycja in pozycje:
        kwota = _kwota(pozycja, skladnik)
        if kwota is None:
            if skladnik in _OPCJONALNE:
                continue
            raise Odmowa(
                "place.brak_kwoty_z_listy",
                "Starsza lista nie ma kwoty potrzebnej do obliczeń.",
                "Skoryguj tę listę i uzupełnij kwotę.",
                pole="umowa_id",
            )
        suma += kwota
    return suma


def _kwota(pozycja: PozycjaStanu, skladnik: Skladnik) -> Decimal | None:
    for ks in pozycja.skladniki:
        if ks.skladnik is skladnik:
            return ks.kwota
    return None


def _kod(pozycje: tuple[PozycjaStanu, ...], kod_tytulu: str | None) -> tuple[PozycjaStanu, ...]:
    return tuple(p for p in pozycje if p.kod_tytulu == kod_tytulu)


def _ten_miesiac(dzien: date, wyplata: date) -> bool:
    return dzien.year == wyplata.year and dzien.month == wyplata.month


def _grupa(rodzaj: RodzajUmowy) -> RodzajUmowy:
    # Składka zdrowotna i dochód liczą się osobno dla etatu, umów cywilnych i powołania.
    match rodzaj:
        case RodzajUmowy.UMOWA_O_PRACE:
            return RodzajUmowy.UMOWA_O_PRACE
        case RodzajUmowy.UMOWA_ZLECENIA | RodzajUmowy.UMOWA_O_DZIELO:
            return RodzajUmowy.UMOWA_ZLECENIA
        case RodzajUmowy.POWOLANIE:
            return RodzajUmowy.POWOLANIE
        case _:
            assert_never(rodzaj)
