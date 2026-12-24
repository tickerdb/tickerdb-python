"""Generate the client methods and the field tables from openapi.json.

    python scripts/generate.py            # rewrite src/tickerdb/_generated.py and fields.py
    python scripts/generate.py --update   # first fetch the newest openapi.json from the API
    python scripts/generate.py --check    # exit 1 if the generated files are out of date

openapi.json is TickerDB's own OpenAPI document (https://api.tickerdb.com/v1/openapi.json),
which the API generates from its routes. Nothing in the two generated files is written by
hand, so the library follows the API by running this script.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "openapi.json"
OUT_API = ROOT / "src" / "tickerdb" / "_generated.py"
OUT_FIELDS = ROOT / "src" / "tickerdb" / "fields.py"
SPEC_URL = "https://api.tickerdb.com/v1/openapi.json"

# Method names that differ from the operationId with its get/list/search prefix removed.
NAMES = {
    "search": "search",
    "getSchemaFields": "schema",
    "getStatementLines": "statement_lines",
    "addWatchlistTickers": "watchlist_add",
    "removeWatchlistTickers": "watchlist_remove",
    "startDeviceLogin": "device_login_start",
    "pollDeviceLogin": "device_login_poll",
}
# The POST twin of GET /v1/history: history() switches to it by itself for long ticker lists.
SKIP = {"postHistory"}
PY_KEYWORDS = {"type": "type_", "in": "in_", "from": "from_", "class": "class_"}


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def method_name(operation_id: str) -> str:
    if operation_id in NAMES:
        return NAMES[operation_id]
    return re.sub(r"^(get|list|search)_", "", snake(operation_id))


def py_type(param: Dict[str, Any]) -> str:
    name, schema = param["name"], param["schema"]
    kind = schema.get("type")
    if name == "filters":
        return "Filters"
    if name == "changes":
        return "Union[bool, str, Sequence[str]]"
    if kind == "integer":
        return "int"
    if kind == "boolean":
        return "bool"
    if kind == "array":
        return "Names"
    if "enum" in schema:
        return "Literal[" + ", ".join(json.dumps(v) for v in schema["enum"]) + "]"
    if schema.get("format") == "date" or name in ("as_of", "since"):
        return "DateLike"
    return "str"


def rows_key(operation: Dict[str, Any]) -> Optional[str]:
    """The response property that holds the rows: the document says (x-rows)."""
    return operation.get("x-rows")


def paging(names: List[str]) -> Optional[str]:
    if "page_token" in names:
        return "tokens"
    if "cursor" in names:
        return "cursor"
    if "offset" in names:
        return "offset"
    return None


def doc_lines(operation: Dict[str, Any], params: List[Dict[str, Any]], body: Dict[str, Any], indent: str) -> List[str]:
    summary, _, rest = operation["description"].partition("\n\n")
    lines = [f'{indent}"""{summary}', ""]
    for extra in rest.split("\n\n"):
        lines += [f"{indent}{extra}", ""]
    described = [(PY_KEYWORDS.get(p["name"], p["name"]), p.get("description", ""), p["schema"]) for p in params]
    described += [(name, prop.get("description", ""), prop) for name, prop in body.items()]
    if described:
        lines.append(f"{indent}Args:")
        for name, text, schema in described:
            bounds = []
            if schema.get("type") == "integer" and "default" in schema and name != "offset":
                bounds.append(f"default {schema['default']}")
            if "maximum" in schema:
                bounds.append(f"at most {schema['maximum']}")
            suffix = f" ({', '.join(bounds)})" if bounds else ""
            lines.append(f"{indent}    {name}: {text}{suffix}".rstrip().rstrip(":") if not (text or suffix) else f"{indent}    {name}: {text}{suffix}")
        lines.append("")
    lines.append(f'{indent}"""')
    return [line.replace("\\", "\\\\") for line in lines]


