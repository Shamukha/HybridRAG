"""
Deterministic analytics layer for CSV / Excel files.

LLM receives only pre-computed numbers — it never performs calculations.
All aggregations, groupings, and stats are done here via pandas.
"""
from __future__ import annotations

import io
import json
import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

_DATA_EXTENSIONS = (".csv", ".xlsx", ".xls")


def is_data_file(filename: str) -> bool:
    return filename.lower().endswith(_DATA_EXTENSIONS)


def _load_dataframe(content: bytes, filename: str) -> pd.DataFrame | None:
    lower = filename.lower()
    try:
        if lower.endswith(".csv"):
            return pd.read_csv(io.BytesIO(content))
        elif lower.endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(content))
    except Exception as exc:
        logger.warning("[ANALYTICS] failed to load %s: %s", filename, exc)
    return None


def _safe_float(val: Any) -> Any:
    """Convert numpy scalars to native Python types for JSON serialisation."""
    try:
        f = float(val)
        return round(f, 4) if not (f != f) else None  # NaN → None
    except Exception:
        return None


def _col_match(col_name: str, query_lower: str) -> bool:
    """Check if any word of the column name appears in the query."""
    words = set(col_name.lower().replace("_", " ").replace("-", " ").split())
    query_words = set(query_lower.split())
    return bool(words & query_words)


def analyze_dataframe(df: pd.DataFrame, query: str) -> dict:
    """
    Compute comprehensive, deterministic stats via pandas.
    Returns a structured dict — the LLM only formats these pre-computed results.
    """
    result: dict[str, Any] = {}
    query_lower = query.lower()

    # ── Dataset overview ──────────────────────────────────────────────────────
    result["dataset_overview"] = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(df.columns),
        "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
    }

    # Missing value report
    nulls = {col: int(n) for col, n in df.isnull().sum().items() if n > 0}
    if nulls:
        result["missing_values"] = nulls

    # ── Numeric columns ───────────────────────────────────────────────────────
    numeric_df = df.select_dtypes(include="number")
    if not numeric_df.empty:
        desc = numeric_df.describe()
        result["numeric_summary"] = {
            col: {stat: _safe_float(desc.loc[stat, col]) for stat in desc.index}
            for col in desc.columns
        }

    # ── Categorical columns ───────────────────────────────────────────────────
    cat_df = df.select_dtypes(exclude="number")
    if not cat_df.empty:
        result["categorical_summary"] = {}
        for col in list(cat_df.columns)[:6]:
            vc = df[col].value_counts().head(15)
            result["categorical_summary"][col] = {str(k): int(v) for k, v in vc.items()}

    # ── Targeted aggregations matching query keywords ─────────────────────────
    targeted: dict[str, Any] = {}

    for col in list(numeric_df.columns):
        if _col_match(col, query_lower):
            series = df[col].dropna()
            targeted[f"{col}_stats"] = {
                "total": _safe_float(series.sum()),
                "average": _safe_float(series.mean()),
                "median": _safe_float(series.median()),
                "min": _safe_float(series.min()),
                "max": _safe_float(series.max()),
                "count": int(series.count()),
            }

    # ── Group-by aggregations when a categorical column keyword is in query ───
    for cat_col in list(cat_df.columns)[:4]:
        if _col_match(cat_col, query_lower):
            for num_col in list(numeric_df.columns)[:4]:
                grp = (
                    df.groupby(cat_col)[num_col]
                    .agg(["sum", "mean", "count"])
                    .round(4)
                    .reset_index()
                    .rename(columns={"sum": "total", "mean": "average"})
                )
                key = f"{num_col}_grouped_by_{cat_col}"
                targeted[key] = grp.to_dict(orient="records")

    if targeted:
        result["targeted_aggregations"] = targeted

    # ── Sample rows ───────────────────────────────────────────────────────────
    result["sample_rows"] = df.head(5).fillna("").to_dict(orient="records")

    return result


async def load_and_analyze(
    storage_key: str, filename: str, query: str
) -> tuple[str, dict]:
    """
    Load a file from MinIO and return (filename, computed_stats).
    If loading fails, returns (filename, {}).
    """
    try:
        from app.services.storage_service import MinioStorage
        content = MinioStorage().get_bytes(storage_key)
        df = _load_dataframe(content, filename)
        if df is None or df.empty:
            return filename, {}
        stats = analyze_dataframe(df, query)
        logger.info("[ANALYTICS] %s: %d rows, %d cols", filename, len(df), len(df.columns))
        return filename, stats
    except Exception as exc:
        logger.warning("[ANALYTICS] load failed for %s: %s", filename, exc)
        return filename, {}


def build_analytics_context(results: list[tuple[str, dict]]) -> str:
    """Serialise computed stats to a JSON string for the LLM prompt."""
    payload = [
        {"file": filename, "computed_data": stats}
        for filename, stats in results
        if stats
    ]
    return json.dumps(payload, indent=2, default=str)
