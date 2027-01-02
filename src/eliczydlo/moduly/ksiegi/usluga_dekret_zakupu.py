"""Dekretacja zakupów: koszt z VAT, zaliczka dostawcy, rozliczenie zaliczki i cofnięcie (krok N08-1-19).

Każda operacja działa w `silnik.transakcja`, więc odmowa w środku bloku cofa wszystkie zapisy. VAT liczy moduł
`vat` albo `faktury` i przekazuje go jako `vat_odliczony`. Tutaj sprawdza się tylko, czy kwota pasuje do prawa
do odliczenia, a księguje się układ kont i powiązania dokumentów.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from eliczydlo.moduly.ksiegi import baza_dekretacja, baza_rozrachunki
from eliczydlo.moduly.ksiegi.baza_dekretacja import ROLE_DEKRETU, ZAKUP, WierszZaliczki
from eliczydlo.moduly.ksiegi.dane_dekret import KursDekretu, PozycjaDekretu, RodzajDowodu, StornujDekret, Strona, ZapiszDekret
from eliczydlo.moduly.ksiegi.dane_dekret_zakupu import DekretZakupu, DekretZaliczkiZakupu, ZaliczkaZakupu
from eliczydlo.moduly.ksiegi.dane_dekretacja import KwotaKonta, PrawoOdliczenia, WynikDekretacji
from eliczydlo.moduly.ksiegi.dane_rozrachunki import OtworzRozrachunek, RozliczRozrachunek
from eliczydlo.moduly.ksiegi.usluga_dekret import stornuj_dekret_w_transakcji, zapisz_dekret_w_transakcji
from eliczydlo.moduly.ksiegi.usluga_konto import konto as konto_planu
from eliczydlo.moduly.ksiegi.usluga_konto import konto_analityczne_w_transakcji
from eliczydlo.moduly.ksiegi.usluga_rozrachunki import (
    otwarte_rozrachunki,
    otworz_rozrachunek_w_transakcji,
    rozlicz_rozrachunek_w_transakcji,
)
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import na_grosze, z_groszy
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.transakcja import transakcja

# Kody odmów tego modułu. Pozostałe (dekret zerowy, brak terminu, zaliczka rozliczona) zgłasza krok 15.
KODY_ODMOW: tuple[str, ...] = (
    "ksiegi.brak_prawa_odliczenia",
    "ksiegi.vat_odliczony_zly",
    "ksiegi.zaliczka_inne_zasady",
)

_KONTO_ZOBOWIAZAN = "210"
_KONTO_VAT_NALICZONEGO = "222"
_KONTO_VAT_NALEZNEGO = "221"
_GROSZ = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class _Podzial:
    # Część konta 210 zdejmująca otwarty rozrachunek faktury korygowanej, ze znakiem jak korekta.
    rozliczany: Decimal
    # Część konta 210 otwierająca własny rozrachunek, ze znakiem jak korekta.
    nadwyzka: Decimal
    rozrachunek_korygowany: int | None


# --- Zakup ---


def zadekretuj_zakup(k: Kontekst, p: DekretZakupu) -> WynikDekretacji:
    with transakcja(k.conn):
        return _zadekretuj_zakup(k, p)


def _zadekretuj_zakup(k: Kontekst, p: DekretZakupu) -> WynikDekretacji:
    _sprawdz_brak_dekretu(k, p.faktura_id)
    prawo, odliczony = _sprawdz_prawo(p.prawo, p.vat_odliczony, p.vat)
    koszty = _koszty(p.koszty)
    netto = _suma(kwota for _, kwota in koszty)
    koszty_z_vat = _dolicz_nieodliczony(koszty, p.vat - odliczony)
    # Zobowiązanie to koszty z VAT nieodliczonym plus odliczony VAT minus podatek należny nabywcy.
    zobowiazanie = netto + p.vat - p.vat_nalezny
    if zobowiazanie == 0 and not p.zaliczki:
        raise _dekret_zerowy()
    if p.koryguje_faktura_id is not None and p.zaliczki:
        raise Odmowa(
            "ksiegi.zaliczka_przy_korekcie",
            "Zaliczki rozlicza się fakturą zakupu, a nie korektą.",
            "Rozlicz zaliczkę fakturą, która ją wykorzystuje.",
            pole="zaliczki",
        )
    zaliczki = _sprawdz_zaliczki(k, p.zaliczki, prawo, p.proporcja, p.srodek_trwaly)
    # Zaliczka jest już w kosztach polecenia, więc rozliczona część to suma jej kwot na koncie zaliczek.
    suma_zaliczek = _suma(z_groszy(zal.w_tym_kwota_gr) for zal in zaliczki)

    symbol, nazwa = _kontrahent(k, p.kontrahent_id)
    konto_zobowiazania = konto_analityczne_w_transakcji(k, _KONTO_ZOBOWIAZAN, symbol, nazwa).numer
    podzial = _podzial(k, p, konto_zobowiazania, zobowiazanie)
    # Termin jest potrzebny, gdy po zaliczkach zostaje otwarta kwota. Pełne pokrycie zamyka rozrachunek od razu.
    if podzial.nadwyzka - suma_zaliczek != 0 and p.termin is None:
        raise Odmowa("ksiegi.brak_terminu", "Dokument nie ma terminu płatności.", "Podaj termin.", pole="termin")

    waluta = _waluta(p.kurs, p.brutto_waluty)
    czesci = _czesci(zobowiazanie, podzial, p.brutto_waluty)
    pozycje: list[PozycjaDekretu] = [
        PozycjaDekretu(konto=konto, strona=Strona.WN, kwota=kwota)
        for konto, kwota in koszty_z_vat
        if kwota != 0
    ]
    if odliczony != 0:
        pozycje.append(PozycjaDekretu(konto=_KONTO_VAT_NALICZONEGO, strona=Strona.WN, kwota=odliczony))
    if p.vat_nalezny != 0:
        pozycje.append(PozycjaDekretu(konto=_KONTO_VAT_NALEZNEGO, strona=Strona.MA, kwota=p.vat_nalezny))
    for kwota, wal in czesci:
        pozycje.append(
            PozycjaDekretu(konto=konto_zobowiazania, strona=Strona.MA, kwota=kwota, waluta=waluta, kwota_waluty=wal)
        )
    wynik = zapisz_dekret_w_transakcji(
        k,
        ZapiszDekret(
            data_operacji=p.data_operacji,
            data_ujecia=p.data_ujecia,
            rodzaj_dowodu=_rodzaj_dowodu(p),
            numer_dowodu=p.numer,
            data_dowodu=p.data_dowodu,
            opis=p.opis,
            osoba_odpowiedzialna=p.osoba_odpowiedzialna,
            pozycje=tuple(pozycje),
            kurs=p.kurs,
            dokument_id=p.dokument_id,
        ),
    )
    _powiaz(k, wynik.id, p.faktura_id, "glowny", prawo, p.proporcja, netto, p.srodek_trwaly)

    zapisy = baza_dekretacja.zapisy_na_koncie(k.conn, wynik.id, konto_zobowiazania)
    rozrachunek_id: int | None = None
    if podzial.nadwyzka != 0:
        # Część rozliczająca idzie pierwsza, więc zapis z nadwyżką jest ostatni.
        rozrachunek_id = otworz_rozrachunek_w_transakcji(
            k, OtworzRozrachunek(zapis_id=zapisy[-1], kontrahent_id=p.kontrahent_id, termin=p.termin)
        )
    if podzial.rozliczany != 0 and podzial.rozrachunek_korygowany is not None:
        rozlicz_rozrachunek_w_transakcji(
            k,
            RozliczRozrachunek(
                rozrachunek_id=podzial.rozrachunek_korygowany,
                zapis_id=zapisy[0],
                dzien=p.data_ujecia,
                kwota=abs(podzial.rozliczany),
                kwota_waluty=_bezwzgledna(czesci[0][1]),
            ),
        )

    pomocnicze: list[int] = []
    if zaliczki:
        if rozrachunek_id is None:
            # Zaliczka jest w kosztach, więc przy niezerowym zobowiązaniu rozrachunek powstaje. Brak to błąd programu.
            raise ValueError("Rozliczenie zaliczki wymaga rozrachunku faktury.")
        for zal in zaliczki:
            pomocnicze.append(
                _rozlicz_zaliczke(k, p, zal, konto_zobowiazania, rozrachunek_id, zobowiazanie)
            )
    return WynikDekretacji(
        dekret_id=wynik.id, rozrachunek_id=rozrachunek_id, pomocnicze=tuple(pomocnicze), uwagi=()
    )


def _rozlicz_zaliczke(
    k: Kontekst,
    p: DekretZakupu,
    zal: WierszZaliczki,
    konto_zobowiazania: str,
    rozrachunek_id: int,
    zobowiazanie: Decimal,
) -> int:
    # Jeden dekret rozliczenia na zaliczkę: Wn 210 kontrahenta, Ma konto zaliczek. Dekret leży pod fakturą zaliczki,
    # bo tak wskazuje go powiązanie przy cofnięciu i przy sprawdzaniu zaliczki.
    konto_zaliczek = baza_dekretacja.numer_konta(k.conn, zal.konto_id)
    kwota = z_groszy(zal.w_tym_kwota_gr)
    wal = _udzial(p.brutto_waluty, kwota, zobowiazanie)
    waluta = _waluta(p.kurs, p.brutto_waluty)
    wynik = zapisz_dekret_w_transakcji(
        k,
        ZapiszDekret(
            data_operacji=p.data_operacji,
            data_ujecia=p.data_ujecia,
            rodzaj_dowodu=RodzajDowodu.ROZLICZENIOWY,
            numer_dowodu=p.numer,
            data_dowodu=p.data_dowodu,
            opis=f"Rozliczenie zaliczki {_numer_zaliczki(k, zal)}",
            osoba_odpowiedzialna=p.osoba_odpowiedzialna,
            pozycje=(
                PozycjaDekretu(konto=konto_zobowiazania, strona=Strona.WN, kwota=kwota, waluta=waluta, kwota_waluty=wal),
                PozycjaDekretu(konto=konto_zaliczek, strona=Strona.MA, kwota=kwota),
            ),
            kurs=p.kurs,
        ),
    )
    _powiaz(k, wynik.id, zal.faktura_id, "rozliczenie_zaliczek", None, None, None, None)
    zapis_wn = baza_dekretacja.zapisy_na_koncie(k.conn, wynik.id, konto_zobowiazania)[0]
    rozlicz_rozrachunek_w_transakcji(
        k,
        RozliczRozrachunek(
            rozrachunek_id=rozrachunek_id, zapis_id=zapis_wn, dzien=p.data_ujecia, kwota=kwota, kwota_waluty=wal
        ),
    )
    # Rozliczenie to cofnięcie wiersza zaliczki i nowy wiersz z dwiema kolumnami rozliczenia.
    baza_dekretacja.cofnij_zaliczke(
        k.conn, zal.id, powod=f"Rozliczona fakturą {p.numer}.", teraz=k.zegar.teraz()
    )
    baza_dekretacja.dodaj_zaliczke(
        k.conn,
        _naglowek_zaliczki(zal, rozliczona=p.faktura_id, rozliczenie=wynik.id),
        k.zegar.teraz(),
    )
    return wynik.id


def _podzial(k: Kontekst, p: DekretZakupu, konto_zobowiazania: str, zobowiazanie: Decimal) -> _Podzial:
    # Korekta w dół zdejmuje otwarty rozrachunek faktury korygowanej do jego reszty, a nadwyżka otwiera zwrot.
    # Korekta w górę i zwykły zakup tylko otwierają rozrachunek.
    if p.koryguje_faktura_id is None or zobowiazanie > 0:
        return _Podzial(rozliczany=Decimal("0"), nadwyzka=zobowiazanie, rozrachunek_korygowany=None)
    rozrachunek = _rozrachunek_faktury(k, p.koryguje_faktura_id, konto_zobowiazania)
    if rozrachunek is None:
        return _Podzial(rozliczany=Decimal("0"), nadwyzka=zobowiazanie, rozrachunek_korygowany=None)
    limit = min(_reszta(k, rozrachunek, p.data_ujecia), -zobowiazanie)
    rozliczany = -limit if limit != 0 else Decimal("0")
    return _Podzial(rozliczany=rozliczany, nadwyzka=zobowiazanie - rozliczany, rozrachunek_korygowany=rozrachunek)


def _rozrachunek_faktury(k: Kontekst, faktura_id: int, konto_zobowiazania: str) -> int | None:
    dekrety = baza_dekretacja.dekrety_roli(k.conn, ZAKUP, faktura_id, ("glowny",))
    if not dekrety:
        return None
    zapisy = baza_dekretacja.zapisy_na_koncie(k.conn, dekrety[0], konto_zobowiazania)
    if not zapisy:
        return None
    rozrachunek = baza_rozrachunki.rozrachunek_dla_zapisu(k.conn, zapisy[0])
    if rozrachunek is None or rozrachunek.wycofany:
        return None
    return rozrachunek.id


def _reszta(k: Kontekst, rozrachunek_id: int, dzien: date) -> Decimal:
    for otwarty in otwarte_rozrachunki(k, dzien):
        if otwarty.id == rozrachunek_id:
            return otwarty.kwota
    return Decimal("0")


def _czesci(
    zobowiazanie: Decimal, podzial: _Podzial, brutto_waluty: Decimal | None
) -> tuple[tuple[Decimal, Decimal | None], ...]:
    # Kwota walutowa dzieli się proporcjonalnie, a ostatnia część dostaje resztę, żeby suma zgadzała się z dokumentem.
    czesci = [c for c in (podzial.rozliczany, podzial.nadwyzka) if c != 0]
    if brutto_waluty is None:
        return tuple((c, None) for c in czesci)
    wynik: list[tuple[Decimal, Decimal | None]] = []
    reszta_wal = brutto_waluty
    for i, czesc in enumerate(czesci):
        if i == len(czesci) - 1:
            wal = reszta_wal
        else:
            wal = (brutto_waluty * czesc / zobowiazanie).quantize(_GROSZ, rounding=ROUND_HALF_UP)
            reszta_wal -= wal
        wynik.append((czesc, wal))
    return tuple(wynik)


def _sprawdz_zaliczki(
    k: Kontekst,
    faktury: tuple[int, ...],
    prawo: PrawoOdliczenia,
    proporcja: Decimal | None,
    srodek_trwaly: bool,
) -> tuple[WierszZaliczki, ...]:
    wynik: list[WierszZaliczki] = []
    for faktura_id in faktury:
        wiersze = baza_dekretacja.czynne_zaliczki(k.conn, faktura_id)
        if not wiersze:
            raise Odmowa(
                "ksiegi.zaliczka_bez_dekretu",
                f"Zaliczka {_numer_faktury(k, faktura_id)} nie jest jeszcze zaksięgowana.",
                "Najpierw zaksięguj zaliczkę.",
                pole="zaliczki",
            )
        zal = wiersze[0]
        if zal.rozliczona_faktura_id is not None:
            raise _zaliczka_rozliczona(k, zal.rozliczona_faktura_id, "zaliczki")
        zgodne = (
            zal.prawo == prawo.name
            and _te_same(zal.proporcja, proporcja)
            and zal.srodek_trwaly == (1 if srodek_trwaly else 0)
        )
        if not zgodne:
            raise Odmowa(
                "ksiegi.zaliczka_inne_zasady",
                f"Zaliczkę {_numer_zaliczki(k, zal)} zaksięgowano z innym odliczeniem albo przeznaczeniem.",
                "Użyj tych samych zasad albo cofnij i popraw zaliczkę.",
                pole="zaliczki",
            )
        wynik.append(zal)
    return tuple(wynik)


def zadekretuj_zaliczke_zakupu(k: Kontekst, p: DekretZaliczkiZakupu) -> WynikDekretacji:
    with transakcja(k.conn):
        return _zadekretuj_zaliczke(k, p)


def _zadekretuj_zaliczke(k: Kontekst, p: DekretZaliczkiZakupu) -> WynikDekretacji:
    _sprawdz_brak_dekretu(k, p.faktura_id)
    prawo, odliczony = _sprawdz_prawo(p.prawo, p.vat_odliczony, p.vat)
    if p.konto_zaliczek is None or not p.konto_zaliczek.strip():
        raise Odmowa(
            "ksiegi.brak_konta_dokumentu",
            "Nie wybrano konta zaliczek.",
            "Wybierz konto z planu.",
            pole="konto_zaliczek",
        )
    konto_zal = konto_planu(k, p.konto_zaliczek)
    wn_zaliczki = p.netto + (p.vat - odliczony)
    if wn_zaliczki == 0:
        raise _dekret_zerowy()
    if wn_zaliczki < 0:
        # Korekta zaliczki to osobny dokument, którego ten krok nie obsługuje.
        raise ValueError("Zaliczka ma dodatnią kwotę do ksiąg.")

    symbol, nazwa = _kontrahent(k, p.kontrahent_id)
    konto_zobowiazania = konto_analityczne_w_transakcji(k, _KONTO_ZOBOWIAZAN, symbol, nazwa).numer
    pozycje: list[PozycjaDekretu] = [PozycjaDekretu(konto=konto_zal.numer, strona=Strona.WN, kwota=wn_zaliczki)]
    if odliczony != 0:
        pozycje.append(PozycjaDekretu(konto=_KONTO_VAT_NALICZONEGO, strona=Strona.WN, kwota=odliczony))
    pozycje.append(PozycjaDekretu(konto=konto_zobowiazania, strona=Strona.MA, kwota=p.netto + p.vat))
    wynik = zapisz_dekret_w_transakcji(
        k,
        ZapiszDekret(
            data_operacji=p.data_operacji,
            data_ujecia=p.data_ujecia,
            rodzaj_dowodu=RodzajDowodu.ZEWNETRZNY_OBCY,
            numer_dowodu=p.numer,
            data_dowodu=p.data_dowodu,
            opis=p.opis,
            osoba_odpowiedzialna=p.osoba_odpowiedzialna,
            pozycje=tuple(pozycje),
            dokument_id=p.dokument_id,
        ),
    )
    _powiaz(k, wynik.id, p.faktura_id, "glowny", prawo, p.proporcja, p.netto, p.srodek_trwaly)
    zapis_ma = baza_dekretacja.zapisy_na_koncie(k.conn, wynik.id, konto_zobowiazania)[0]
    rozrachunek_id = otworz_rozrachunek_w_transakcji(
        k, OtworzRozrachunek(zapis_id=zapis_ma, kontrahent_id=p.kontrahent_id, termin=p.termin)
    )
    baza_dekretacja.dodaj_zaliczke(
        k.conn,
        {
            "faktura_zakupu_id": p.faktura_id,
            "dekret_id": wynik.id,
            "rozrachunek_id": rozrachunek_id,
            "konto_id": konto_zal.id,
            "w_tym_kwota_gr": na_grosze(wn_zaliczki),
            "prawo_do_odliczenia": prawo.name,
            "proporcja": _tekst(p.proporcja),
            "srodek_trwaly": int(p.srodek_trwaly),
            "rozliczona_faktura_id": None,
            "dekret_rozliczenia_id": None,
            "cofa_id": None,
            "powod_cofniecia": None,
        },
        k.zegar.teraz(),
    )
    return WynikDekretacji(dekret_id=wynik.id, rozrachunek_id=rozrachunek_id, pomocnicze=(), uwagi=())


def otwarte_zaliczki_zakupu(k: Kontekst, kontrahent_id: int) -> tuple[ZaliczkaZakupu, ...]:
    return tuple(
        ZaliczkaZakupu(faktura_id=faktura_id, numer=numer, netto=z_groszy(netto))
        for faktura_id, numer, netto in baza_dekretacja.otwarte_zaliczki_kontrahenta(k.conn, kontrahent_id)
    )


# --- Cofnięcie ---


def cofnij_dekret_zakupu(k: Kontekst, faktura_id: int, dzien: date, powod: str) -> tuple[int, ...]:
    with transakcja(k.conn):
        return _cofnij_zakup(k, faktura_id, dzien, powod)


def _cofnij_zakup(k: Kontekst, faktura_id: int, dzien: date, powod: str) -> tuple[int, ...]:
    dekrety = baza_dekretacja.dekrety_roli(k.conn, ZAKUP, faktura_id, ROLE_DEKRETU)
    if not dekrety:
        raise Odmowa(
            "ksiegi.dokument_bez_dekretu",
            "Ten dokument nie jest zaksięgowany.",
            "Zaksięguj go w miesiącu.",
            pole="faktura_id",
        )
    for zal in baza_dekretacja.czynne_zaliczki(k.conn, faktura_id):
        if zal.rozliczona_faktura_id is not None:
            raise _zaliczka_rozliczona(k, zal.rozliczona_faktura_id, "faktura_id")

    # Rozliczenia zaliczek stornuje się przed dekretem głównym, bo storno odmawia cudzej zapłaty na rozrachunku.
    numery: list[int] = [
        _storno(k, rozliczenie, dzien, powod)
        for rozliczenie in baza_dekretacja.rozliczenia_dekretu_glownego(k.conn, dekrety[0])
    ]
    # Zaliczki rozliczone tą fakturą wracają do stanu nierozliczonego: cofnięcie i nowy, czysty wiersz.
    for zal in baza_dekretacja.zaliczki_rozliczone_przez(k.conn, faktura_id):
        baza_dekretacja.cofnij_zaliczke(k.conn, zal.id, powod=powod, teraz=k.zegar.teraz())
        baza_dekretacja.dodaj_zaliczke(k.conn, _naglowek_zaliczki(zal), k.zegar.teraz())
    # Gdy ta faktura jest zaliczką, jej nierozliczony wiersz też się cofa, zanim cofnie się dekret.
    for zal in baza_dekretacja.czynne_zaliczki(k.conn, faktura_id):
        baza_dekretacja.cofnij_zaliczke(k.conn, zal.id, powod=powod, teraz=k.zegar.teraz())
    numery += [_storno(k, dekret_id, dzien, powod) for dekret_id in dekrety]
    return tuple(numery)


def dekrety_zakupow(k: Kontekst, faktury: tuple[int, ...]) -> tuple[tuple[int, int], ...]:
    wynik: list[tuple[int, int]] = []
    for faktura_id in faktury:
        glowne = baza_dekretacja.dekrety_roli(k.conn, ZAKUP, faktura_id, ("glowny",))
        if glowne:
            wynik.append((faktura_id, glowne[0]))
    return tuple(wynik)


# --- Wspólne ---


def _sprawdz_prawo(
    prawo: PrawoOdliczenia | None, odliczony: Decimal | None, vat: Decimal
) -> tuple[PrawoOdliczenia, Decimal]:
    if prawo is None:
        raise Odmowa(
            "ksiegi.brak_prawa_odliczenia",
            "Nie podano, ile VAT z tej faktury odliczasz.",
            "Wybierz: cały, część albo nic.",
            pole="prawo",
        )
    if odliczony is None or not _zgodny(prawo, odliczony, vat):
        raise Odmowa(
            "ksiegi.vat_odliczony_zly",
            "Kwota odliczonego VAT nie pasuje do wybranego prawa.",
            "Popraw kwotę albo prawo do odliczenia.",
            pole="vat_odliczony",
        )
    return prawo, odliczony


def _zgodny(prawo: PrawoOdliczenia, odliczony: Decimal, vat: Decimal) -> bool:
    if prawo is PrawoOdliczenia.PELNE:
        return odliczony == vat
    if prawo is PrawoOdliczenia.BRAK:
        return odliczony == 0
    # Część leży między zerem a całym VAT-em, z tym samym znakiem. Przy korekcie kwoty są ujemne.
    return vat != 0 and odliczony * vat > 0 and abs(odliczony) < abs(vat)


def _koszty(pozycje: tuple[KwotaKonta, ...]) -> tuple[tuple[str, Decimal], ...]:
    wynik: list[tuple[str, Decimal]] = []
    for poz in pozycje:
        if not poz.konto.strip():
            raise Odmowa(
                "ksiegi.brak_konta_dokumentu",
                "Nie wybrano konta dla tego dokumentu.",
                "Wybierz konto z planu.",
                pole="koszty",
            )
        if poz.kwota != 0:
            wynik.append((poz.konto, poz.kwota))
    return tuple(wynik)


def _dolicz_nieodliczony(
    koszty: tuple[tuple[str, Decimal], ...], nieodliczony: Decimal
) -> tuple[tuple[str, Decimal], ...]:
    # VAT nieodliczony idzie do kosztu, a przy kilku kontach do pierwszego.
    if nieodliczony == 0:
        return koszty
    if not koszty:
        raise Odmowa(
            "ksiegi.brak_konta_dokumentu",
            "Nie wybrano konta, na które idzie VAT nieodliczony.",
            "Wybierz konto kosztu.",
            pole="koszty",
        )
    (konto, kwota), *reszta = koszty
    return ((konto, kwota + nieodliczony), *reszta)


def _rodzaj_dowodu(p: DekretZakupu) -> RodzajDowodu:
    # Korekta idzie jak korekta sprzedaży, jako dowód własny. Zwykły zakup to dowód obcy.
    return RodzajDowodu.ZEWNETRZNY_WLASNY if p.koryguje_faktura_id is not None else RodzajDowodu.ZEWNETRZNY_OBCY


def _waluta(kurs: KursDekretu | None, brutto_waluty: Decimal | None) -> str | None:
    if kurs is None or brutto_waluty is None:
        return None
    return kurs.waluta


def _udzial(brutto_waluty: Decimal | None, kwota: Decimal, calosc: Decimal) -> Decimal | None:
    if brutto_waluty is None:
        return None
    return (brutto_waluty * kwota / calosc).quantize(_GROSZ, rounding=ROUND_HALF_UP)


def _bezwzgledna(kwota: Decimal | None) -> Decimal | None:
    return None if kwota is None else abs(kwota)


def _tekst(kwota: Decimal | None) -> str | None:
    return None if kwota is None else str(kwota)


def _te_same(tekst: str | None, kwota: Decimal | None) -> bool:
    if tekst is None or kwota is None:
        return tekst is None and kwota is None
    return Decimal(tekst) == kwota


def _sprawdz_brak_dekretu(k: Kontekst, faktura_id: int) -> None:
    if baza_dekretacja.dekrety_roli(k.conn, ZAKUP, faktura_id, ROLE_DEKRETU):
        raise Odmowa(
            "ksiegi.dokument_ma_dekret",
            "Ten dokument jest już zaksięgowany.",
            "Cofnij księgowanie i zapisz je ponownie.",
            pole="faktura_id",
        )


def _powiaz(
    k: Kontekst,
    dekret_id: int,
    faktura_id: int,
    rola: str,
    prawo: PrawoOdliczenia | None,
    proporcja: Decimal | None,
    netto: Decimal | None,
    srodek_trwaly: bool | None,
) -> None:
    # Dekret dokumentu dostaje jeden wiersz z rolą, a kolumna sprzedaży zostaje pusta, jak wymaga CHECK.
    naglowek: dict[str, int | str | None] = {
        "dekret_id": dekret_id,
        ZAKUP: faktura_id,
        "rola": rola,
        "prawo_do_odliczenia": None if prawo is None else prawo.name,
        "proporcja": _tekst(proporcja),
        "w_tym_netto_gr": None if netto is None else na_grosze(netto),
        "srodek_trwaly": None if srodek_trwaly is None else int(srodek_trwaly),
    }
    baza_dekretacja.dodaj_powiazanie(k.conn, naglowek, k.zegar.teraz())


def _naglowek_zaliczki(
    zal: WierszZaliczki, rozliczona: int | None = None, rozliczenie: int | None = None
) -> dict[str, int | str | None]:
    # Kopia wiersza zaliczki z nowym stanem rozliczenia. Cofnięcie zostawia poprzedni wiersz w tabeli.
    return {
        "faktura_zakupu_id": zal.faktura_id,
        "dekret_id": zal.dekret_id,
        "rozrachunek_id": zal.rozrachunek_id,
        "konto_id": zal.konto_id,
        "w_tym_kwota_gr": zal.w_tym_kwota_gr,
        "prawo_do_odliczenia": zal.prawo,
        "proporcja": zal.proporcja,
        "srodek_trwaly": zal.srodek_trwaly,
        "rozliczona_faktura_id": rozliczona,
        "dekret_rozliczenia_id": rozliczenie,
        "cofa_id": None,
        "powod_cofniecia": None,
    }


def _storno(k: Kontekst, dekret_id: int, dzien: date, powod: str) -> int:
    # Storno z dokumentu idzie tą usługą, bo ogólna ścieżka odmawia dekretów z dokumentu.
    wynik = stornuj_dekret_w_transakcji(
        k, StornujDekret(dekret_id=dekret_id, data_ujecia=dzien, powod=powod), z_dokumentu=True
    )
    return wynik.numer


def _zaliczka_rozliczona(k: Kontekst, faktura_id: int, pole: str) -> Odmowa:
    numer = baza_dekretacja.numer_faktury_zakupu(k.conn, faktura_id) or "bez numeru"
    return Odmowa(
        "ksiegi.zaliczka_rozliczona",
        f"Zaliczkę rozlicza już faktura {numer}.",
        "Najpierw cofnij księgowanie tej faktury.",
        pole=pole,
    )


def _dekret_zerowy() -> Odmowa:
    return Odmowa(
        "ksiegi.dekret_zerowy",
        "Z tego dokumentu nie wynika żadna kwota do ksiąg.",
        "Sprawdź kwoty dokumentu.",
        pole="koszty",
    )


def _kontrahent(k: Kontekst, kontrahent_id: int) -> tuple[str, str]:
    # Kontrahent wskazany przez moduł faktur musi istnieć, więc brak to błąd programu, nie odmowa.
    dane = baza_dekretacja.kontrahent(k.conn, kontrahent_id)
    if dane is None:
        raise ValueError(f"Nie ma kontrahenta {kontrahent_id}.")
    return dane


def _numer_faktury(k: Kontekst, faktura_id: int) -> str:
    numer = baza_dekretacja.numer_faktury_zakupu(k.conn, faktura_id)
    if numer is None:
        raise ValueError(f"Faktura zakupu {faktura_id} nie istnieje.")
    return numer


def _numer_zaliczki(k: Kontekst, zal: WierszZaliczki) -> str:
    return baza_dekretacja.numer_dekretu(k.conn, zal.dekret_id) or "bez numeru"


def _suma(wartosci: Iterable[Decimal]) -> Decimal:
    return sum(wartosci, Decimal("0"))
