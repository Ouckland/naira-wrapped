from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


class ParserError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedTransaction:
    source_row: int
    transaction_date: datetime
    has_time: bool
    description: str
    amount: Decimal
    direction: str
    currency: str
    external_reference: str
    balance_after: Decimal | None


@dataclass(frozen=True)
class RowError:
    source_row: int
    message: str


@dataclass(frozen=True)
class ParseResult:
    transactions: list[ParsedTransaction]
    errors: list[RowError]
    rejected_row_count: int
