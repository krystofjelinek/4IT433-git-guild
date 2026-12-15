"""Kontrola názvů tabulek v notebooch Fabricu (T8, GitHub Actions).

Projde všechny notebook-content.py ve složce s Fabric položkami a najde místa,
kde notebook vytváří nebo zapisuje tabulku:

    Python notebook   write_deltalake(".../Tables/x", data)  (doporučený zápis)
    SQL API           .sql("CREATE TABLE x ...")
    SQL buňky (%%sql) CREATE [OR REPLACE] TABLE x, CREATE MATERIALIZED LAKE VIEW x
    Spark API         .saveAsTable("x"), .toTable("x"), .tableName("x"), .save("Tables/x")

Spark je v projektu zakázaný. Spark zápisy skript dál pozná, aby u nich ověřil
název, a navíc u nich hlásí varování, ať je tým převede na Python notebook.

U každého názvu ověří:
  1. začíná povoleným prefixem vrstvy (bronze_, silver_, meta_),
  2. odpovídá vzoru názvu (malá písmena, číslice, podtržítka).

Název se vyhodnocuje staticky z kódu, data se nečtou:
  * řetězec "bronze_x"                       → ověří se celý,
  * f-string f"silver_{name}"                → ověří se pevný začátek,
  * proměnná target = f"bronze_{t}"          → dohledá se přiřazení ve stejném souboru,
  * skládání cesty: TABLES + "/" + name,
    f"{TABLES}/{name}", os.path.join(...),
    Path(TABLES) / name                      → skládá se ze známých částí,
  * cyklus for t in ["bronze_a", "bronze_b"] → ověří se každá hodnota,
  * parametr funkce def uloz(df, tabulka)    → dohledají se volání funkce ve stejném souboru,
  * cokoli jiného (výsledek funkce, vstup)   → nejde ověřit, hlásí se varování
    (v režimu strict jako chyba).

Výjimka: na stejný nebo předchozí řádek napište komentář
    # allow-table-name: <důvod>     (Python)
    -- allow-table-name: <důvod>    (SQL)
Důvod je povinný. Výjimku musí schválit guilda (viz standard).

Použití: python .github/scripts/check_table_names.py [--config .github/pr-checks.toml] [--strict]
"""
import argparse
import ast
import re
from dataclasses import dataclass
from pathlib import Path

from _report import Finding, die, load_config, report, repo_relative

SPARK_WRITE_METHODS = {"saveAsTable", "toTable", "tableName"}
EXCEPTION_RE = re.compile(r"(?:#|--)\s*allow-table-name\s*:?\s*(.*)$", re.IGNORECASE)
NAME_TOKEN = r"(`[^`]+`|\[[^\]]+\]|[\w.`\[\]{}…]+)"
SQL_CREATE_RE = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:EXTERNAL\s+)?"
    r"(?:TABLE|MATERIALIZED\s+LAKE\s+VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?" + NAME_TOKEN,
    re.IGNORECASE,
)
TABLES_RE = re.compile(r"(?:^|/)Tables/", re.IGNORECASE)

# Část řetězce, kterou nejde zjistit staticky (proměnná bez známé hodnoty, volání funkce).
UNKNOWN = "\x00"
# Kolik variant jednoho výrazu se nejvýš zkoumá a jak hluboko se dohledávají proměnné.
MAX_OPTIONS = 32
MAX_DEPTH = 8


@dataclass
class Candidate:
    """Jeden nalezený zápis do tabulky."""
    line: int
    kind: str      # "literal" | "prefix" | "unknown"
    value: str     # celý název, pevný začátek nebo popis výrazu
    origin: str    # čím se tabulka zapisuje (pro hlášení)
    spark: bool = False


# ---------------------------------------------------------------- názvy

def normalize(name: str) -> str:
    """lakehouse.dbo.`bronze_x` → bronze_x"""
    name = name.strip().strip(";,()")
    name = name.replace("`", "").replace("[", "").replace("]", "").replace('"', "")
    return name.split(".")[-1]


