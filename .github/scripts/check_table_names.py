"""Kontrola názvů tabulek v notebooch Fabricu (T8, GitHub Actions).

Projde všechny notebook-content.py ve složce s Fabric položkami a najde místa,
kde notebook vytváří nebo zapisuje tabulku:

  Python API         .saveAsTable("x"), .toTable("x"), .tableName("x"),
                     .save("Tables/x"), write_deltalake(".../Tables/x", data),
                     SQL API .sql("CREATE TABLE x ...")
  SQL buňky (%%sql)  CREATE [OR REPLACE] TABLE x, CREATE MATERIALIZED LAKE VIEW x

U každého názvu ověří:
  1. začíná povoleným prefixem vrstvy (bronze_, silver_, ...),
  2. odpovídá vzoru názvu (malá písmena, číslice, podtržítka).

Název se vyhodnocuje staticky z kódu, data se nečtou:
  * řetězec "bronze_x"                       → ověří se celý,
  * f-string f"silver_{name}"                 → ověří se pevný začátek,
  * proměnná target = f"bronze_{t}"           → dohledá se přiřazení ve stejném souboru,
  * cokoli jiného (parametr, výsledek funkce) → nejde ověřit, hlásí se varování
                                                (v režimu strict jako chyba).

Výjimka: na stejný nebo předchozí řádek napište komentář
    # allow-table-name: <důvod>       (Python)
    -- allow-table-name: <důvod>      (SQL)
Důvod je povinný. Výjimku musí schválit guilda (viz standard).

Použití:  python .github/scripts/check_table_names.py [--config .github/pr-checks.toml] [--strict]
"""
import argparse
import ast
import csv
import re
from dataclasses import dataclass
from pathlib import Path

from _report import Finding, die, load_config, report, repo_relative

WRITE_METHODS = {"saveAsTable", "toTable", "tableName"}
EXCEPTION_RE = re.compile(r"(?:#|--)\s*allow-table-name\s*:?\s*(.*)$", re.IGNORECASE)
NAME_TOKEN = r"(`[^`]+`|\[[^\]]+\]|[\w.`\[\]{}…]+)"
SQL_CREATE_RE = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:EXTERNAL\s+)?"
    r"(?:TABLE|MATERIALIZED\s+LAKE\s+VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?" + NAME_TOKEN,
    re.IGNORECASE,
)


@dataclass
class Candidate:
    """Jeden nalezený zápis do tabulky."""
    line: int
    kind: str                 # "literal" | "prefix" | "unknown"
    value: str                # celý název, pevný začátek nebo popis výrazu
    origin: str               # čím se tabulka zapisuje (pro hlášení)


# ---------------------------------------------------------------- názvy

def normalize(name: str) -> str:
    """lakehouse.dbo.`bronze_x` → bronze_x"""
    name = name.strip().strip(";,()")
    name = name.replace("`", "").replace("[", "").replace("]", "").replace('"', "")
    return name.split(".")[-1]


def table_from_path(path: str) -> str:
    """Cesta k tabulce, včetně OneLake URL, → název tabulky."""
    path = path.rstrip("/")
    tables_marker = re.search(r"(?:^|/)Tables/", path, re.IGNORECASE)
    if tables_marker:
        path = path[tables_marker.end():]
    return path.split("/")[-1]


