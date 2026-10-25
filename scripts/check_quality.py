#!/usr/bin/env python3
"""Code quality, type coverage, and CRAP score analyzer for nicotine-plus-mcp.

Enforces:
- 100% parameter & return type annotation coverage across src/
- 0 explicit `Any` usages in src/
- Per-function Cyclomatic Complexity (CC <= max_cc)
- Per-function CRAP score (CRAP <= max_crap) using coverage.json from pytest
- Maximum `if` nesting depth (depth <= max_if_depth)
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
COV_JSON = ROOT_DIR / ".coverage.json"

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.IfExp,
    ast.comprehension,
)


def _calc_cc(node: ast.AST) -> int:
    cc = 1
    for child in ast.walk(node):
        if isinstance(child, _BRANCH_NODES):
            cc += 1
        elif isinstance(child, ast.BoolOp):
            cc += len(child.values) - 1
    return cc


def _max_if_depth(node: ast.AST, depth: int = 0) -> int:
    best = depth
    for child in ast.iter_child_nodes(node):
        next_depth = depth + 1 if isinstance(child, ast.If) else depth
        best = max(best, _max_if_depth(child, next_depth))
    return best


def _load_coverage_files() -> dict[str, dict[str, list[int]]]:
    if not COV_JSON.is_file():
        return {}
    try:
        raw = json.loads(COV_JSON.read_text(encoding="utf-8"))
        files = raw.get("files", {})
        if not isinstance(files, dict):
            return {}
        return {str(k).replace("\\", "/"): v for k, v in files.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


def _build_fn_metric(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel: str,
    executed: set[int],
    all_cov_lines: set[int],
) -> dict[str, object]:
    end_line = node.end_lineno or node.lineno
    fn_lines = {ln for ln in range(node.lineno, end_line + 1) if ln in all_cov_lines}
    cov = (len(fn_lines & executed) / len(fn_lines)) if fn_lines else 1.0
    cc = _calc_cc(node)
    crap = (cc**2) * ((1.0 - cov) ** 3) + cc
    return {
        "file": rel,
        "function": node.name,
        "line": node.lineno,
        "loc": end_line - node.lineno + 1,
        "cc": cc,
        "coverage": cov,
        "crap": round(crap, 1),
        "if_depth": _max_if_depth(node),
    }


def _count_arg_types(tree: ast.AST) -> tuple[int, int]:
    args = [
        n for n in ast.walk(tree) if isinstance(n, ast.arg) and n.arg not in ("self", "cls")
    ]
    ann = sum(1 for a in args if a.annotation is not None)
    return ann, len(args) - ann


def _analyze_file(
    path: Path, cov_files: dict[str, dict[str, list[int]]]
) -> tuple[list[dict[str, object]], int, int, list[str]]:
    rel = path.relative_to(ROOT_DIR).as_posix()
    file_cov = cov_files.get(rel, {})
    executed = set(file_cov.get("executed_lines", []))
    all_cov_lines = executed | set(file_cov.get("missing_lines", []))

    tree = ast.parse(path.read_text(encoding="utf-8"))
    any_locations = [
        f"{rel}:{n.lineno}" for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "Any"
    ]
    annotated, unannotated = _count_arg_types(tree)

    fns = [
        n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    fn_ann = sum(1 for fn in fns if fn.returns is not None)
    annotated += fn_ann
    unannotated += len(fns) - fn_ann
    metrics = [_build_fn_metric(fn, rel, executed, all_cov_lines) for fn in fns]

    return metrics, annotated, unannotated, any_locations


def analyze_repo() -> tuple[list[dict[str, object]], int, int, list[str]]:
    cov_files = _load_coverage_files()
    metrics: list[dict[str, object]] = []
    annotated = 0
    unannotated = 0
    any_locations: list[str] = []

    for path in sorted(SRC_DIR.rglob("*.py")):
        f_metrics, f_ann, f_unann, f_any = _analyze_file(path, cov_files)
        metrics.extend(f_metrics)
        annotated += f_ann
        unannotated += f_unann
        any_locations.extend(f_any)

    return metrics, annotated, unannotated, any_locations


def _count_violations(
    metrics: list[dict[str, object]], max_cc: int, max_crap: float, max_if_depth: int
) -> tuple[int, int, int]:
    cc_v = sum(1 for m in metrics if int(str(m["cc"])) > max_cc)
    crap_v = sum(1 for m in metrics if float(str(m["crap"])) > max_crap)
    depth_v = sum(1 for m in metrics if int(str(m["if_depth"])) > max_if_depth)
    return cc_v, crap_v, depth_v


def _summarize_metrics(metrics: list[dict[str, object]]) -> tuple[float, float, float]:
    if not metrics:
        return 0.0, 0.0, 0.0
    avg_cc = sum(int(str(m["cc"])) for m in metrics) / len(metrics)
    avg_crap = sum(float(str(m["crap"])) for m in metrics) / len(metrics)
    max_crap = max(float(str(m["crap"])) for m in metrics)
    return avg_cc, avg_crap, max_crap


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Analyze CRAP scores, CC, nesting, and typing.")
    parser.add_argument("--max-cc", type=int, default=12)
    parser.add_argument("--max-crap", type=float, default=15.0)
    parser.add_argument("--max-if-depth", type=int, default=2)
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()

    metrics, annotated, unannotated, any_locations = analyze_repo()
    total_slots = max(1, annotated + unannotated)
    type_cov_pct = 100.0 * annotated / total_slots
    avg_cc, avg_crap, max_crap = _summarize_metrics(metrics)
    cc_v, crap_v, depth_v = _count_violations(
        metrics, args.max_cc, args.max_crap, args.max_if_depth
    )

    print("\n" + "=" * 88)
    print(" 📊 CODE QUALITY, TYPE COVERAGE & CRAP SCORE SUMMARY")
    print("=" * 88)
    print(
        f"Functions: {len(metrics)} | Avg CC: {avg_cc:.1f} | Avg CRAP: {avg_crap:.1f} | "
        f"Max CRAP: {max_crap:.1f} | Type Coverage: {type_cov_pct:.1f}% ({annotated}/{total_slots}) | "
        f"Explicit Any: {len(any_locations)}"
    )
    print("-" * 88)

    total_errors = unannotated + len(any_locations) + cc_v + crap_v + depth_v
    if total_errors > 0:
        print(
            f"❌ Quality gate failed: unannotated={unannotated}, Any={len(any_locations)}, "
            f"cc_violations={cc_v}, crap_violations={crap_v}, depth_violations={depth_v}"
        )
        return 1

    print("✅ All CRAP, Cyclomatic Complexity, Guard Clause Depth, and Narrow Type gates passed!\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
