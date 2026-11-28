from typing import Annotated

from pydantic import Field

from train_ticket_prices.price_source.bilkom import (
    BilkomPriceQuote,
    BilkomPriceSourceService,
)
from train_ticket_prices.price_source.koleo import (
    KoleoPriceQuote,
    KoleoPriceSourceService,
)

AnyPriceSourceService = Annotated[
    BilkomPriceSourceService | KoleoPriceSourceService,
    Field(discriminator="type"),
]
AnyPriceQuote = Annotated[
    BilkomPriceQuote | KoleoPriceQuote,
    Field(discriminator="source"),
]