def delta_path_expression(node: ast.AST, assigns: dict[str, list[ast.AST]],
                          seen: frozenset[str] = frozenset()) -> str:
    """Složí známé části cesty a označí části zjišťované až za běhu."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return (delta_path_expression(node.left, assigns, seen)
                + delta_path_expression(node.right, assigns, seen))
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value if isinstance(part, ast.Constant)
            else delta_path_expression(part.value, assigns, seen)
            if isinstance(part, ast.FormattedValue) and part.conversion == -1 and part.format_spec is None
            else "{…}"
            for part in node.values
        )
    if isinstance(node, ast.Name) and node.id in assigns and node.id not in seen:
        paths = {delta_path_expression(value, assigns, seen | {node.id})
                 for value in assigns[node.id]}
        if len(paths) == 1:
            return paths.pop()
    return "{…}"


def delta_table_path_candidate(node: ast.AST, assigns: dict[str, list[ast.AST]],
                               line: int) -> Candidate:
    """Vytvoří kandidáta pro write_deltalake; z cesty vyčte statický prefix/název."""
    lit = literal_prefix(node)
    if lit:
        kind, path = lit
        if not re.search(r"(?:^|/)Tables/", path, re.IGNORECASE):
            return Candidate(line, "unknown", path, "write_deltalake() cesta")
        name = table_from_path(path)
        if kind == "prefix":
            return Candidate(line, "prefix", name.split("{…}")[0], "write_deltalake()")
        return Candidate(line, "literal", name, "write_deltalake()")
    if isinstance(node, ast.Name) and node.id in assigns:
        candidates = [delta_table_path_candidate(value, assigns, line) for value in assigns[node.id]]
        if candidates and all(c.kind != "unknown" for c in candidates):
            return candidates[0]
        return Candidate(line, "unknown", node.id, "write_deltalake() cesta")
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        path = delta_path_expression(node, assigns)
        if re.search(r"(?:^|/)Tables/", path, re.IGNORECASE):
            name = table_from_path(path)
            prefix = name.split("{…}")[0]
            if prefix:
                kind = "prefix" if "{…}" in name else "literal"
                return Candidate(line, kind, prefix, "write_deltalake()")
    return resolve(node, assigns, line, "write_deltalake()")[0]


# ---------------------------------------------------------------- Python (AST)

def literal_prefix(node: ast.AST) -> tuple[str, str] | None:
    """Vrátí (kind, hodnota) pro řetězec nebo f-string, jinak None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return "literal", node.value
    if isinstance(node, ast.JoinedStr):
        if all(isinstance(p, ast.Constant) for p in node.values):
            return "literal", "".join(p.value for p in node.values)
        prefix = ""
        for part in node.values:
            if not isinstance(part, ast.Constant):
                break
            prefix += part.value
        return "prefix", prefix
    return None


def collect_assignments(tree: ast.AST) -> dict[str, list[ast.AST]]:
    assigns: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigns.setdefault(target.id, []).append(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
            assigns.setdefault(node.target.id, []).append(node.value)
    return assigns


def resolve(node: ast.AST, assigns: dict[str, list[ast.AST]], line: int, origin: str) -> list[Candidate]:
    lit = literal_prefix(node)
    if lit:
        kind, value = lit
        return [Candidate(line, kind, value, origin)]
    if isinstance(node, ast.Name) and node.id in assigns:
        out = []
        for value in assigns[node.id]:
            lit = literal_prefix(value)
            if not lit:
                return [Candidate(line, "unknown", node.id, origin)]
            out.append(Candidate(line, lit[0], lit[1], f"{origin} přes proměnnou {node.id}"))
        return out
    return [Candidate(line, "unknown", ast.unparse(node), origin)]


def scan_python(tree: ast.AST) -> list[Candidate]:
    assigns = collect_assignments(tree)
    found: list[Candidate] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "write_deltalake":
            line = node.lineno
            path_arg = node.args[0] if node.args else next(
                (k.value for k in node.keywords if k.arg in ("table_or_uri", "table_uri", "path")), None)
            if path_arg is not None:
                found.append(delta_table_path_candidate(path_arg, assigns, line))
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        method = node.func.attr
        line = node.func.end_lineno or node.lineno   # řádek s .saveAsTable(), ne začátek řetězu
        arg = node.args[0] if node.args else next(
            (k.value for k in node.keywords if k.arg in ("name", "tableName", "path")), None)
        if arg is None:
            continue

        if method == "write_deltalake":
            found.append(delta_table_path_candidate(arg, assigns, line))

        elif method in WRITE_METHODS:
            found += resolve(arg, assigns, line, f".{method}()")

        elif method == "save":
            lit = literal_prefix(arg)
            if lit and lit[1].startswith("Tables/"):
                kind, value = lit
                found.append(Candidate(line, kind, table_from_path(value) if kind == "literal"
                                       else value[len("Tables/"):].split("/")[-1], '.save("Tables/...")'))

        elif method == "sql":
            lit = literal_prefix(arg)
            if lit and lit[0] == "literal":
                for m in SQL_CREATE_RE.finditer(lit[1]):
                    found.append(Candidate(line, "literal", normalize(m.group(1)), "Python SQL API .sql(CREATE ...)"))
            elif isinstance(arg, ast.JoinedStr):
                text = "".join(p.value if isinstance(p, ast.Constant) else "{…}" for p in arg.values)
                for m in SQL_CREATE_RE.finditer(text):
                    name = normalize(m.group(1))
                    kind = "prefix" if "{…}" in name else "literal"
                    found.append(Candidate(line, kind, name.split("{…}")[0], "Python SQL API .sql(f\"CREATE ...\")"))
    return found


def scan_regex_fallback(text: str) -> list[Candidate]:
    """Pro soubory, které nejdou zparsovat (syntaktickou chybu nahlásí lint)."""
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        for m in re.finditer(r"\.(saveAsTable|toTable|tableName)\(\s*[\"']([^\"']+)[\"']", line):
            found.append(Candidate(i, "literal", m.group(2), f".{m.group(1)}()"))
        for m in re.finditer(r"\bwrite_deltalake\(\s*[\"']([^\"']+)[\"']", line):
            path = m.group(1)
            if re.search(r"(?:^|/)Tables/", path, re.IGNORECASE):
                found.append(Candidate(i, "literal", table_from_path(path), "write_deltalake()"))
    return found


# ---------------------------------------------------------------- SQL buňky

def bronze_config_rows(tree: ast.AST):
    """Přečte řádky z CONFIG_CSV bez spuštění notebooku."""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "CONFIG_CSV" for target in node.targets):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for row in csv.DictReader(node.value.value.strip().splitlines(), delimiter=";"):
                yield node.lineno, row


