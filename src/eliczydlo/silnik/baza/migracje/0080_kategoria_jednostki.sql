-- Dane sprawozdania wpisane przez użytkownika: zatrudnienie, podpis i wielkości poprzedniego roku. Jeden wiersz na rok.
-- Każda grupa kolumn jest cała albo cała pusta, żeby nie powstała połowa podpisu ani połowa zatrudnienia.
CREATE TABLE sprawozdanie_dane (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  okres_obrotowy_id INTEGER NOT NULL UNIQUE REFERENCES okres_obrotowy (id),
  podpis_data TEXT,
  podpis_osoba_ksiag TEXT,
  podpis_kierownik TEXT,
  podpis_zarzad_jednoosobowy INTEGER CHECK (podpis_zarzad_jednoosobowy IN (0,1)),
  zatrudnienie TEXT,
  zatrudnienie_osoba TEXT,
  zatrudnienie_dzien TEXT,
  poprzedni_status TEXT CHECK (poprzedni_status IN ('MIKRO','MALA','SREDNIA','DUZA','POZOSTALA','INNA')),
  poprzedni_osoba TEXT,
  poprzedni_dzien TEXT,
  poprzedni_aktywa_gr INTEGER,
  poprzedni_przychody_gr INTEGER,
  poprzedni_zatrudnienie TEXT,
  utworzono TEXT NOT NULL,
  CHECK ((podpis_data IS NULL AND podpis_osoba_ksiag IS NULL AND podpis_kierownik IS NULL
          AND podpis_zarzad_jednoosobowy IS NULL)
      OR (podpis_data IS NOT NULL AND podpis_osoba_ksiag IS NOT NULL AND podpis_kierownik IS NOT NULL
          AND podpis_zarzad_jednoosobowy IS NOT NULL)),
  CHECK ((zatrudnienie IS NULL AND zatrudnienie_osoba IS NULL AND zatrudnienie_dzien IS NULL)
      OR (zatrudnienie IS NOT NULL AND zatrudnienie_osoba IS NOT NULL AND zatrudnienie_dzien IS NOT NULL)),
  CHECK ((poprzedni_status IS NULL AND poprzedni_osoba IS NULL AND poprzedni_dzien IS NULL)
      OR (poprzedni_status IS NOT NULL AND poprzedni_osoba IS NOT NULL AND poprzedni_dzien IS NOT NULL)),
  CHECK ((poprzedni_aktywa_gr IS NULL AND poprzedni_przychody_gr IS NULL AND poprzedni_zatrudnienie IS NULL)
      OR (poprzedni_aktywa_gr IS NOT NULL AND poprzedni_przychody_gr IS NOT NULL AND poprzedni_zatrudnienie IS NOT NULL))
) STRICT;