def table_from_path(path: str) -> str:
    """Cesta k tabulce, včetně OneLake URL, → název tabulky (poslední část cesty)."""
    path = path.rstrip("/")
    marker = TABLES_RE.search(path)
    if marker:
        path = path[marker.end():]
    return path.split("/")[-1]


def shown(text: str) -> str:
    return text.replace(UNKNOWN, "{…}")


# ---------------------------------------------------------------- statické vyhodnocení řetězců

class Resolver:
    """Zjistí možné hodnoty řetězcového výrazu z kódu jednoho notebooku.

    Výsledkem je seznam variant. Neznámé části jsou nahrazené znakem UNKNOWN,
    takže z "{…}/Tables/bronze_x" jde název tabulky vyčíst i bez znalosti začátku.
    """

    def __init__(self, tree: ast.AST):
        self.tree = tree
        self.parents: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node
        self.assigns = self._collect_assignments()
        self.functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions.setdefault(node.name, []).append(node)

    def _collect_assignments(self) -> dict[str, list[ast.AST]]:
        assigns: dict[str, list[ast.AST]] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assigns.setdefault(target.id, []).append(node.value)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                assigns.setdefault(node.target.id, []).append(node.value)
            elif isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.target, ast.Name):
                # for t in ["bronze_a", "bronze_b"]: … → t má každou z hodnot
                if isinstance(node.iter, (ast.List, ast.Tuple, ast.Set)):
                    assigns.setdefault(node.target.id, []).extend(node.iter.elts)
                else:
                    assigns.setdefault(node.target.id, []).append(ast.Constant(UNKNOWN))
        return assigns

    # -- hlavní vstup

    def values(self, node: ast.AST, depth: int = 0) -> tuple[list[str], str]:
        """Vrátí (varianty textu, popis odkud pochází)."""
        options, how = self._eval(node, depth, set())
        return options[:MAX_OPTIONS], how

    # -- vyhodnocení výrazu

    def _eval(self, node: ast.AST, depth: int, seen: set) -> tuple[list[str], str]:
        if depth > MAX_DEPTH:
            return [UNKNOWN], ""

        if isinstance(node, ast.Constant):
            return ([node.value] if isinstance(node.value, str) else [UNKNOWN]), ""

        if isinstance(node, ast.JoinedStr):
            parts: list[list[str]] = []
            hows: list[str] = []
            for part in node.values:
                if isinstance(part, ast.Constant):
                    parts.append([str(part.value)])
                elif isinstance(part, ast.FormattedValue) and part.format_spec is None and part.conversion == -1:
                    options, how = self._eval(part.value, depth + 1, seen)
                    parts.append(options)
                    hows.append(how)
                else:
                    parts.append([UNKNOWN])
            return self._concat(parts), self._join_how(hows)

        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, how_l = self._eval(node.left, depth + 1, seen)
            right, how_r = self._eval(node.right, depth + 1, seen)
            return self._concat([left, right]), self._join_how([how_l, how_r])

        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            # Path(TABLES) / "bronze_x"
            left, how_l = self._eval(node.left, depth + 1, seen)
            right, how_r = self._eval(node.right, depth + 1, seen)
            return self._concat([left, ["/"], right]), self._join_how([how_l, how_r])

        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in ("join",) and isinstance(func, ast.Attribute) and not isinstance(func.value, ast.Constant):
                # os.path.join(a, b), posixpath.join(a, b)
                parts: list[list[str]] = []
                for i, arg in enumerate(node.args):
                    if i:
                        parts.append(["/"])
                    parts.append(self._eval(arg, depth + 1, seen)[0])
                return (self._concat(parts) if parts else [UNKNOWN]), ""
            if name in ("Path", "PurePosixPath", "PurePath") and node.args:
                parts = []
                for i, arg in enumerate(node.args):
                    if i:
                        parts.append(["/"])
                    parts.append(self._eval(arg, depth + 1, seen)[0])
                return self._concat(parts), ""
            if name in ("lower", "strip", "rstrip", "lstrip") and isinstance(func, ast.Attribute):
                # "BRONZE_X".lower() – metoda na řetězci
                base = self._eval(func.value, depth + 1, seen)[0]
                if name == "lower":
                    return [b.lower() for b in base], ""
                if name == "rstrip" and not node.args:
                    return [b.rstrip() for b in base], ""
                if name == "lstrip" and not node.args:
                    return [b.lstrip() for b in base], ""
                if name == "strip" and not node.args:
                    return [b.strip() for b in base], ""
                return [UNKNOWN], ""
            if name == "str" and len(node.args) == 1:
                return self._eval(node.args[0], depth + 1, seen)
            return [UNKNOWN], ""

        if isinstance(node, ast.Name):
            key = (node.id, id(node))
            if key in seen:
                return [UNKNOWN], ""
            seen = seen | {key}
            param = self._enclosing_param(node)
            if param is not None:
                return self._eval_param(param, node.id, depth, seen)
            if node.id in self.assigns:
                options: list[str] = []
                for value in self.assigns[node.id]:
                    options += self._eval(value, depth + 1, seen)[0]
                return self._dedupe(options), f"přes proměnnou {node.id}"
            return [UNKNOWN], ""

        return [UNKNOWN], ""

    def _enclosing_param(self, node: ast.Name):
        """Vrátí funkci, jejímž parametrem je název, nebo None."""
        current = self.parents.get(node)
        while current is not None:
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = current.args
                names = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
                if node.id in names:
                    return current
            current = self.parents.get(current)
        return None

    def _eval_param(self, func, param: str, depth: int, seen: set) -> tuple[list[str], str]:
        """Parametr funkce: dohledá všechna volání funkce ve stejném souboru."""
        args = func.args
        positional = [a.arg for a in args.posonlyargs + args.args]
        defaults = dict(zip([a.arg for a in args.args][len(args.args) - len(args.defaults):], args.defaults))
        defaults.update({a.arg: d for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None})

        options: list[str] = []
        calls = 0
        call_lines: list[int] = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            callee = node.func
            name = callee.attr if isinstance(callee, ast.Attribute) else getattr(callee, "id", None)
            if name != func.name:
                continue
            calls += 1
            call_lines.append(node.lineno)
            index = positional.index(param) if param in positional else None
            # metoda volaná přes objekt: první parametr je self
            if index is not None and isinstance(callee, ast.Attribute) and positional and positional[0] in ("self", "cls"):
                index -= 1
            value = next((k.value for k in node.keywords if k.arg == param), None)
            if value is None and index is not None and 0 <= index < len(node.args):
                value = node.args[index]
            if value is None:
                value = defaults.get(param)
            if value is None or any(isinstance(a, ast.Starred) for a in node.args):
                options.append(UNKNOWN)
                continue
            options += self._eval(value, depth + 1, seen)[0]
        if not calls:
            return [UNKNOWN], f"přes parametr {param} funkce {func.name}(), funkce se v souboru nevolá"
        lines = ", ".join(str(n) for n in sorted(call_lines))
        return self._dedupe(options), f"přes parametr {param} funkce {func.name}() volané na ř. {lines}"

    @staticmethod
    def _join_how(hows: list[str]) -> str:
        return ", ".join(h for h in dict.fromkeys(hows) if h)

    @staticmethod
    def _concat(parts: list[list[str]]) -> list[str]:
        out = [""]
        for options in parts:
            out = [a + b for a in out for b in options][:MAX_OPTIONS]
        # několik neznámých částí za sebou je pořád jedna neznámá část
        return Resolver._dedupe([re.sub(UNKNOWN + "+", UNKNOWN, o) for o in out])

    @staticmethod
    def _dedupe(options: list[str]) -> list[str]:
        return list(dict.fromkeys(options))[:MAX_OPTIONS]