def scan_bronze_config_targets(tree: ast.AST) -> list[Candidate]:
    found = []
    for line, row in bronze_config_rows(tree):
        name = (row.get("target") or "").strip()
        if name and not name.lower().startswith("files/"):
            found.append(Candidate(line, "literal", name, "CONFIG_CSV: target"))
    return found


def azure_config_targets(tree: ast.AST, config_tree: ast.AST) -> list[str]:
    """Ověří řetězec přiřazení pro Azure SQL a dohledá jeho cíle v CSV."""
    expected = (
        'NOTEBOOK = "nb_bronze_azuresql"',
        "config = shared.sources(NOTEBOOK, active_only=False)",
        't = tables[item["source_code"]]',
        'row, source_code = t["row"], item["source_code"]',
        'table_name = row["target"]',
        'bronze_path = f"{shared.tables_root}/{table_name}"',
    )
    assigns = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)]
    statements = {ast.dump(node) for node in assigns}
    if any(ast.dump(ast.parse(sample).body[0]) not in statements for sample in expected):
        return []
    if not any(
        len(node.targets) == 1 and ast.unparse(node.targets[0]) == "tables[row['source_code']]"
        and isinstance(node.value, ast.Dict)
        and any(
            isinstance(key, ast.Constant) and key.value == "row"
            and isinstance(value, ast.Name) and value.id == "row"
            for key, value in zip(node.value.keys, node.value.values)
        )
        for node in assigns
    ):
        return []
    return [(row.get("target") or "").strip() for _, row in bronze_config_rows(config_tree)
            if row.get("loaded_by") == "nb_bronze_azuresql"]


def scan_sql_cells(lines: list[str]) -> list[Candidate]:
    """Fabric ukládá SQL buňky jako řádky '# MAGIC ...'."""
    found = []
    for i, line in enumerate(lines, 1):
        if line.startswith("# MAGIC"):
            sql = line[len("# MAGIC"):]
            for m in SQL_CREATE_RE.finditer(sql):
                found.append(Candidate(i, "literal", normalize(m.group(1)), "SQL buňka CREATE"))
    return found


# ---------------------------------------------------------------- vyhodnocení

def exception_for(lines: list[str], line: int) -> str | None:
    for idx in (line - 1, line - 2):
        if 0 <= idx < len(lines):
            m = EXCEPTION_RE.search(lines[idx])
            if m:
                return m.group(1).strip()
    return None


