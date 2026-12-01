# Templates

Templates for project documentation and code. Copy the file, rename it and fill it in.

**Language:** all templates and everything created from them are in **English**:
the README, the changelog and notebooks (markdown cells, comments, log and error messages).

| Template | Resulting file | Purpose |
|---|---|---|
| [`README_template.md`](README_template.md) | `README.md` in the repository root | Project description, environment, layers and team |
| [`CHANGELOG_template.md`](CHANGELOG_template.md) | `CHANGELOG.md` in the repository root | Version history following [Common Changelog](https://common-changelog.org/) |
| [`notebook_template.ipynb`](notebook_template.ipynb) | `nb_<layer>_<action>.Notebook` in Fabric | Python notebook structured as parameters → setup → processing → log |

## README

Written in English. Keep it short: tables and bullet points, no prose history
(history belongs in the changelog and commits). Sections, in this order:

| Section | Content |
|---|---|
| Title + intro | Project name, team number, one or two sentences |
| Team | Role table |
| Status | One row per milestone: ✅ done, 🟡 in progress, ⬜ not started |
| Environment | Workspace, Lakehouse, source, development branch |
| Architecture | Mermaid diagram of the data flow + why this tool and write mode |
| Repository structure | Folder tree of `fabric/` and the root files |
| Conventions | Naming rules |
| Data layers | One subsection per layer (Bronze, Silver, later Gold) with its rules and validation |
| Security | Secrets, personal data, roles |
| Use of AI | Tools, what they were used for, how the team verified the results |

## CHANGELOG

Written in English. The changelog strictly follows [Common Changelog](https://common-changelog.org/).
The template shows every allowed element. Delete what you do not need.

**When to update it:** do not touch the changelog during normal work. Once per release, one person
adds the new version entry in a single release commit (e.g. `Release 1.1.0`), using the commits listed by
`git log v<previous>..HEAD --oneline` for the hashes, then merges to `main` and tags the merge commit
`v<version>`. A commit cannot contain its own hash, which is why the entry is written only after the work is
committed.

### Prerequisites

- The file is named `CHANGELOG.md` and starts with the heading `# Changelog`.
- Every released version has a git tag in [SemVer](https://semver.org/) format, e.g. `v1.0.0`.
  Commit the changelog before you create the tag.

### Versions

- Version heading: `## [VERSION] - YYYY-MM-DD`, version without `v`, date in ISO 8601.
- Versions are sorted latest first by SemVer.
- The version link is a reference definition at the end of the file:
  `[1.0.0]: https://github.com/<owner>/<repo>/releases/tag/v1.0.0`.
- Under a version heading there may only be:
  1. one or more change groups, or
  2. one notice followed by zero or more change groups.

### Notice

- One sentence in italics, at most one per version.
- Use it for: the first release, a link to an upgrade guide, a yanked release, a release without changes.
- Examples:
  - `_First release._`
  - `_If you are upgrading: please see [`UPGRADING.md`](UPGRADING.md)._`
  - `_This release was never deployed due to a data quality issue (#123)._`

### Change groups

Heading `### <group>`, only these four and only in this order:

| Group | What belongs here |
|---|---|
| `Changed` | Changes in existing functionality (including deprecations) |
| `Added` | New functionality |
| `Removed` | Removed functionality |
| `Fixed` | Bug fixes |

Under the heading there is only an unnumbered list. Leave out empty groups.

### Change

One line: **change → references → authors**.

```markdown
- Add `silver_orders` table ([#12](https://github.com/<owner>/<repo>/pull/12)) (Jane Doe)
```

- Imperative mood, starts with a verb: `Add`, `Fix`, `Remove`, `Bump`, `Document`, `Refactor`, ….
- The change must make sense without the group heading (`Support CentOS`, not `Support of CentOS`).
- **References:** in parentheses, a link to the commit (required) or to the PR / issue (when available).
  Separate references of one type with a comma: `(#1, #2)`. With more than two, give only the best starting point (the PR rather than the issue).
  - commit: ``([`53bd922`](https://github.com/<owner>/<repo>/commit/53bd922))``
  - PR / issue: `([#194](https://github.com/<owner>/<repo>/pull/194))`
- **Authors:** in separate parentheses after the references, comma-separated: `(Jane Doe, John Smith)`.
  Use the author's preferred full name, not the git username.
- **Breaking change:** prefix `**Breaking:**`, always first in the group.
- Order within a group: breaking → by importance → latest first.

### Not allowed

- An `Unreleased` section.
- Groups other than the four above (no `Deprecated`, no `Security`; security fixes go to `Fixed`).
- A `[YANKED]` tag in the heading (use a notice instead).
- A copied `git log` or Conventional Commits style (`feat:`, `fix:`).
- Any version content other than a notice and change groups.

### What to leave out

Changes to dotfiles (`.gitignore`, `.github/`), documentation formatting, minor code style changes
and changes that cancel each other out (reverts). Refactoring and new documentation do belong in the changelog.

## Notebook

Written in English: markdown cells, code comments, log and error messages.
A generic template for every Python notebook (transform, validation, profiling). The code cells contain only placeholder comments. Sections:

| Section | Content |
|---|---|
| Header | Purpose, layer, input, output, triggered by, owner, how to run |
| 1. Parameters | Parameter cell: values that change between runs or environments |
| 2. Setup | Imports, configuration, connections; IDs resolved at run time |
| 3. Run | The notebook's own logic, in as many cells as needed; raise an error on any data problem |
| 4. Summary | What the notebook did; `notebook.exit` when a pipeline runs it |

**How to use it:** in the Fabric workspace choose *Import* → *Notebook* → *From this computer*, select
`notebook_template.ipynb`, rename it to `nb_<layer>_<action>`, attach the Lakehouse and fill it in.
Commit it through *Source control*; Fabric stores it in `fabric/` as `<name>.Notebook/notebook-content.py`.
Do not create notebooks by copying `.Notebook` folders in the repository.