# ---------------------------------------------------------------- z textu na kandidáta

def name_candidate(text: str, line: int, origin: str, spark: bool = False) -> Candidate:
    """Text, který je celým názvem tabulky (saveAsTable, toTable…)."""
    if UNKNOWN not in text:
        return Candidate(line, "literal", text, origin, spark)
    head = normalize(text.split(UNKNOWN)[0]) if not text.startswith(UNKNOWN) else ""
    if head:
        return Candidate(line, "prefix", head, origin, spark)
    return Candidate(line, "unknown", shown(text), origin, spark)


def path_candidate(text: str, line: int, origin: str, spark: bool = False) -> Candidate:
    """Text, který je cestou k tabulce (write_deltalake, .save("Tables/…"))."""
    marker = TABLES_RE.search(text)
    if marker:
        tail = text[marker.end():].rstrip("/")
    elif UNKNOWN in text:
        # začátek cesty neznáme (např. proměnná s abfss adresou), název je za posledním "/"
        # nebo, když lomítko chybí, je to pevný konec za neznámým začátkem: base + "bronze_x"
        tail = text.rstrip("/")
    else:
        # celá cesta je známá a nevede do Tables/ → nejde o tabulku lakehouse
        return Candidate(line, "unknown", text, f"{origin} cesta mimo Tables/", spark)

    last = tail.split("/")[-1]
    if not last:
        return Candidate(line, "unknown", shown(text), origin, spark)
    if UNKNOWN not in last:
        return Candidate(line, "literal", last, origin, spark)
    if last.startswith(UNKNOWN):
        rest = last.lstrip(UNKNOWN)
        if rest and UNKNOWN not in rest and not marker and "/" not in tail:
            # base + "bronze_x": neznámý začátek je cesta, pevný konec je název tabulky
            return Candidate(line, "literal", rest, f"{origin} (konec cesty)", spark)
        return Candidate(line, "unknown", shown(text), origin, spark)
    return Candidate(line, "prefix", last.split(UNKNOWN)[0], origin, spark)


