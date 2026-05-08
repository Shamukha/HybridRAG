"""
Deterministic analytics layer for CSV / Excel / structured files.

Strategy:
  - Conceptual / statistical questions  → pandas describe + aggregations
  - Specific value lookups              → pandas query / filter
  - "How many", "total", "average"      → targeted numeric aggregation
  - "Group by", "per category"          → groupby operations
  - SQL-style questions                 → pandasql / pandas filter chain
  - Overview / describe file            → full metadata + sample

LLM receives only pre-computed numbers — it never performs calculations.
"""
from __future__ import annotations

import io
import json
import logging
import re
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

_DATA_EXTENSIONS = (".csv", ".xlsx", ".xls")

# SQL-like aggregation keywords
_AGG_WORDS = re.compile(
    r"\b(total|sum|count|average|avg|mean|median|min|max|minimum|maximum|"
    r"highest|lowest|top|bottom|most|least|how many|how much)\b",
    re.I,
)
_GROUP_WORDS = re.compile(
    r"\b(group by|per|by|each|breakdown|split|segmented|for each|categorize)\b",
    re.I,
)
_FILTER_WORDS = re.compile(
    r"\b(where|filter|only|specific|find|search|show|list|which|whose)\b",
    re.I,
)


def is_data_file(filename: str) -> bool:
    return filename.lower().endswith(_DATA_EXTENSIONS)


def _load_dataframe(content: bytes, filename: str) -> pd.DataFrame | None:
    lower = filename.lower()
    try:
        if lower.endswith(".csv"):
            # Try common encodings
            for enc in ("utf-8", "latin-1", "cp1252"):
                try:
                    return pd.read_csv(io.BytesIO(content), encoding=enc)
                except UnicodeDecodeError:
                    continue
            return pd.read_csv(io.BytesIO(content), encoding="utf-8", errors="replace")
        elif lower.endswith((".xlsx", ".xls")):
            engine = "openpyxl" if lower.endswith(".xlsx") else "xlrd"
            xl = pd.ExcelFile(io.BytesIO(content), engine=engine)
            if len(xl.sheet_names) == 1:
                return xl.parse(xl.sheet_names[0])
            # Multiple sheets: combine with a "Sheet" column
            frames = []
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                df["_sheet"] = sheet
                frames.append(df)
            return pd.concat(frames, ignore_index=True) if frames else None
    except Exception as exc:
        logger.warning("[ANALYTICS] failed to load %s: %s", filename, exc)
    return None


def _safe_val(val: Any) -> Any:
    """Convert numpy/pandas scalars to JSON-safe Python types."""
    try:
        import numpy as np  # noqa: PLC0415
        if isinstance(val, (np.integer,)):
            return int(val)
        if isinstance(val, (np.floating,)):
            f = float(val)
            return None if f != f else round(f, 4)  # NaN → None
        if isinstance(val, (np.bool_,)):
            return bool(val)
    except ImportError:
        pass
    try:
        f = float(val)
        return None if f != f else round(f, 4)
    except Exception:
        return str(val) if val is not None else None


def _col_match(col_name: str, query_lower: str) -> bool:
    words = set(re.sub(r"[_\-\s]+", " ", col_name.lower()).split())
    query_words = set(re.sub(r"[^\w\s]", " ", query_lower).split())
    return bool(words & query_words)


def _find_filter_value(col: pd.Series, query_lower: str) -> str | None:
    """Try to find a value from the column that appears literally in the query."""
    for val in col.dropna().unique():
        if str(val).lower() in query_lower:
            return str(val)
    return None