def evaluate(c: Candidate, prefixes: list[str], pattern: re.Pattern, rel: str,
             lines: list[str]) -> tuple[Finding | None, str | None]:
    reason = exception_for(lines, c.line)
    if reason is not None:
        if not reason:
            return Finding("error", "Výjimka allow-table-name nemá uvedený důvod.", rel, c.line), None
        return None, f"{rel}:{c.line}  {c.value or c.origin}  (výjimka: {reason})"

    allowed = ", ".join(prefixes)
    if c.kind == "unknown":
        return Finding("warning",
                       f"Název tabulky v {c.origin} je výraz `{c.value}`, nejde ověřit staticky. "
                       f"Použijte řetězec nebo f-string začínající prefixem ({allowed}).", rel, c.line), None

    name = normalize(c.value)          # lakehouse.dbo.silver_x → silver_x
    shown = name if c.kind == "literal" else f"{name}…"

    if c.kind == "literal" and not pattern.match(name):
        return Finding("error",
                       f"Tabulka `{name}` ({c.origin}) porušuje konvenci názvu: "
                       f"jen malá písmena, číslice a podtržítka.", rel, c.line), None

    if not name.startswith(tuple(prefixes)):
        return Finding("error",
                       f"Tabulka `{shown}` ({c.origin}) nemá povolený prefix vrstvy. Povolené: {allowed}.",
                       rel, c.line), None

    suffix = "" if c.kind == "literal" else "  (ověřen pevný začátek)"
    return None, f"{rel}:{c.line}  {shown}  {c.origin}{suffix}"


