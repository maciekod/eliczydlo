"""Przykłady operacji „Sprawdź pomysł” i „Zmiany w prawie” dla wspólnego testu wejść.

Dzień jest podany wprost: 1990 r. jest przed cechami firmy, więc lista idzie ścieżką „forma nieznana”
i nie zależy od zegara. Zastrzeżenie bierze stan prawny z `przepisy/akty.toml`, czyli zbioru, który czyta program.
Szukana fraza nie pasuje do żadnego sposobu, więc późniejsze dane sposobów nie zmienią tych przykładów.
"""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.doradca.dane_kompletnosc import StanMiesiaca, WierszKompletnosci, WynikKompletnosci
from eliczydlo.moduly.doradca.dane_pomysly import WynikPomyslow
from eliczydlo.moduly.doradca.operacje_zmiany import WynikZmianOperacji
from eliczydlo.moduly.doradca.usluga_pomysly import ZDANIE_PUSTO
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.zastrzezenie import tekst_zastrzezenia
from tests.operacje.przyklad import PrzykladOperacji

# Stan prawny zbioru z `przepisy/akty.toml`, w którym stoi `stan_prawny = 2026-12-15`.
STAN_PRAWNY = date(2026, 12, 15)


def _bez_stanu(k: Kontekst) -> None:
    """Lista i szczegóły tylko czytają, więc przykład nie przygotowuje stanu."""


def _miesiac_roku(miesiac: int, dni: str, stan: StanMiesiaca) -> WierszKompletnosci:
    return WierszKompletnosci(
        id=miesiac * 10,
        miesiac=Okres.miesiac(2026, miesiac),
        dni=dni,
        ksiega=Ksiega.KPIR,
        stan=stan,
        powod="",
    )


# Firma zakładana w harnessie ma KPiR od 1.01.2026, a zegar stoi na 31.12.2026. Bez wpisów rok ma dwanaście części.
_KOMPLETNOSC_ROKU = WynikKompletnosci(
    rok=2026,
    wiersze=(
        _miesiac_roku(1, "01.01.2026 do 31.01.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(2, "01.02.2026 do 28.02.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(3, "01.03.2026 do 31.03.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(4, "01.04.2026 do 30.04.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(5, "01.05.2026 do 31.05.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(6, "01.06.2026 do 30.06.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(7, "01.07.2026 do 31.07.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(8, "01.08.2026 do 31.08.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(9, "01.09.2026 do 30.09.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(10, "01.10.2026 do 31.10.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(11, "01.11.2026 do 30.11.2026", StanMiesiaca.BRAK_WPISOW),
        _miesiac_roku(12, "01.12.2026 do 31.12.2026", StanMiesiaca.TRWA),
    ),
    brakuje=11,
    niesprawdzone=0,
    uwagi=("Miesiące bez wpisów: 11. Sprawdź, czy niczego nie pominięto.",),
)


def _pusta_lista() -> WynikPomyslow:
    return WynikPomyslow(
        wiersze=(),
        ile_mozna=0,
        ile_uwazaj=0,
        ile_innych=0,
        zdanie=ZDANIE_PUSTO,
        sprawdzono_od=None,
        forma_nieznana=True,
        zastrzezenie=tekst_zastrzezenia(STAN_PRAWNY),
    )


PRZYKLADY: tuple[PrzykladOperacji, ...] = (
    PrzykladOperacji(
        klucz="doradca.zmiany_prawa",
        opis="Dzień 1.01.2040: żadna zmiana z listy nie jest już widoczna, a CLI kończy się datą sprawdzenia i zastrzeżeniem.",
        przygotuj=_bez_stanu,
        teksty=(("dzien", "2040-01-01"),),
        wynik=WynikZmianOperacji(
            wiersze=(),
            uwagi=(
                "Nie mamy zapisanych zmian dla Twojej firmy. Zmiany w prawie sprawdzono do 27.12.2026. Późniejszych program nie zna.",
                tekst_zastrzezenia(STAN_PRAWNY),
            ),
        ),
    ),
    PrzykladOperacji(
        klucz="doradca.pomysly",
        opis="Fraza bez trafienia przed cechami firmy: lista jest pusta, a zdanie mówi, że brak wpisu nie znaczy zakazu.",
        przygotuj=_bez_stanu,
        teksty=(("szukaj", "zzz bez trafienia"), ("wszystkie", "nie"), ("dzien", "1990-01-01")),
        wynik=_pusta_lista(),
    ),
    PrzykladOperacji(
        klucz="doradca.pomysly",
        opis="Ta sama fraza z zakładką Uważaj i pokazaniem wszystkich: zdanie o pustym spisie zostaje.",
        przygotuj=_bez_stanu,
        teksty=(("szukaj", "zzz bez trafienia"), ("zakladka", "UWAZAJ"), ("wszystkie", "tak"), ("dzien", "1990-01-01")),
        wynik=_pusta_lista(),
    ),
    PrzykladOperacji(
        klucz="doradca.pomysl",
        opis="Kod, którego nie ma w spisie: szczegóły odmawiają, a odmowa wskazuje pole kod.",
        przygotuj=_bez_stanu,
        teksty=(("kod", "G999"), ("dzien", "1990-01-01")),
        wynik=None,
        kod_odmowy="doradca.pomysl_nieznany",
    ),
    PrzykladOperacji(
        klucz="doradca.kompletnosc",
        opis="Miesiące bez wpisów dla roku 2026: firma od 1.01.2026 bez wpisów, więc jedenaście miesięcy brakuje, a grudzień trwa.",
        przygotuj=_bez_stanu,
        teksty=(("miesiac", "2026-11"),),
        wynik=_KOMPLETNOSC_ROKU,
    ),
    PrzykladOperacji(
        klucz="doradca.kompletnosc",
        opis="Miesiąc z przyszłego roku: odmowa roku przy polu miesiac, bo zegar stoi na 31.12.2026.",
        przygotuj=_bez_stanu,
        teksty=(("miesiac", "2027-01"),),
        wynik=None,
        kod_odmowy="doradca.rok_przyszly",
    ),
)
