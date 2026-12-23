"""Read one monthly loan file of a US car loan pool: Exhibit 102 of an ABS-EE filing.

The file comes as the original XML or as a Parquet copy of it. Both give the same table.
The fields are set by 17 CFR 229.1125, Schedule AL, Item 3.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import IO

import polars as pl
from lxml import etree

# Name in the filing, our name, and type. Fixed facts first, then what changes each month.
FACTS = {
    "originationDate": ("start", "month"),
    "originalFirstPaymentDate": ("first_payment", "month"),
    "loanMaturityDate": ("end", "month"),
    "originalLoanAmount": ("amount", "number"),
    "originalLoanTerm": ("term", "number"),
    "originalInterestRatePercentage": ("start_rate", "number"),
    "originalInterestRateTypeCode": ("rate_type", "number"),
    "subvented": ("subsidy", "text"),
    "obligorCreditScore": ("score", "number"),
    "paymentToIncomePercentage": ("payment_to_income", "number"),
    "obligorIncomeVerificationLevelCode": ("income_check", "number"),
    "coObligorIndicator": ("second_borrower", "yes_no"),
    "obligorGeographicLocation": ("state", "text"),
    "vehicleManufacturerName": ("make", "text"),
    "vehicleNewUsedCode": ("new_or_used", "number"),
    "vehicleModelYear": ("model_year", "number"),
    "vehicleTypeCode": ("vehicle_type", "number"),
    "vehicleValueAmount": ("vehicle_value", "number"),
}
MONTHLY = {
    "reportingPeriodBeginningLoanBalanceAmount": ("opening", "number"),
    "reportingPeriodActualEndBalanceAmount": ("balance", "number"),
    "reportingPeriodScheduledPaymentAmount": ("scheduled", "number"),
    "nextReportingPeriodPaymentAmountDue": ("next_due", "number"),
    "reportingPeriodInterestRatePercentage": ("rate", "number"),
    "currentDelinquencyStatus": ("days_late", "number"),
    "totalActualAmountPaid": ("paid", "number"),
    "actualPrincipalCollectedAmount": ("principal", "number"),
    "actualInterestCollectedAmount": ("interest", "number"),
    "actualOtherCollectedAmount": ("other", "number"),
    "otherPrincipalAdjustmentAmount": ("adjustment", "number"),
    "remainingTermToMaturityNumber": ("months_left", "number"),
    "paymentExtendedNumber": ("extended", "number"),
    "modificationTypeCode": ("changed", "text"),
    "repossessedIndicator": ("repossessed", "yes_no"),
    "repossessedProceedsAmount": ("sale_proceeds", "number"),
    "chargedoffPrincipalAmount": ("charged_off", "number"),
    "recoveredAmount": ("recovered", "number"),
    "zeroBalanceCode": ("ended", "number"),
    "zeroBalanceEffectiveDate": ("ended_on", "month"),
}
ID = "assetNumber"
PERIOD = "reportingPeriodEndingDate"
WANTED = [ID, PERIOD, *FACTS, *MONTHLY]
ROWS = 50_000


def read_xml(source: str | Path | IO[bytes]) -> pl.DataFrame:
    """Read the XML loan by loan, so the memory in use stays small."""
    wanted = set(WANTED)
    parts: list[pl.DataFrame] = []
    rows: list[dict[str, str | None]] = []
    schema = dict.fromkeys(WANTED, pl.String())
    for loan in _loans(source):
        rows.append({name: loan.get(name) for name in wanted})
        if len(rows) == ROWS:
            parts.append(pl.DataFrame(rows, schema=schema))
            rows = []
    parts.append(pl.DataFrame(rows, schema=schema))
    return pl.concat(parts)


def _loans(source: str | Path | IO[bytes]) -> Iterator[dict[str, str]]:
    """Give the fields of each loan. Each part is dropped from memory once it is read."""
    loan: dict[str, str] = {}
    depth = 0
    options = {
        "events": ("start", "end"),
        "resolve_entities": False,
        "no_network": True,
        "huge_tree": True,
    }
    for event, element in etree.iterparse(source, **options):
        name = etree.QName(element).localname
        if event == "start":
            depth += 1
            continue
        depth -= 1
        if name == "assets":
            yield loan
            loan = {}
            element.clear()
            while element.getprevious() is not None:
                del element.getparent()[0]
        elif element.text and element.text.strip():
            loan[name] = element.text.strip()


def read_copy(path: str | Path) -> pl.DataFrame | None:
    """Read the Parquet copy of a filing. None if it is not a loan file, such as a page of notes."""
    names = pl.read_parquet_schema(path)
    if ID not in names or PERIOD not in names:
        return None
    return pl.read_parquet(path, columns=[name for name in WANTED if name in names])


def _number(name: str, kind: pl.DataType) -> pl.Expr:
    value = pl.col(name)
    if kind == pl.String:
        value = value.str.strip_chars().replace("", None)
    return value.cast(pl.Float64, strict=False).fill_nan(None)


def _month(name: str, kind: pl.DataType) -> pl.Expr:
    """The first day of the month. Filings write 07-31-2023 for periods and 07/2023 for loans."""
    if kind != pl.String:
        return pl.col(name).cast(pl.Date, strict=False).dt.truncate("1mo")
    text = pl.col(name).str.strip_chars()
    parts = text.str.extract_groups(r"^(?<month>\d{1,2})[-/](?:\d{1,2}[-/])?(?<year>\d{4})$").struct
    iso = text.str.extract_groups(r"^(?<year>\d{4})-(?<month>\d{1,2})").struct
    year = pl.coalesce(parts.field("year"), iso.field("year")).cast(pl.Int32)
    month = pl.coalesce(parts.field("month"), iso.field("month")).cast(pl.Int8)
    return pl.when(month.is_between(1, 12)).then(pl.date(year, month, 1))


def _yes_no(name: str, kind: pl.DataType) -> pl.Expr:
    if kind == pl.Boolean:
        return pl.col(name)
    text = pl.col(name).cast(pl.String).str.strip_chars().str.to_lowercase()
    return text.replace_strict({"true": True, "1": True, "false": False, "0": False}, default=None)


def _text(name: str) -> pl.Expr:
    return pl.col(name).cast(pl.String).str.strip_chars().str.to_uppercase().replace("", None)


def tidy(raw: pl.DataFrame) -> pl.DataFrame:
    """Give every field our name and one type. Fields that are not in the file are empty."""
    columns = [_text(ID).alias("id"), _month(PERIOD, raw.schema[PERIOD]).alias("month")]
    empty = {
        "number": pl.Float64(),
        "month": pl.Date(),
        "yes_no": pl.Boolean(),
        "text": pl.String(),
    }
    for name, (ours, kind) in (FACTS | MONTHLY).items():
        if name not in raw.columns:
            value = pl.lit(None, empty[kind])
        elif kind == "number":
            value = _number(name, raw.schema[name])
        elif kind == "month":
            value = _month(name, raw.schema[name])
        elif kind == "yes_no":
            value = _yes_no(name, raw.schema[name])
        else:
            value = _text(name)
        columns.append(value.alias(ours))
    return raw.select(columns).filter(pl.col("id").is_not_null() & pl.col("month").is_not_null())