def operations(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for path, item in spec["paths"].items():
        for http_method, operation in item.items():
            if operation["operationId"] in SKIP:
                continue
            params = operation.get("parameters", [])
            names = [p["name"] for p in params if p["in"] == "query"]
            body_schema = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            # A body that only repeats the query parameters (watchlist tickers) is not offered twice.
            body = {k: v for k, v in body_schema.get("properties", {}).items() if k not in names}
            limit = next((p["schema"] for p in params if p["name"] == "limit"), {})
            out.append(
                {
                    "name": method_name(operation["operationId"]),
                    "http": http_method.upper(),
                    "path": path,
                    "operation": operation,
                    "params": params,
                    "body": body,
                    "body_required": body_schema.get("required", []),
                    "rows": rows_key(operation),
                    "paging": paging(names),
                    "max_limit": limit.get("maximum"),
                    "auth": operation.get("security") != [],
                    "post_twin": http_method == "get" and "post" in item,
                }
            )
    return out


def signature(op: Dict[str, Any], iterating: bool) -> Tuple[str, List[str], List[str]]:
    """The parameter list, the query dict entries and the body dict entries of one method."""
    path_params = [p for p in op["params"] if p["in"] == "path"]
    query = [p for p in op["params"] if p["in"] == "query"]
    if iterating:
        query = [p for p in query if p["name"] not in ("offset", "cursor", "page_token", "dry_run")]
    required = [p for p in query if p.get("required")]
    optional = [p for p in query if not p.get("required")]
    parts = ["self"]
    parts += [f"{p['name']}: str" for p in path_params]
    parts += [f"{PY_KEYWORDS.get(p['name'], p['name'])}: {py_type(p)}" for p in required]
    parts += [f"{name}: str" for name in op["body_required"]]
    keyword = [f"{PY_KEYWORDS.get(p['name'], p['name'])}: Optional[{py_type(p)}] = None" for p in optional]
    keyword += [f"{name}: Optional[str] = None" for name in op["body"] if name not in op["body_required"]]
    if iterating:
        keyword.append("max_rows: Optional[int] = None")
    if keyword:
        parts += ["*"] + keyword
    entries = [f'"{p["name"]}": {PY_KEYWORDS.get(p["name"], p["name"])}' for p in query]
    body_entries = [f'"{name}": {name}' for name in op["body"]]
    return ", ".join(parts), entries, body_entries


def path_expr(op: Dict[str, Any]) -> str:
    path = re.sub(r"\{([a-z]+)\}", r"{_segment(\1)}", op["path"])
    return f'f"{path}"' if "{" in path else f'"{path}"'


def render_method(op: Dict[str, Any], is_async: bool, iterating: bool) -> List[str]:
    params, entries, body_entries = signature(op, iterating)
    query = "{" + ", ".join(entries) + "}"
    body = "{" + ", ".join(body_entries) + "}" if body_entries else "None"
    prefix = "async " if is_async else ""
    lines: List[str] = []
    if iterating:
        returns = "AsyncIterator[Row]" if is_async else "Iterator[Row]"
        lines.append(f"    {prefix}def iter_{op['name']}({params}) -> {returns}:")
        doc = doc_lines(op["operation"], [p for p in op["params"] if p["name"] not in ("offset", "cursor", "page_token", "dry_run")], {}, "        ")
        doc[0] = doc[0].replace('"""', '"""Every row, a page at a time: ', 1)
        doc.insert(-1, "            max_rows: Stop after this many rows")
        doc.insert(-1, "")
        lines += doc
        call = f'self._paginate("{op["name"]}", {path_expr(op)}, {query}, max_rows)'
        if is_async:
            lines += [f"        async for row in {call}:", "            yield row"]
        else:
            lines.append(f"        return {call}")
    else:
        lines.append(f"    {prefix}def {op['name']}({params}) -> Result:")
        lines += doc_lines(op["operation"], op["params"], op["body"], "        ")
        call = f'self._call("{op["name"]}", {path_expr(op)}, {query}, {body})'
        lines.append(f"        return {'await ' if is_async else ''}{call}")
    lines.append("")
    return lines


def render_api(spec: Dict[str, Any]) -> str:
    ops = operations(spec)
    lines = [
        '"""The API\'s operations as methods. Generated by scripts/generate.py from openapi.json: do not edit."""',
        "",
        "from typing import Any, AsyncIterator, Dict, Iterator, Literal, Optional, Sequence, Union",
        "",
        "from ._transport import DateLike, Filters, Names, Operation, Result, Row, _segment",
        "",
        f'SPEC_VERSION = "{spec["info"]["version"]}"',
        "",
        "OPERATIONS: Dict[str, Operation] = {",
    ]
    for op in ops:
        lines.append(
            f'    "{op["name"]}": Operation(name="{op["name"]}", method="{op["http"]}", rows={op["rows"]!r}, paging={op["paging"]!r}, '
            f'max_limit={op["max_limit"]!r}, auth={op["auth"]!r}, post_twin={op["post_twin"]!r}),'
        )
    lines += ["}", "", ""]
    for is_async in (False, True):
        lines += [
            f"class {'AsyncAPI' if is_async else 'SyncAPI'}:",
            f'    """One {"coroutine" if is_async else "method"} per API operation. The client supplies _call and _paginate."""',
            "",
            "    _call: Any",
            "    _paginate: Any",
            "",
        ]
        for op in ops:
            lines += render_method(op, is_async, iterating=False)
            if op["paging"] and op["rows"]:
                lines += render_method(op, is_async, iterating=True)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


#: Table in fields.py -> the document's schema. tests/test_spec.py fails when the API adds a level.
FIELD_TABLES = (("TICKER", "TickerFields"), ("SECTOR", "SectorFields"), ("MARKET", "MarketFields"), ("MODEL", "ModelFields"))


def render_fields(spec: Dict[str, Any]) -> str:
    schemas = spec["components"]["schemas"]
    lines = [
        '"""Every field of the API, by level. Generated by scripts/generate.py from openapi.json: do not edit.',
        "",
        "    from tickerdb import fields",
        '    fields.TICKER["momentum_rsi_zone"].values   # the band\'s values',
        '    fields.find("rsi")                           # names containing "rsi"',
        '"""',
        "",
        "from typing import Dict, List, NamedTuple, Optional, Tuple",
        "",
        "",
        "class Field(NamedTuple):",
        '    """One field: its type, the values of a band (None for a number, flag or free text) and what it is."""',
        "",
        "    type: str",
        "    values: Optional[Tuple[str, ...]]",
        "    description: str",
        "",
        "",
    ]
    for const, schema_name in FIELD_TABLES:
        lines.append(f"{const}: Dict[str, Field] = {{")
        for name, prop in schemas[schema_name]["properties"].items():
            kinds = [prop["type"]] if isinstance(prop["type"], str) else prop["type"]
            kind = next(t for t in kinds if t != "null")
            if kind == "array":
                continue  # the changes list of a row, not a field
            values = tuple(v for v in prop["enum"] if v is not None) if "enum" in prop else None
            lines.append(f"    {name!r}: Field({kind!r}, {values!r}, {prop.get('description', '')!r}),")
        lines += ["}", ""]
    lines += [
        "",
        "def find(text: str) -> List[str]:",
        '    """The names of the fields, at any level, that contain every word of `text`."""',
        "    words = text.lower().replace(' ', '_').split('_')",
        f"    tables = ({', '.join(const for const, _ in FIELD_TABLES)})",
        "    # a few names are on both stock and sector rows (sector_trend): listed once",
        "    names = dict.fromkeys(name for table in tables for name in table)",
        "    return [name for name in names if all(word in name for word in words)]",
        "",
    ]
    return "\n".join(lines)


def main(argv: List[str]) -> int:
    if "--update" in argv:
        request = urllib.request.Request(SPEC_URL, headers={"User-Agent": "tickerdb-python-generate"})
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed https URL)
            text = json.dumps(json.load(response), indent=2) + "\n"
        SPEC.write_text(text, encoding="utf-8", newline="\n")
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    wanted = {OUT_API: render_api(spec), OUT_FIELDS: render_fields(spec)}
    if "--check" in argv:
        stale = [str(path.relative_to(ROOT)) for path, text in wanted.items() if not path.exists() or path.read_text(encoding="utf-8") != text]
        if stale:
            print("Out of date (run python scripts/generate.py): " + ", ".join(stale))
            return 1
        print("Generated files are up to date.")
        return 0
    for path, text in wanted.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
