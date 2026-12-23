"""Learn how much money comes back after a default, and when."""

from dataclasses import dataclass

import numpy as np
import polars as pl

from rollcast import spec
from rollcast.moves import STEPS_IN_YEAR, Numbers
from rollcast.settings import Settings


@dataclass(frozen=True)
class OldDefaults:
    """Loans that are in default on the report date."""

    lost: Numbers
    age: Numbers
    balance: Numbers
    rate: Numbers


@dataclass(frozen=True)
class Recovery:
    """Share of the defaulted balance that comes back at each age. Age 0 is the default step."""

    curve: Numbers
    defaults_seen: int
    learned: bool


def default_events(loans: pl.DataFrame) -> pl.DataFrame:
    """One row for each default seen in the file, with its date and the balance that failed."""
    ordered = loans.sort("loan_id", "period")
    before = pl.col("balance").shift(1).over("loan_id")
    was = pl.col("status").shift(1).over("loan_id")
    inside = ordered.with_columns(before.alias("before"), was.alias("was")).filter(
        (pl.col("status") == "default") & (pl.col("was").fill_null("") != "default")
    )
    lost = (
        pl.when(pl.col("charged_off_amount") > 0)
        .then("charged_off_amount")
        .otherwise(pl.coalesce("before", "balance"))
    )
    inside = inside.select(
        "loan_id",
        "period",
        lost.alias("lost"),
        pl.col("was").is_not_null().alias("seen_to_fail"),
    )
    gone = ordered.filter(
        (pl.col("status") != "default")
        & (pl.col("next_status") == "default")
        & (pl.col("period") == pl.col("period").max().over("loan_id"))
    ).select(
        "loan_id",
        pl.col("period") + 1,
        pl.col("balance").alias("lost"),
        pl.lit(True).alias("seen_to_fail"),
    )
    return pl.concat([inside, gone])


def money_after_default(loans: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    """Money that came in after each default, with the number of steps since the default."""
    failed = events.select("loan_id", pl.col("period").alias("failed_at"), "lost", "seen_to_fail")
    rows = loans.filter(pl.col("status") == "default").join(failed, on="loan_id")
    age = pl.col("period") - pl.col("failed_at")
    later = pl.when(age > 0).then(pl.col("amount_paid").fill_null(0)).otherwise(0.0)
    return rows.select(
        "loan_id",
        "period",
        "seen_to_fail",
        age.alias("age"),
        (pl.col("recovered_amount").fill_null(0).clip(0) + later).alias("money"),
    )


def learn_recovery(
    loans: pl.DataFrame, settings: Settings, built_in: Numbers | None = None
) -> Recovery:
    """Use the typed share if there is one. If not, learn the curve from the file.

    With a built-in curve, the two are mixed: 30 defaults in the file weigh as much as the curve.
    """
    engine = spec.load("engine")
    in_month = STEPS_IN_YEAR[settings["time_step"]] / 12
    typed = settings["recovery"]
    events = default_events(loans).filter("seen_to_fail")
    curve = np.zeros(1) if built_in is None else built_in
    known = loans["recovered_amount"].is_not_null().any() or bool(
        loans.filter(pl.col("status") == "default")["amount_paid"].is_not_null().any()
    )
    last = loans["period"].max()
    if events.height and known and isinstance(last, int):
        money = money_after_default(loans, events)
        by_age = dict(money.group_by("age").agg(pl.col("money").sum()).iter_rows())
        shares, usual = [], [] if built_in is None else built_in.tolist()
        weight = 0 if built_in is None else engine["few_defaults"]
        for age in range(round(engine["recovery_months"] * in_month) + 1):
            watched = events.filter(pl.col("period") <= last - age)
            if watched.height < min(5, events.height) or watched["lost"].sum() <= 0:
                break
            found = by_age.get(age, 0.0) / float(watched["lost"].sum())
            start = usual[age] if age < len(usual) else 0.0
            shares.append((found * watched.height + start * weight) / (watched.height + weight))
        curve = np.array([*shares, *usual[len(shares) :]] or [0.0])
        curve = curve / max(1.0, float(curve.sum()))
    learned = typed["share"] is None and known and events.height > 0
    if typed["share"] is not None or typed["steps"] is not None:
        share = float(curve.sum()) if typed["share"] is None else typed["share"]
        steps = typed["steps"] or round(engine["typed_recovery_months"] * in_month)
        curve = np.concatenate([[0.0], np.full(steps, share / steps)])
    return Recovery(curve, events.height, learned)


def old_defaults(loans: pl.DataFrame, a_year: float) -> OldDefaults:
    """The loans that already failed, with what they owed then and what they owe now."""
    rows = loans.filter((pl.col("period") == 0) & (pl.col("status") == "default"))
    events = default_events(loans).select("loan_id", pl.col("period").alias("at"), "lost")
    joined = rows.join(events, on="loan_id", how="left").sort("loan_id")
    return OldDefaults(
        lost=joined["lost"].fill_null(0).to_numpy().astype(np.float64),
        age=(-joined["at"].fill_null(0)).to_numpy().astype(np.float64),
        balance=joined["balance"].to_numpy().astype(np.float64),
        rate=joined["interest_rate"].to_numpy().astype(np.float64) / a_year,
    )


def recoveries(curve: Numbers, new: list[float], old: OldDefaults) -> list[float]:
    """Money that comes back at each step, from new defaults and from old ones."""
    result = []
    for step in range(len(new)):
        money = sum(new[step - age] * curve[age] for age in range(min(step + 1, len(curve))))
        ages = (old.age + step + 1).astype(np.int64)
        known = ages < len(curve)
        money += float((old.lost[known] * curve[ages[known]]).sum())
        result.append(float(money))
    return result