# ---------------------------------------------------------------- Python (AST)

def _first_arg(node: ast.Call, keywords: tuple[str, ...]):
    if node.args:
        return node.args[0]
    return next((k.value for k in node.keywords if k.arg in keywords), None)


def scan_python(tree: ast.AST) -> list[Candidate]:
    resolver = Resolver(tree)
    found: list[Candidate] = []

    def add(arg: ast.AST, line: int, origin: str, as_path: bool, spark: bool = False):
        options, how = resolver.values(arg)
        label = f"{origin} {how}".strip()
        for text in options:
            build = path_candidate if as_path else name_candidate
            found.append(build(text, line, label, spark))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        method = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if method is None:
            continue
        line = (func.end_lineno if isinstance(func, ast.Attribute) else None) or node.lineno

        if method == "write_deltalake":
            arg = _first_arg(node, ("table_or_uri", "table_uri", "path"))
            if arg is not None:
                add(arg, line, "write_deltalake()", as_path=True)

        elif method in SPARK_WRITE_METHODS and isinstance(func, ast.Attribute):
            arg = _first_arg(node, ("name", "tableName"))
            if arg is not None:
                add(arg, line, f".{method}()", as_path=False, spark=True)

        elif method == "save" and isinstance(func, ast.Attribute):
            arg = _first_arg(node, ("path",))
            if arg is None:
                continue
            options, how = resolver.values(arg)
            for text in options:
                if TABLES_RE.search(text) or text.startswith("Tables/"):
                    found.append(path_candidate(text, line, f'.save("Tables/...") {how}'.strip(), spark=True))

        elif method == "sql" and isinstance(func, ast.Attribute):
            arg = _first_arg(node, ("sqlQuery",))
            if arg is None:
                continue
            options, _ = resolver.values(arg)
            for text in options:
                for m in SQL_CREATE_RE.finditer(text.replace(UNKNOWN, "{…}")):
                    name = normalize(m.group(1))
                    kind = "prefix" if "{…}" in name else "literal"
                    value = name.split("{…}")[0]
                    if kind == "prefix" and not value:
                        found.append(Candidate(line, "unknown", name, "Python SQL API .sql(CREATE ...)"))
                    else:
                        found.append(Candidate(line, kind, value, "Python SQL API .sql(CREATE ...)"))
    return found


