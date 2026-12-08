# <Název projektu> — Tým XX

Jedna až dvě věty: co projekt dělá, pro koho a v jakém nástroji.

## Tým a role

| Role | Člen |
|---|---|
| Tech lead (architektura, konvence, review) | |
| Ingest interních dat | |
| Ingest externích dat | |
| Silver (čištění, datový slovník) | |
| DataOps a governance | |

## Stav

| Milník | Stav | Poznámka |
|---|---|---|
| 1 – <název milníku> | ✅ / 🟡 / ⬜ | |
| 2 – … | ⬜ | |

## Architektura

```mermaid
flowchart LR
    src[(<source>)] -- pl_bronze_load --> bronze[bronze_*]
    bronze -- nb_silver_transform --> silver[silver_*]
```

Jedna až dvě věty: proč tento nástroj (pipeline / notebook) a proč tento režim zápisu.

| Položka | Hodnota |
|---|---|
| Workspace (DEV) | `<workspace>` |
| Lakehouse | `lh_team_XX` |
| Vývojová větev | `dev` |

### Struktura repozitáře

```
fabric/
  lh_team_XX.Lakehouse/
  pl_bronze_load.DataPipeline/
  nb_bronze_validation.Notebook/
  nb_silver_transform.Notebook/
Templates/
CHANGELOG.md
README.md
```

Osobní pokusy a ukázky z výuky do `fabric/` na větvi `dev` nepatří.

### Konvence pojmenování

| Co | Pravidlo | Příklad |
|---|---|---|
| Notebook | `nb_<layer>_<action>` | `nb_silver_transform` |
| Pipeline | `pl_<layer>_<action>` | `pl_bronze_load` |
| Notebook pro načítání do Bronze | `nb_bronze_<zdroj>` | `nb_bronze_openmeteo` |
| Pipeline pro načítání do Bronze | `pl_bronze_<zdroj>` | `pl_bronze_openmeteo` |
| Tabulka | `<layer>_<source>`, malá písmena | `bronze_orders`, `silver_orders` |
| Sloupec | malá písmena, podtržítka | `order_id` |
| Technický sloupec | začíná `_`, časy v UTC | `_source`, `_ingested_at`, `_run_id`; u tabulky načítané víc než jednou i `_snapshot_date` |

## Ingest

### Datové zdroje a licence

| Zdroj | Typ | Odkaz | Licence | Jak často načítáme |
|---|---|---|---|---|
| Fabric SQL | interní | – | – | jednou |
| `<external source>` | externí | <URL> | <licence> | … |

U každého externího zdroje musí být licence a odkaz.

### Průběžný sběr a kapacita

| Zdroj | Interval | Proč tento interval |
|---|---|---|
| `<source>` | např. 1× denně | kompromis mezi detailem dat a spotřebou kapacity |

- Spotřeba kapacity: kolik CU spotřebuje jeden běh a jak to hlídáme.
- Údržba Delta tabulek: jak často slučujeme malé soubory.
- Co se načítá, je v tabulce `meta_ingest_config`; každé načtení je v logu `meta_ingest_log`.

## Datové vrstvy

### Bronze

- **Zdroj:** …
- **Nástroj:** pipeline / notebook a proč.
- **Režim:** do Bronze jen přidáváme, nic nepřepisujeme ani nemažeme. Opakovaný běh doplní jen to, co chybí. Jednorázový zdroj se znovu nenačte.
- **Změny:** žádné, data jsou kopie zdroje. Přidáváme jen technické sloupce.

Výjimky (jen technické převody typů):

| Zdrojová tabulka | Sloupec | Typ ve zdroji | Uloženo jako | Důvod |
|---|---|---|---|---|
| | | | | |

#### Kontrola počtů řádků

Notebook `nb_bronze_validation`, datum: YYYY-MM-DD.

| Zdrojová tabulka | Tabulka Bronze | Počet ve zdroji | Počet v Bronze | Rozdíl |
|---|---|---:|---:|---:|
| | | | | |

#### Odchylky od standardu Bronze

| Pravidlo | Co děláme jinak | Proč | Kdo z gildy schválil |
|---|---|---|---|
| `<B…>` | | | |

### Silver

Silver se řídí standardem gildy Silver: <odkaz na standard>.

#### Pravidla čištění

Společná pravidla (platí pro všechny tabulky):

- názvy sloupců malými písmeny s podtržítky,
- data jako `date` / `timestamp`, částky jako `decimal(p,s)`,
- řádky se nikdy tiše nezahazují: řádek, který nesplní pravidlo kvality, jde do karantény (viz Kvalita dat),
- technická chyba (nedostupný zdroj, chybějící tabulka) notebook zastaví.

Pravidla pro jednotlivé tabulky:

| Tabulka | Klíč | Převody typů | Chybějící hodnoty | Duplicity | Neplatné hodnoty |
|---|---|---|---|---|---|
| `silver_<table>` | `<key>` | … | co jsme našli → rozhodnutí | … | … |

#### Kvalita dat (DQ)

Řádek, který nesplní pravidlo, jde do tabulky `quarantine_<table>`, ne pryč.

| Pravidlo | Tabulka | Co kontroluje | Kam jde chybný řádek |
|---|---|---|---|
| `<rule_id>` | `silver_<table>` | např. klíč není prázdný | `quarantine_<table>` |

Výsledky posledního běhu: `<DQ report / tabulka s výsledky>`.

#### Volby, předpoklady a odchylky

- **Vybrané otázky DPP:** čísla otázek a proč.
- **Klíče mezi tabulkami:** jak se tabulky propojují.

| Typ | Co | Proč |
|---|---|---|
| volba / předpoklad / odchylka | např. data pokrývají jen 7 měsíců, recidivistu počítáme za celé období | |

## Bezpečnost a osobní údaje

- V kódu nejsou tajné údaje ani ID prostředí. Tajné údaje jsou uložené v Azure Key Vault.

### Klasifikace sloupců

| Tabulka | Sloupec | Třída (osobní / interní / veřejné) |
|---|---|---|
| | | |

### Matice rolí

| Role | Role ve workspace | Co vidí |
|---|---|---|
| např. analytik | Viewer | Silver bez osobních údajů |

### Maskování a pseudonymizace

Které sloupce se pseudonymizují nebo maskují, jak a jak jsme ověřili, že analytik osobní údaje nevidí.

## Použití AI

Které nástroje jsme použili, k čemu, a že tým výsledky ověřil.
