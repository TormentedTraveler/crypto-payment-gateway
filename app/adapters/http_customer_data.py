"""Fetches customer data from the merchant's own service: GET <callback_url>/customers/<id>."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import quote

from app.domain.errors import CustomerNotFound, InvalidCustomerData, MerchantDataUnavailable
from app.domain.models import Merchant


class HttpCustomerDataClient:
    def __init__(self, timeout: float = 5.0):
        self.timeout = timeout

    def fetch(self, merchant: Merchant, customer_id: str) -> dict:
        url = f"{merchant.callback_url}/customers/{quote(customer_id)}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise CustomerNotFound(f"Merchant does not know customer '{customer_id}'")
            raise MerchantDataUnavailable(f"merchant answered HTTP {e.code}")
        except json.JSONDecodeError:
            raise InvalidCustomerData("merchant returned invalid JSON")
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise MerchantDataUnavailable(f"merchant unreachable: {e}")
