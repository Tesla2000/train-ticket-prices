from typing import Literal
from urllib.parse import urlencode

from train_ticket_prices.price_source._price_quote import PriceQuote
from train_ticket_prices.price_source.types import PriceSourceType

BILKOM_SEARCH = "https://bilkom.pl/podroz"


class BilkomPriceQuote(PriceQuote):
    source: Literal[PriceSourceType.BILKOM] = PriceSourceType.BILKOM
    origin_name: str = ""
    destination_name: str = ""
    origin_id: str = ""
    destination_id: str = ""

    def link(self) -> str:
        origin = (
            self.origin_name or self.origin.value.replace("-", " ").title()
        )
        destination = self.destination_name or (
            self.destination.value.replace("-", " ").title()
        )
        query = urlencode(
            (
                ("basketKey", ""),
                ("carrierKeys", ""),
                ("trainGroupKeys", ""),
                ("returnForOrderKey", ""),
                ("fromStation", origin),
                ("toStation", destination),
                ("poczatkowa", self.origin_id or origin),
                ("docelowa", self.destination_id or destination),
                ("middleStation1", ""),
                ("posrednia1", ""),
                ("posrednia1czas", ""),
                ("middleStation2", ""),
                ("posrednia2", ""),
                ("posrednia2czas", ""),
                ("data", f"{self.departure:%d%m%Y%H%M}"),
                ("date", f"{self.departure:%d/%m/%Y}"),
                ("time", f"{self.departure:%H:%M}"),
                ("minChangeTime", ""),
                ("przyjazd", "false"),
                ("_csrf", ""),
            )
        )
        return f"{BILKOM_SEARCH}?{query}"
