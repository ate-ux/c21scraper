from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup, Tag
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PUBLIC_DIR = BASE_DIR.parent / "public"

app = FastAPI(title="Century 21 Scraper", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

USER_AGENT = (
    "Mozilla/5.0 (compatible; C21Scraper/1.0; +https://www.century21.com/)"
)


class ScrapeRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=2_000)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        parsed = urlparse(value)
        hostname = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("L’URL doit commencer par http:// ou https://.")
        if not hostname or not (
            hostname == "century21.com" or hostname.endswith(".century21.com")
        ):
            raise ValueError("L’URL doit appartenir au domaine century21.com.")
        return value


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def first_text(node: Tag, selectors: list[str]) -> str | None:
    for selector in selectors:
        found = node.select_one(selector)
        if found:
            text = clean_text(found.get_text(" ", strip=True))
            if text:
                return text
    return None


def parse_number(value: str | None) -> float | None:
    if not value:
        return None
    compact = value.replace("\u00a0", " ").strip()
    digits = re.sub(r"[^0-9.,]", "", compact)
    if not digits:
        return None
    if "," in digits:
        digits = digits.replace(",", "")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        return float(digits)
    except ValueError:
        return None


def display_number(value: float | None, decimals: int = 0) -> str:
    if value is None:
        return ""
    if decimals:
        return f"{value:,.{decimals}f}"
    return f"{value:,.0f}"


def find_value(node: Tag, selectors: list[str], suffixes: tuple[str, ...] = ()) -> str | None:
    value = first_text(node, selectors)
    if value:
        for suffix in suffixes:
            value = re.sub(re.escape(suffix), "", value, flags=re.IGNORECASE).strip()
    return value or None


def locality_from_address(address: str | None) -> str | None:
    if not address:
        return None
    match = re.search(r",\s*([^,]+),\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?\s*$", address)
    return clean_text(match.group(1)) if match else None


def extract_card(card: Tag) -> dict[str, Any]:
    price_raw = find_value(
        card,
        [
            "span.price",
            ".listing-price",
            "[class*='listing-price']",
            "[class*='price']",
            "[data-testid*='price']",
        ],
    )
    address = find_value(
        card,
        [
            "h3.address",
            ".property-address",
            "[class*='property-address']",
            "[data-testid*='address']",
            "address",
        ],
    )
    city = find_value(card, [
        ".property-city",
        "[class*='property-city']",
        "[data-testid*='city']",
    ])
    city = city or locality_from_address(address)
    if address and city and city.lower() not in address.lower():
        address = f"{address}, {city}"

    beds = find_value(
        card,
        ["span.bed-info", ".property-beds", "[class*='bed-info']", "[class*='beds']"],
        (" beds", " bed"),
    )
    baths = find_value(
        card,
        ["span.bath-info", ".property-baths", "[class*='bath-info']", "[class*='baths']"],
        (" baths", " bath"),
    )
    area = find_value(
        card,
        ["span.sq-ft-info", ".property-sqft", "[class*='sq-ft']", "[class*='sqft']"],
        (" sq. ft.", " sq ft", " sqft"),
    )
    status = find_value(
        card,
        ["span.status-value", ".status-value", "[class*='status']", "[data-testid*='status']"],
    )
    link_node = card.select_one("a[href]")
    link = link_node.get("href") if link_node else None

    return {
        "Price": price_raw,
        "Price numeric": parse_number(price_raw),
        "Address": address,
        "Locality": city,
        "Beds": parse_number(beds),
        "Baths": parse_number(baths),
        "Area (sq-ft)": parse_number(area),
        "Status": status,
        "Listing URL": link,
    }


