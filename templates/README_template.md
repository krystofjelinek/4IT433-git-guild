# <Project name> — Team XX

One or two sentences: what the project does, for whom and in which tool.

## Team

| Role | Member |
|---|---|
| Tech lead (architecture, conventions, review) | |
| Internal data ingest | |
| External data ingest | |
| Silver (cleaning, data dictionary) | |
| DataOps and governance | |

## Status

| Milestone | Status | Note |
|---|---|---|
| 1 – <milestone name> | ✅ / 🟡 / ⬜ | |
| 2 – … | ⬜ | |

## Environment

| Item | Value |
|---|---|
| Workspace (DEV) | `<workspace>` |
| Lakehouse | `lh_team_XX` |
| Source (workspace / database / schema) | `<workspace>` / `<database>` / `<schema>` |
| Development branch | `dev` |

## Architecture

```mermaid
flowchart LR
    src[(<source>)] -- pl_bronze_load --> bronze[bronze_*]
    bronze -- nb_silver_transform --> silver[silver_*]
```

One or two sentences: why this tool (pipeline / notebook) and why this write mode.

## Repository structure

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

Personal experiments and class demos do not belong in `fabric/` on the `dev` branch.

## Conventions

| What | Rule | Example |
|---|---|---|
| Notebook | `nb_<layer>_<action>` | `nb_silver_transform` |
| Pipeline | `pl_<layer>_<action>` | `pl_bronze_load` |
| Table | `<layer>_<source>`, lowercase | `bronze_orders`, `silver_orders` |
| Column | lowercase, underscores | `order_id` |
| Technical column | starts with `_`, times in UTC | `_loaded_at` |

## Data layers

### Bronze

- **Source:** …
- **Tool:** pipeline / notebook, and why.
- **Mode:** full load, Overwrite. A repeated run creates no duplicates because …
- **Changes:** none, only `_loaded_at`.

Exceptions (technical type conversions only):

| Source table | Column | Source type | Stored as | Reason |
|---|---|---|---|---|
| | | | | |

Validation (`nb_bronze_validation`, date: YYYY-MM-DD):

| Source table | Bronze table | Source count | Bronze count | Difference |
|---|---|---:|---:|---:|
| | | | | |

### Silver

Common rules (apply to all tables):

- column names lowercase with underscores,
- dates as `date` / `timestamp`, amounts as `decimal(p,s)`,
- rows are never dropped silently; on a data problem the notebook fails.

Rules per table:

| Table | Key | Type conversions | Missing values | Duplicates | Invalid values |
|---|---|---|---|---|---|
| `silver_<table>` | `<key>` | … | what was found → decision | … | … |

## Security

- No secrets or environment IDs in code. Secrets are stored in Azure Key Vault.
- Personal data: which columns, and how they are handled.
- Who has which role in the workspace.

## Use of AI

Which tools were used, for what, and that the team verified the results.