def scan_shared_bronze_names(path: Path) -> dict[str, str]:
    """Vyčte pevné názvy z připojení ve sdíleném Bronze notebooku."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}

    names: dict[str, list[str | None]] = {}
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.name != "BronzeShared":
            continue
        for method in cls.body:
            if not isinstance(method, ast.FunctionDef) or method.name != "connect":
                continue
            for node in ast.walk(method):
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    if ast.unparse(target) not in {"self.config_table", "self.log_table"}:
                        continue
                    value = node.value
                    name = None
                    if (isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add)
                            and ast.unparse(value.left) == "self.tables_root"
                            and isinstance(value.right, ast.Constant)
                            and isinstance(value.right.value, str)):
                        suffix = value.right.value
                        if suffix.startswith("/") and suffix.count("/") == 1 and len(suffix) > 1:
                            name = suffix[1:]
                    names.setdefault(target.attr, []).append(name)

    return {attr: values[0] for attr, values in names.items()
            if values[0] is not None and all(value == values[0] for value in values)}


def resolve_shared_bronze_candidate(c: Candidate, receiver: str, names: dict[str, str]) -> Candidate:
    """Doplní název pouze u rozpoznaného argumentu zápisu přes Delta Lake."""
    if c.kind != "unknown" or not c.origin.startswith("write_deltalake()"):
        return c
    prefix, _, attr = c.value.partition(".")
    if prefix == receiver and attr in names:
        return Candidate(c.line, "literal", names[attr], f"{c.origin} přes {c.value}")
    return c


def find_bronze_path_prefix(tree: ast.AST, variable: str, helper: str) -> str | None:
    """Dohledá pevnou část názvu přes jednoduchou pomocnou funkci notebooku."""
    definitions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == helper]
    if len(definitions) != 1:
        return None
    body = definitions[0].body
    if ast.get_docstring(definitions[0]) is not None:
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return None

    returned = body[0].value
    assigns = collect_assignments(tree)
    paths = []
    for value in assigns.get(variable, []):
        if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
                and value.func.id == helper and value.args):
            return None
        if helper == "table_path":
            paths.append(returned)
        elif (helper == "open_delta" and isinstance(returned, ast.Call)
              and isinstance(returned.func, ast.Name) and returned.func.id == "DeltaTable"
              and returned.args and definitions[0].args.args
              and isinstance(returned.args[0], ast.Name)
              and returned.args[0].id == definitions[0].args.args[0].arg
              and isinstance(value.args[0], ast.Name)):
            bindings = assigns.get(value.args[0].id)
            if not bindings:
                return None
            paths.extend(bindings)
        else:
            return None

    prefixes = set()
    for path in paths:
        if not isinstance(path, ast.JoinedStr) or len(path.values) < 3:
            return None
        first = path.values[0]
        if (not isinstance(first, ast.FormattedValue) or first.conversion != -1
                or first.format_spec is not None or ast.unparse(first.value) != "shared.tables_root"):
            return None
        tail = delta_path_expression(ast.JoinedStr(values=path.values[1:]), {})
        if not tail.startswith("/") or tail.count("/") != 1 or "{…}" not in tail:
            return None
        prefix = tail[1:].split("{…}", 1)[0]
        if not prefix:
            return None
        prefixes.add(prefix)
    return prefixes.pop() if len(prefixes) == 1 else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=".github/pr-checks.toml")
    ap.add_argument("--strict", action="store_true", help="varování také shodí kontrolu")
    args = ap.parse_args()

    cfg = load_config(args.config).get("tables", {})
    scan_dir = Path(cfg.get("scan_dir", "fabric"))
    prefixes = cfg.get("allowed_prefixes", ["bronze_", "silver_"])
    pattern = re.compile(cfg.get("name_pattern", r"^[a-z][a-z0-9_]*$"))
    strict = args.strict or cfg.get("strict", False)

    if not scan_dir.is_dir():
        die(f"Složka {scan_dir} neexistuje. Spouštějte z kořene repozitáře.")

    findings: list[Finding] = []
    ok: list[str] = []
    notebooks = sorted(scan_dir.rglob("notebook-content.py"))
    shared_notebook = scan_dir / "team_folder/bronze/nb_bronze_shared.Notebook/notebook-content.py"
    shared_names = scan_shared_bronze_names(shared_notebook)
    config_path = shared_notebook.parent.parent / "nb_bronze_setup.Notebook" / "notebook-content.py"
    try:
        config_tree = ast.parse(re.sub(r"^%run ", "# %run ", config_path.read_text(encoding="utf-8"), flags=re.M))
    except (OSError, SyntaxError):
        config_tree = None

    for path in notebooks:
        rel = repo_relative(path)
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        tree = None
        try:
            tree = ast.parse(text)
            candidates = scan_python(tree)
            if path.parent.name == "nb_bronze_setup.Notebook":
                candidates += scan_bronze_config_targets(tree)
        except SyntaxError as e:
            findings.append(Finding("warning",
                                    f"Soubor nejde zparsovat ({e.msg}, ř. {e.lineno}); názvy tabulek "
                                    f"ověřeny jen zjednodušeně. Chybu syntaxe hlásí lint.", rel, e.lineno))
            candidates = scan_regex_fallback(text)
        candidates += scan_sql_cells(lines)

        receiver = None
        if path == shared_notebook:
            receiver = "self"
        elif path.parent.parent == shared_notebook.parent.parent and any(
            re.fullmatch(r"\s*(?:#\s*)?%run\s+nb_bronze_shared\s*", line) for line in lines
        ):
            receiver = "shared"

        helper_checks = {
            "nb_bronze_gtfs.Notebook": ("path", "table_path"),
            "nb_bronze_fabricsql_convert.Notebook": ("target", "open_delta"),
        }
        check = helper_checks.get(path.parent.name)
        helper_prefix = find_bronze_path_prefix(tree, *check) if tree is not None and receiver == "shared" and check else None

        if (path.parent.name == "nb_bronze_azuresql.Notebook" and receiver == "shared"
                and tree is not None and config_tree is not None):
            targets = azure_config_targets(tree, config_tree)
            if targets:
                expanded = []
                for c in candidates:
                    if c.kind == "unknown" and c.value == "bronze_path" and c.origin.startswith("write_deltalake()"):
                        expanded.extend(
                            Candidate(c.line, "literal", name, "write_deltalake() přes CONFIG_CSV: target (Azure SQL)")
                            for name in targets
                        )
                    else:
                        expanded.append(c)
                candidates = expanded

        for c in sorted(candidates, key=lambda c: c.line):
            if (helper_prefix and c.kind == "unknown" and c.value == check[0]
                    and c.origin.startswith("write_deltalake()")):
                c = Candidate(c.line, "prefix", helper_prefix, f"{c.origin} přes {check[1]}()")
            if receiver is not None:
                c = resolve_shared_bronze_candidate(c, receiver, shared_names)
            finding, ok_line = evaluate(c, prefixes, pattern, rel, lines)
            if finding:
                findings.append(finding)
            if ok_line:
                ok.append(ok_line)

    if not notebooks:
        findings.append(Finding("warning", f"Ve složce {scan_dir} nebyl nalezen žádný notebook."))

    return report("Názvy tabulek", findings, ok, strict)


if __name__ == "__main__":
    raise SystemExit(main())