def extract_jsonld(soup: BeautifulSoup) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for script in soup.select("script[type='application/ld+json']"):
        try:
            payload = json.loads(script.string or script.get_text())
        except (TypeError, json.JSONDecodeError):
            continue
        candidates = payload if isinstance(payload, list) else [payload]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("@type", "")).lower()
            if not any(token in item_type for token in ("house", "residence", "product", "offer")):
                continue
            address = item.get("address")
            if isinstance(address, dict):
                address_text = ", ".join(
                    str(address.get(key))
                    for key in ("streetAddress", "addressLocality", "addressRegion", "postalCode")
                    if address.get(key)
                )
                locality = address.get("addressLocality")
            else:
                address_text, locality = clean_text(address), None
            offers = item.get("offers") if isinstance(item.get("offers"), dict) else {}
            price = offers.get("price") or item.get("price")
            records.append(
                {
                    "Price": f"${price}" if price is not None else None,
                    "Price numeric": parse_number(str(price)) if price is not None else None,
                    "Address": address_text,
                    "Locality": locality,
                    "Beds": parse_number(str(item.get("numberOfRooms"))) if item.get("numberOfRooms") else None,
                    "Baths": None,
                    "Area (sq-ft)": None,
                    "Status": clean_text(item.get("availability")),
                    "Listing URL": clean_text(item.get("url")),
                }
            )
    return records


def unique_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str | None]] = set()
    for record in records:
        key = (record.get("Address"), record.get("Listing URL"))
        if not any(record.get(column) for column in ("Price", "Address", "Locality", "Beds", "Baths", "Area (sq-ft)", "Status")):
            continue
        if key in seen and key != (None, None):
            continue
        seen.add(key)
        result.append(record)
    return result


def scrape_page(url: str, html_text: str | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    if html_text is not None:
        soup = BeautifulSoup(html_text, "html.parser")
        final_url, status_code = url, 200
    else:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            timeout=25,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        final_url, status_code = str(response.url), response.status_code

    cards = soup.select("li.container-card, article.container-card, [data-testid='listing-card']")
    records = unique_records([extract_card(card) for card in cards])
    if not records:
        records = unique_records(extract_jsonld(soup))

    if not records:
        title = clean_text(soup.title.get_text()) if soup.title else "page sans titre"
        raise ValueError(
            f"Aucune annonce exploitable n’a été trouvée dans {title}. "
            "La page est peut-être chargée en JavaScript ou sa structure a changé."
        )

    columns = [
        "Price", "Price numeric", "Address", "Locality", "Beds", "Baths",
        "Area (sq-ft)", "Status", "Listing URL",
    ]
    dataframe = pd.DataFrame(records).reindex(columns=columns)
    dataframe = dataframe.drop_duplicates(subset=["Address", "Listing URL"], keep="first")
    dataframe = dataframe.where(pd.notna(dataframe), None)

    numeric = dataframe["Price numeric"].dropna()
    areas = dataframe["Area (sq-ft)"].dropna()
    stats = {
        "count": int(len(dataframe)),
        "average_price": round(float(numeric.mean()), 2) if not numeric.empty else None,
        "median_price": round(float(median(numeric.tolist())), 2) if not numeric.empty else None,
        "average_area": round(float(areas.mean()), 2) if not areas.empty else None,
        "localities": int(dataframe["Locality"].dropna().nunique()),
    }
    return dataframe, {"stats": stats, "source": final_url, "status_code": status_code}


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/manus-routes.json", include_in_schema=False)
def routes_manifest() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "manus-routes.json", media_type="application/json")


@app.post("/api/scrape")
def scrape(request: ScrapeRequest) -> dict[str, Any]:
    try:
        dataframe, metadata = scrape_page(request.url)
    except requests.RequestException as exc:
        detail = "Impossible de récupérer la page distante. Vérifie l’URL et réessaie."
        if getattr(exc, "response", None) is not None:
            detail += f" (HTTP {exc.response.status_code})"
        raise HTTPException(status_code=502, detail=detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    records = dataframe.to_dict(orient="records")
    for record in records:
        for key in ("Price numeric", "Beds", "Baths", "Area (sq-ft)"):
            if record.get(key) is not None:
                record[key] = float(record[key])
    return {"data": records, **metadata}
