"""Provider Amazon tramite Product Advertising API 5.0 (operazione SearchItems).

Usa solo l'API ufficiale (nessuno scraping). Le richieste sono firmate con AWS Signature V4.
Documentazione: https://webservices.amazon.com/paapi5/documentation/search-items.html
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
from datetime import datetime, timezone

import httpx

from .base import SearchError, SearchProvider, SearchResult, parse_delivery_days

log = logging.getLogger(__name__)

SERVICE = "ProductAdvertisingAPI"
PATH = "/paapi5/searchitems"
TARGET = "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.SearchItems"

RESOURCES = [
    "ItemInfo.Title",
    "Images.Primary.Medium",
    "Offers.Listings.Price",
    "Offers.Listings.Availability.Message",
    "Offers.Listings.Availability.Type",
    "Offers.Listings.DeliveryInfo.IsPrimeEligible",
    "CustomerReviews.Count",
    "CustomerReviews.StarRating",
]


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def sign_request(access_key: str, secret_key: str, region: str, host: str, body: str,
                 now: datetime | None = None) -> dict[str, str]:
    """Restituisce gli header firmati (AWS SigV4) per una chiamata SearchItems."""
    now = now or datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    headers = {
        "content-encoding": "amz-1.0",
        "content-type": "application/json; charset=utf-8",
        "host": host,
        "x-amz-date": amz_date,
        "x-amz-target": TARGET,
    }
    signed_headers = ";".join(sorted(headers))
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    payload_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical_request = "\n".join(["POST", PATH, "", canonical_headers, signed_headers, payload_hash])
    scope = f"{date_stamp}/{region}/{SERVICE}/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_signing = _sign(_sign(_sign(k_date, region), SERVICE), "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return headers


class AmazonPAAPIProvider(SearchProvider):
    name = "amazon_paapi"
    is_demo = False

    # La PA-API concede inizialmente ~1 richiesta/secondo: rispettiamo il limite.
    MIN_INTERVAL = 1.1

    def __init__(self, access_key: str, secret_key: str, partner_tag: str,
                 host: str = "webservices.amazon.it", region: str = "eu-west-1",
                 marketplace: str = "www.amazon.it", timeout: float = 10.0):
        if not (access_key and secret_key and partner_tag):
            raise SearchError("Credenziali Amazon PA-API mancanti: controlla il file .env")
        self.access_key = access_key
        self.secret_key = secret_key
        self.partner_tag = partner_tag
        self.host = host
        self.region = region
        self.marketplace = marketplace
        self.timeout = timeout
        self._lock = threading.Lock()
        self._last_call = 0.0

    def _throttle(self) -> None:
        with self._lock:
            wait = self.MIN_INTERVAL - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
        payload = {
            "Keywords": query,
            "Resources": RESOURCES,
            "PartnerTag": self.partner_tag,
            "PartnerType": "Associates",
            "Marketplace": self.marketplace,
            "SearchIndex": "All",
            "ItemCount": max(1, min(10, int(max_results))),
        }
        body = json.dumps(payload)
        url = f"https://{self.host}{PATH}"

        for attempt in range(2):  # un retry su 429/5xx
            self._throttle()
            headers = sign_request(self.access_key, self.secret_key, self.region, self.host, body)
            try:
                resp = httpx.post(url, content=body.encode("utf-8"), headers=headers, timeout=self.timeout)
            except httpx.TimeoutException as exc:
                log.warning("Timeout PA-API per '%s' (tentativo %d)", query, attempt + 1)
                if attempt == 1:
                    raise SearchError(f"Timeout durante la ricerca di '{query}'") from exc
                continue
            except httpx.HTTPError as exc:
                raise SearchError(f"Errore di rete: {exc}") from exc

            if resp.status_code in (429, 500, 502, 503) and attempt == 0:
                log.warning("PA-API HTTP %s per '%s', ritento tra 2s", resp.status_code, query)
                time.sleep(2)
                continue
            return self._parse(resp, query)
        return []

    def _parse(self, resp: httpx.Response, query: str) -> list[SearchResult]:
        try:
            data = resp.json()
        except ValueError as exc:
            raise SearchError(f"Risposta non valida da Amazon (HTTP {resp.status_code})") from exc

        errors = data.get("Errors") or []
        if errors:
            code = errors[0].get("Code", "")
            msg = errors[0].get("Message", "")
            if code == "NoResults":
                return []
            log.error("PA-API errore %s: %s", code, msg)
            hints = {
                "InvalidSignature": "firma non valida: verifica chiavi e orologio di sistema",
                "UnrecognizedClient": "Access Key non riconosciuta",
                "InvalidPartnerTag": "Partner Tag non valido per amazon.it",
                "AccessDeniedException": "account non abilitato alla PA-API (servono vendite qualificate)",
                "TooManyRequests": "troppe richieste, riprova tra poco",
                "RequestThrottled": "troppe richieste, riprova tra poco",
            }
            raise SearchError(f"Amazon: {hints.get(code, msg or code)}")
        if resp.status_code >= 400:
            raise SearchError(f"Amazon ha risposto HTTP {resp.status_code}")

        items = (data.get("SearchResult") or {}).get("Items") or []
        return [self._item_to_result(it) for it in items]

    @staticmethod
    def _item_to_result(item: dict) -> SearchResult:
        title = (((item.get("ItemInfo") or {}).get("Title") or {}).get("DisplayValue")) or item.get("ASIN", "")
        listings = ((item.get("Offers") or {}).get("Listings")) or []
        listing = listings[0] if listings else {}
        price_info = listing.get("Price") or {}
        availability = listing.get("Availability") or {}
        delivery = listing.get("DeliveryInfo") or {}
        reviews = item.get("CustomerReviews") or {}
        star = (reviews.get("StarRating") or {}).get("Value")
        avail_type = availability.get("Type")
        if not listing:
            available = False
        elif avail_type is None:
            available = None
        else:
            available = avail_type in ("Now", "Backorderable", "Preorderable", "IndividualOrder")
        msg = availability.get("Message")
        return SearchResult(
            asin=item.get("ASIN", ""),
            title=title,
            url=item.get("DetailPageURL", ""),
            price=price_info.get("Amount"),
            currency=price_info.get("Currency", "EUR"),
            rating=float(star) if star is not None else None,
            review_count=reviews.get("Count"),
            available=available,
            availability_text=msg,
            delivery_days=parse_delivery_days(msg),
            is_prime=bool(delivery.get("IsPrimeEligible")),
            image_url=(((item.get("Images") or {}).get("Primary") or {}).get("Medium") or {}).get("URL"),
        )