def analyze_dataframe(df: pd.DataFrame, query: str) -> dict:
    """
    Compute comprehensive, deterministic stats via pandas.
    Adapts depth and type of analysis based on query keywords.
    Returns a structured dict — the LLM only formats these results.
    """
    result: dict[str, Any] = {}
    q_low = query.lower()

    # ── 1. Dataset overview (always included) ─────────────────────────────────
    result["dataset_overview"] = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(df.columns),
        "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
    }

    nulls = {col: int(n) for col, n in df.isnull().sum().items() if n > 0}
    if nulls:
        result["missing_values"] = nulls

    numeric_df = df.select_dtypes(include="number")
    cat_df = df.select_dtypes(exclude="number")

    # ── 2. Full numeric summary (describe) ────────────────────────────────────
    if not numeric_df.empty:
        desc = numeric_df.describe()
        result["numeric_summary"] = {
            col: {stat: _safe_val(desc.loc[stat, col]) for stat in desc.index}
            for col in desc.columns
        }

    # ── 3. Categorical overview ────────────────────────────────────────────────
    if not cat_df.empty:
        result["categorical_summary"] = {}
        for col in list(cat_df.columns)[:8]:
            vc = df[col].value_counts().head(20)
            result["categorical_summary"][col] = {str(k): int(v) for k, v in vc.items()}

    # ── 4. Query-targeted numeric aggregations ────────────────────────────────
    targeted: dict[str, Any] = {}
    matched_num_cols = [c for c in numeric_df.columns if _col_match(c, q_low)]
    matched_cat_cols = [c for c in cat_df.columns if _col_match(c, q_low)]

    for col in matched_num_cols:
        series = df[col].dropna()
        targeted[f"{col}_stats"] = {
            "total": _safe_val(series.sum()),
            "average": _safe_val(series.mean()),
            "median": _safe_val(series.median()),
            "std_dev": _safe_val(series.std()),
            "min": _safe_val(series.min()),
            "max": _safe_val(series.max()),
            "count": int(series.count()),
        }

    # ── 5. Group-by analysis ──────────────────────────────────────────────────
    if _GROUP_WORDS.search(q_low) or matched_cat_cols:
        group_cols = matched_cat_cols if matched_cat_cols else list(cat_df.columns)[:3]
        for cat_col in group_cols[:3]:
            num_targets = matched_num_cols if matched_num_cols else list(numeric_df.columns)[:5]
            for num_col in num_targets[:5]:
                try:
                    grp = (
                        df.groupby(cat_col)[num_col]
                        .agg(["sum", "mean", "count", "min", "max"])
                        .round(4)
                        .reset_index()
                    )
                    grp.columns = [cat_col, "total", "average", "count", "min", "max"]
                    records = [{k: _safe_val(v) for k, v in row.items()} for row in grp.to_dict(orient="records")]
                    targeted[f"{num_col}_by_{cat_col}"] = records[:50]
                except Exception:
                    pass

    # ── 6. Filter / WHERE clause queries ──────────────────────────────────────
    if _FILTER_WORDS.search(q_low):
        for cat_col in list(cat_df.columns)[:5]:
            filter_val = _find_filter_value(df[cat_col], q_low)
            if filter_val:
                subset = df[df[cat_col].astype(str).str.lower() == filter_val.lower()]
                if not subset.empty:
                    sub_desc = subset[numeric_df.columns].describe() if not numeric_df.empty else None
                    targeted[f"filter_{cat_col}={filter_val}"] = {
                        "matching_rows": int(len(subset)),
                        "stats": {
                            col: {stat: _safe_val(sub_desc.loc[stat, col]) for stat in sub_desc.index}
                            for col in sub_desc.columns
                        } if sub_desc is not None else {},
                        "sample": subset.head(10).fillna("").to_dict(orient="records"),
                    }

    # ── 7. Top/bottom N queries ───────────────────────────────────────────────
    if re.search(r"\b(top|highest|most|largest|best)\b", q_low):
        for num_col in matched_num_cols or list(numeric_df.columns)[:3]:
            top_n = df.nlargest(10, num_col)
            targeted[f"top_10_{num_col}"] = top_n.fillna("").head(10).to_dict(orient="records")

    if re.search(r"\b(bottom|lowest|least|smallest|worst)\b", q_low):
        for num_col in matched_num_cols or list(numeric_df.columns)[:3]:
            bot_n = df.nsmallest(10, num_col)
            targeted[f"bottom_10_{num_col}"] = bot_n.fillna("").head(10).to_dict(orient="records")

    if targeted:
        result["query_specific_results"] = targeted

    # ── 8. Sample rows ────────────────────────────────────────────────────────
    result["sample_rows"] = df.head(10).fillna("").to_dict(orient="records")

    return result


def _fetch_and_analyze(storage_key: str, filename: str, query: str) -> tuple[str, dict]:
    """Synchronous worker — called via asyncio.to_thread to avoid blocking the event loop."""
    from app.services.storage_service import MinioStorage
    content = MinioStorage().get_bytes(storage_key)
    df = _load_dataframe(content, filename)
    if df is None or df.empty:
        logger.warning("[ANALYTICS] %s: empty or unloadable", filename)
        return filename, {}
    stats = analyze_dataframe(df, query)
    logger.info(
        "[ANALYTICS] %s: %d rows × %d cols — query=%r",
        filename, len(df), len(df.columns), query[:80],
    )
    return filename, stats


async def load_and_analyze(
    storage_key: str, filename: str, query: str
) -> tuple[str, dict]:
    """
    Fetch from MinIO, load as DataFrame, run analysis. Returns (filename, stats).
    Both MinIO fetch and pandas analysis are CPU/IO-bound; runs in a thread pool.
    """
    import asyncio
    try:
        return await asyncio.to_thread(_fetch_and_analyze, storage_key, filename, query)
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