def scan_regex_fallback(text: str) -> list[Candidate]:
    """Pro soubory, které nejdou zparsovat (syntaktickou chybu nahlásí lint)."""
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        for m in re.finditer(r"\.(saveAsTable|toTable|tableName)\(\s*[\"']([^\"']+)[\"']", line):
            found.append(Candidate(i, "literal", m.group(2), f".{m.group(1)}()", spark=True))
        for m in re.finditer(r"\bwrite_deltalake\(\s*[\"']([^\"']+)[\"']", line):
            path = m.group(1)
            if TABLES_RE.search(path):
                found.append(Candidate(i, "literal", table_from_path(path), "write_deltalake()"))
    return found


# ---------------------------------------------------------------- SQL buňky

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

    name = normalize(c.value)  # lakehouse.dbo.silver_x → silver_x
    label = name if c.kind == "literal" else f"{name}…"

    if c.kind == "literal" and not pattern.match(name):
        return Finding("error",
                       f"Tabulka `{name}` ({c.origin}) porušuje konvenci názvu: "
                       f"jen malá písmena, číslice a podtržítka.", rel, c.line), None

    if not name.startswith(tuple(prefixes)):
        return Finding("error",
                       f"Tabulka `{label}` ({c.origin}) nemá povolený prefix vrstvy. Povolené: {allowed}.",
                       rel, c.line), None

    suffix = "" if c.kind == "literal" else "  (ověřen pevný začátek)"
    return None, f"{rel}:{c.line}  {label}  {c.origin}{suffix}"


def spark_warnings(candidates: list[Candidate], rel: str, lines: list[str]) -> list[Finding]:
    """Spark je v projektu zakázaný: jedno varování na každý řádek se Spark zápisem."""
    out = []
    for line in sorted({c.line for c in candidates if c.spark}):
        if exception_for(lines, line) is None:
            out.append(Finding("warning",
                               "Zápis přes Spark API. Spark je v projektu zakázaný, "
                               "použijte Python notebook a write_deltalake().", rel, line))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=".github/pr-checks.toml")
    ap.add_argument("--strict", action="store_true", help="varování také shodí kontrolu")
    args = ap.parse_args()

    cfg = load_config(args.config).get("tables", {})
    scan_dir = Path(cfg.get("scan_dir", "fabric"))
    prefixes = cfg.get("allowed_prefixes", ["bronze_", "silver_", "meta_"])
    pattern = re.compile(cfg.get("name_pattern", r"^[a-z][a-z0-9_]*$"))
    strict = args.strict or cfg.get("strict", False)
    warn_spark = cfg.get("warn_spark", True)

    if not scan_dir.is_dir():
        die(f"Složka {scan_dir} neexistuje. Spouštějte z kořene repozitáře.")

    findings: list[Finding] = []
    ok: list[str] = []
    notebooks = sorted(scan_dir.rglob("notebook-content.py"))

    for path in notebooks:
        rel = repo_relative(path)
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        try:
            candidates = scan_python(ast.parse(text))
        except SyntaxError as e:
            findings.append(Finding("warning",
                                    f"Soubor nejde zparsovat ({e.msg}, ř. {e.lineno}); názvy tabulek "
                                    f"ověřeny jen zjednodušeně. Chybu syntaxe hlásí lint.", rel, e.lineno))
            candidates = scan_regex_fallback(text)
        candidates += scan_sql_cells(lines)

        seen: set[tuple] = set()
        for c in sorted(candidates, key=lambda c: c.line):
            key = (c.line, c.kind, c.value)
            if key in seen:
                continue
            seen.add(key)
            finding, ok_line = evaluate(c, prefixes, pattern, rel, lines)
            if finding:
                findings.append(finding)
            if ok_line:
                ok.append(ok_line)

        if warn_spark:
            findings += spark_warnings(candidates, rel, lines)

    if not notebooks:
        findings.append(Finding("warning", f"Ve složce {scan_dir} nebyl nalezen žádný notebook."))

    return report("Názvy tabulek", findings, ok, strict)


if __name__ == "__main__":
    raise SystemExit(main())
