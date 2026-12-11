# Templates

Šablony pro dokumentaci a kód projektu. Soubor zkopírujte, přejmenujte a vyplňte.

**Jazyk:** šablony a vše, co z nich vznikne, píšeme **česky**:
README, changelog a notebooky (markdown buňky, komentáře, logy a chybové hlášky).
Technické názvy zůstávají anglicky: názvy tabulek, sloupců, notebooků, pipeline, proměnných a položek ve Fabric.
V changelogu zůstávají anglicky i prvky, které určuje standard: nadpis `# Changelog`, skupiny změn a `**Breaking:**`.

| Šablona | Výsledný soubor | Účel |
|---|---|---|
| [`README_template.md`](README_template.md) | `README.md` v kořeni repozitáře | Popis projektu, prostředí, vrstvy a tým |
| [`CHANGELOG_template.md`](CHANGELOG_template.md) | `CHANGELOG.md` v kořeni repozitáře | Historie verzí podle [Common Changelog](https://common-changelog.org/) |
| [`notebook_template.ipynb`](notebook_template.ipynb) | `nb_<layer>_<action>.Notebook` ve Fabric | Python notebook v pořadí importy → parametry → příprava → zpracování → souhrn |
| [`notebook_silver_transform_template.ipynb`](notebook_silver_transform_template.ipynb) | `nb_silver_<entity>` ve Fabric | Bronze → Silver pro jednu entitu; zahrnuje model, DQ, karanténu, PII, historii a idempotentní zápis |

## README

Píše se česky. Krátce: tabulky a odrážky, žádné vyprávění historie
(historie patří do changelogu a commitů). Sekce v tomto pořadí:

| Sekce | Obsah |
|---|---|
| Název + úvod | Název projektu, číslo týmu, jedna až dvě věty |
| Tým a role | Tabulka rolí |
| Stav | Jeden řádek na milník: ✅ hotovo, 🟡 rozpracováno, ⬜ nezačato |
| Architektura | Mermaid diagram toku dat, proč tento nástroj a režim zápisu, prostředí (workspace, Lakehouse, větev) |
| ↳ Struktura repozitáře | Strom složky `fabric/` a soubory v kořeni |
| ↳ Konvence pojmenování | Pravidla pojmenování. Pro načítání do Bronze používejte `nb_bronze_<zdroj>` pro notebook a `pl_bronze_<zdroj>` pro pipeline. |
| Ingest | Odkud a jak často data načítáme |
| ↳ Datové zdroje a licence | Každý zdroj s odkazem, licencí a frekvencí načítání |
| ↳ Průběžný sběr a kapacita | Intervaly načítání, jejich zdůvodnění spotřebou kapacity, konfigurace a log ingestu |
| Datové vrstvy | Jedna podsekce na vrstvu (Bronze, Silver) |
| ↳ Bronze | Zdroj, nástroj, režim, výjimky; pod ním kontrola počtů řádků a odchylky od standardu Bronze |
| ↳ Silver | Odkaz na standard gildy Silver; pod ním pravidla čištění, kvalita dat (DQ) s karanténou a volby, předpoklady a odchylky (vybrané otázky DPP, klíče, kde data nestačí) |
| Bezpečnost a osobní údaje | Tajné údaje; pod ním klasifikace sloupců, matice rolí, maskování a pseudonymizace |
| Použití AI | Nástroje, k čemu je tým použil a jak výsledky ověřil |

Model, katalog tabulek a definice pojmů Silver určuje standard gildy Silver. README je neopakuje, uvádí jen volby a odchylky týmu.

## CHANGELOG

Changelog přesně dodržuje [Common Changelog](https://common-changelog.org/).
Prvky standardu (nadpis `# Changelog`, skupiny `Changed`, `Added`, `Removed`, `Fixed` a `**Breaking:**`) zůstávají anglicky.
Popisy změn a oznámení píšeme česky.
Šablona ukazuje všechny povolené prvky. Co nepotřebujete, smažte.

**Kdy ho upravit:** při běžné práci changelog neupravujte. Jednou za vydání přidá jeden člověk
záznam nové verze v jednom commitu vydání (např. `Release 1.1.0`). Hashe vezme z commitů, které vypíše
`git log v<previous>..HEAD --oneline`. Pak změny sloučí do `main` a merge commit označí tagem
`v<version>`. Commit nemůže obsahovat vlastní hash, proto se záznam píše až po commitu práce.

### Předpoklady

- Soubor se jmenuje `CHANGELOG.md` a začíná nadpisem `# Changelog`.
- Každá vydaná verze má git tag ve formátu [SemVer](https://semver.org/), např. `v1.0.0`.
  Changelog commitněte dřív, než vytvoříte tag.

### Verze

- Nadpis verze: `## [VERSION] - YYYY-MM-DD`, verze bez `v`, datum podle ISO 8601.
- Verze jsou seřazené podle SemVer, nejnovější nahoře.
- Odkaz na verzi je definice odkazu na konci souboru:
  `[1.0.0]: https://github.com/<owner>/<repo>/releases/tag/v1.0.0`.
- Pod nadpisem verze smí být jen:
  1. jedna nebo více skupin změn, nebo
  2. jedno oznámení a za ním žádná nebo více skupin změn.

### Oznámení

- Jedna věta kurzívou, nejvýš jedna na verzi.
- Použití: první vydání, odkaz na návod k přechodu, stažené vydání, vydání bez změn.
- Příklady:
  - `_První vydání._`
  - `_Při přechodu na tuto verzi si přečtěte [`UPGRADING.md`](UPGRADING.md)._`
  - `_Toto vydání se kvůli problému s kvalitou dat nikdy nenasadilo (#123)._`

### Skupiny změn

Nadpis `### <group>`, jen tyto čtyři a jen v tomto pořadí:

| Skupina | Co sem patří |
|---|---|
| `Changed` | Změny existující funkčnosti (včetně označení jako zastaralé) |
| `Added` | Nová funkčnost |
| `Removed` | Odstraněná funkčnost |
| `Fixed` | Opravy chyb |

Pod nadpisem je jen nečíslovaný seznam. Prázdné skupiny vynechte.

### Změna

Jeden řádek: **změna → odkazy → autoři**.

```markdown
- Přidat tabulku `silver_orders` ([#12](https://github.com/<owner>/<repo>/pull/12)) (Jana Nováková)
```

- Začíná slovesem v infinitivu (odpovídá anglickému imperativu): `Přidat`, `Opravit`, `Odstranit`, `Zvýšit`, `Zdokumentovat`, `Refaktorovat`, ….
- Změna musí dávat smysl i bez nadpisu skupiny (`Přidat tabulku silver_orders`, ne `Tabulka silver_orders`).
- **Odkazy:** v závorce odkaz na commit (povinný) nebo na PR / issue (když existuje).
  Odkazy stejného typu oddělte čárkou: `(#1, #2)`. Když jsou víc než dva, uveďte jen nejlepší výchozí bod (spíš PR než issue).
  - commit: ``([`53bd922`](https://github.com/<owner>/<repo>/commit/53bd922))``
  - PR / issue: `([#194](https://github.com/<owner>/<repo>/pull/194))`
- **Autoři:** v samostatné závorce za odkazy, oddělení čárkou: `(Jana Nováková, Jan Novák)`.
  Uveďte celé jméno, které autor používá, ne uživatelské jméno v gitu.
- **Nekompatibilní změna:** prefix `**Breaking:**`, vždy první ve skupině.
- Pořadí ve skupině: nekompatibilní → podle důležitosti → nejnovější první.

### Co je zakázané

- Sekce `Unreleased`.
- Jiné skupiny než čtyři výše (žádné `Deprecated`, žádné `Security`; bezpečnostní opravy patří do `Fixed`).
- Značka `[YANKED]` v nadpisu (místo ní použijte oznámení).
- Zkopírovaný `git log` nebo styl Conventional Commits (`feat:`, `fix:`).
- Jiný obsah verze než oznámení a skupiny změn.

### Co vynechat

Změny dotfiles (`.gitignore`, `.github/`), formátování dokumentace, drobné změny stylu kódu
a změny, které se navzájem ruší (reverty). Refaktoring a nová dokumentace do changelogu patří.

## Notebook

Píše se česky: markdown buňky, komentáře v kódu, logy a chybové hlášky. Názvy proměnných, tabulek a funkcí zůstávají anglicky.
Obecná šablona pro každý Python notebook (transformace, kontrola, profilování). Kódové buňky obsahují jen zástupné komentáře. Sekce:

| Sekce | Obsah |
|---|---|
| Hlavička | Účel, vrstva, vstup, výstup, co ho spouští, vlastník, jak ho spustit |
| 1. Importy | Všechny importy, před buňkou parametrů (jinak Ruff hlásí E402) |
| 2. Parametry | Buňka parametrů: hodnoty, které se mění mezi běhy nebo prostředími |
| 3. Příprava | Konfigurace, připojení; ID se zjistí až za běhu |
| 4. Zpracování | Vlastní logika notebooku v tolika buňkách, kolik je potřeba; při jakémkoli problému v datech vyhodit chybu |
| 5. Souhrn | Co notebook udělal; `notebook.exit`, když ho spouští pipeline |

**Jak ji použít:** ve Fabric workspace zvolte *Import* → *Notebook* → *From this computer*, vyberte
`notebook_template.ipynb`, přejmenujte ho na `nb_<layer>_<action>`, připojte Lakehouse a vyplňte ho.
Commitněte ho přes *Source control*; Fabric ho uloží do `fabric/` jako `<name>.Notebook/notebook-content.py`.
Notebooky nevytvářejte kopírováním složek `.Notebook` v repozitáři.

**Silver transformace:** pro převod Bronze → Silver použijte specializovanou
[`notebook_silver_transform_template.ipynb`](notebook_silver_transform_template.ipynb). Jeden notebook
zaměřte na jednu Silver entitu s výslovně uvedeným zrnem a klíčem. Doplňte pravidla konkrétní entity
ze standardu Silver, slovníku a datového modelu guildy.
