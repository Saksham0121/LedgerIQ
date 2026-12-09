"""Merchants the name list doesn't know ("unknown" category) get a category from the LLM, in one
batched and cached call, and the dataset's expenses are updated before the rules run."""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, create_model
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Dataset
from app.services import enrich
from app.services.llm import cache, client
from app.services.llm.pii import Masker

log = logging.getLogger(__name__)
TEMPLATE_VERSION = "merchant-v1"
BATCH = 100
SYSTEM = """You classify card-statement merchant names into expense categories.
Answer with one category per merchant from the allowed list, copying each merchant string
exactly. Use "unknown" when the name doesn't make the category clear. Tokens such as
EMP_3F09A1 stand for people: a merchant containing one is "unknown"."""


@lru_cache
def answer_model() -> type[BaseModel]:
    categories = yaml.safe_load(enrich.MERCHANTS_FILE.read_text())
    allowed = tuple(sorted(categories)) + (enrich.UNKNOWN,)
    item = create_model(
        "MerchantCategory",
        __config__=ConfigDict(extra="forbid"),
        merchant=(str, ...),
        category=(Literal[allowed], ...),
    )
    return create_model(
        "MerchantCategories", __config__=ConfigDict(extra="forbid"), merchants=(list[item], ...)
    )


def classify_unknown(db: Session, dataset: Dataset) -> dict:
    path = Path(dataset.parquet_path or "") / "expenses.parquet"
    if not path.exists():
        return {"skipped": "no expense claims"}
    expenses = pl.read_parquet(path)
    unknown = (
        expenses.filter(pl.col("merchant_category") == enrich.UNKNOWN)["merchant_clean"]
        .drop_nulls()
        .unique()
        .sort()
        .to_list()
    )
    if not unknown:
        return {"unknown": 0}
    if not client.available():
        return {"unknown": len(unknown), "skipped": "no ANTHROPIC_API_KEY"}

    masker = Masker.for_dataset(path.parent)
    masked = {name: masker.mask(name) for name in unknown}
    found: dict[str, str] = {}
    todo = []
    for name, sent in masked.items():
        hit = cache.get(db, cache.key(TEMPLATE_VERSION, sent))
        if hit is not None:
            found[name] = hit["category"]
        else:
            todo.append(name)
    by_sent = {masked[name]: name for name in todo}
    model = get_settings().llm_model
    for start in range(0, len(todo), BATCH):
        batch = [masked[name] for name in todo[start : start + BATCH]]
        try:
            result = client.ask(SYSTEM, {"merchants": batch}, answer_model())
        except client.LLMError as error:
            log.warning("merchant categories for %s names skipped: %s", len(batch), error)
            continue
        for item in result.merchants:
            if (name := by_sent.get(item.merchant)) is not None:
                found[name] = item.category
                cache.put(
                    db,
                    cache.key(TEMPLATE_VERSION, item.merchant),
                    {"category": item.category},
                    model,
                )
    db.commit()

    learned = {n: c for n, c in found.items() if c != enrich.UNKNOWN}
    if learned:
        mapping = pl.DataFrame({"merchant_clean": list(learned), "learned": list(learned.values())})
        updated = (
            expenses.join(mapping, on="merchant_clean", how="left")
            .with_columns(
                merchant_category=pl.when(pl.col("merchant_category") == enrich.UNKNOWN)
                .then(pl.coalesce("learned", "merchant_category"))
                .otherwise("merchant_category")
            )
            .drop("learned")
        )
        partial = path.with_suffix(".tmp")
        updated.write_parquet(partial)
        partial.replace(path)  # atomic: a reader never sees half a file
    return {"unknown": len(unknown), "categorized": len(learned)}
