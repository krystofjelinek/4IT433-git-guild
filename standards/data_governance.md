# Data governance – Pražská doprava (DPP)

> Návrh pravidel pro správu dat, klasifikaci, ochranu osobních údajů (PII), správu tajemství, kvalitu dat a přístupy v Microsoft Fabric. Projekt používá vrstvy Bronze a Silver, povolené nástroje bez distribuovaného výpočetního enginu a sdílenou kapacitu F8.

## 1. Klasifikace datových sloupců

- **Osobní (PII):** údaje umožňující identifikaci osoby. Považují se za reálné PII; například jméno, příjmení, e-mail, adresa, datum narození, doklad, telefon nebo identifikátory cestujících a uživatelů.
- **Interní:** provozní data DPP a systémů, například ID případů kontrol, pohledávek, plateb, reklamací, vratek, vymáhání, podnětů, prodejů jízdenek, relací a událostí v aplikaci nebo jejich stavy.
- **Veřejné:** veřejná data a číselníky, například GTFS, zastávky PID, Golemio, Open-Meteo, svátky, ČSÚ a opendata.praha.eu.
- **Git workflow:** katalog, klasifikace a slovník se verzují v repozitáři (například v `docs/`). Změny se připravují ve větvi `dev` a přes Pull Request s code review se dostávají do `main`.

## 2. Ochrana osobních údajů a pseudonymizace

- **Bronze:** věrná kopie zdroje v režimu append-only. Každá bronze tabulka má v každém řádku vyplněné technické sloupce `_source`, `_ingested_at` a `_run_id`; tabulka načítaná víc než jednou má navíc vyplněný `_snapshot_date`. Časy jsou v UTC. `_observed_at` standard Bronze nevyžaduje. Přístup je omezen na oprávněné role; role Viewer sama o sobě nezaručuje skrytí Bronze.
- **Silver:** transformace probíhají v Python notebooku s běžnými Python knihovnami. Citlivé PII se pseudonymizuje (například hashováním se solí pro zachování vazeb mezi tabulkami), případně se omezí nebo zamaskuje tak, aby analytik citlivé osobní údaje neviděl.
- **Validace:** ověřuje se, že PII nejsou v Silver nekontrolovaně vystavené.

## 3. Správa tajemství a bezpečnost

- Hesla, API klíče, tokeny, connection stringy ani soli se neukládají do kódu, notebooků, parametrů pipeline ani Gitu.
- Konfigurační a citlivé hodnoty potřebné v notebooku se spravují ve **Fabric Variable Library**; pro přístup ke zdrojům se používají také **Fabric connections**. Oprávnění k Variable Library se omezí na důvěryhodné členy týmu. Variable Library může být synchronizována s Gitem včetně hodnot, proto knihovnu s reálnými tajemstvími necommitujte ani nesynchronizujte do repozitáře.
- **AI asistenti:** jsou povoleni pouze mimo Fabric (v prohlížeči nebo editoru); Copilot přímo ve Fabricu je zakázán. Použití AI se zaznamená v `README.md` a tým odpovídá za výsledný kód.

## 4. Kvalita dat, logování a kapacita

- Bronze data nefiltruje, nečistí ani nemaže. Případné vynucené úpravy typů při načtení se zdokumentují. Deduplikace, kontrola typů a klíčů, logická a časová konzistence a karanténa vadných dat patří do Silver.
- Každý běh se loguje: čas, stav, počty řádků a chyby. Sleduje se čerstvost a úplnost podle SLO.
- Používají se pouze povolené nástroje: Copy job, pipeline, Python notebook s běžnými Python knihovnami a SQL analytics endpoint.
- Zakázané jsou distribuované výpočetní enginy, Real-Time Intelligence, průběžné stahování a plány častější než jednou denně nebo spouštěné ve fázi TEST. Dodržuje se limit kapacity přibližně 5 % denně.

## 5. Role, přístupy a odpovědnosti

| Role | Workspace role / oprávnění | Bronze | Silver | Hlavní odpovědnost |
| --- | --- | --- | --- | --- |
| Data Engineer / Vývojář | Contributor / Member | Čtení a zápis | Čtení a zápis | Ingest, transformace v Pythonu a správa tabulek |
| DataOps & Governance | Member / Admin | Čtení (audit / DQ) | Čtení a metadata | DQ pravidla, logování, kapacita, oprávnění a katalog |
| Analytik DPP / Konzument | Viewer / SQL oprávnění | Bez přístupu | Pouze čtení (`SELECT`) | Dotazy nad vyčištěnými a pseudonymizovanými daty |

**Oddělení přístupu k vrstvám.** Přístup analytiků k Bronze se nastavuje samostatně pro každou tabulku s prefixem `bronze_`; role Viewer sama nestačí, protože výchozí role lakehouse může udělit přístup ke všem tabulkám. Preferovaná varianta je OneLake security: odebrat nebo upravit `DefaultReader` a vytvořit roli, která analytikům udělí přístup jen k povoleným tabulkám `silver_*`. OneLake security přístup pouze uděluje, nemá explicitní `DENY`. SQL analytics endpoint musí být v režimu **User's identity**, aby uplatňoval pravidla OneLake. Uživatelé s rolemi Admin, Member nebo Contributor mají širší přístup přes workspace. Alternativně lze použít SQL `DENY SELECT` pro každou tabulku `bronze_*`, pokud jsou analytici omezeni výhradně na SQL analytics endpoint v režimu **Delegated identity**; SQL oprávnění se v režimu **User's identity** ignorují a nevztahují se na přímý přístup přes OneLake. Změna režimu endpointu může dočasně přerušit dotazy a odstranit SQL objekty, proto se před změnou ověří používané endpointy a přístupové cesty.

## 6. Dokumentace Silver

Pro vrstvu Silver se udržuje datový slovník, popisy v OneLake catalogu, lineage a datové kontrakty.
