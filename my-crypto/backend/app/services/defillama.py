from __future__ import annotations

import logging
from typing import Any

import httpx

from app.services.http import BaseHTTPClient, retry_policy

logger = logging.getLogger(__name__)

BASE_URL = "https://api.llama.fi"


class DefiLlamaClient(BaseHTTPClient):
    BUCKET = "defillama"

    def __init__(self, transport: httpx.BaseTransport | None = None):
        super().__init__(BASE_URL, {}, transport)

    @retry_policy
    def protocols(self) -> list[dict]:
        return self._get_cached("/protocols", None, "llama:protocols", ttl=12 * 3600)

    def find_protocol(self, name: str, symbol: str) -> dict | None:
        lowered_name = name.lower()
        lowered_symbol = symbol.lower()
        exact_symbol: list[dict] = []
        exact_name: list[dict] = []
        for protocol in self.protocols():
            p_name = str(protocol.get("name", "")).lower()
            p_symbol = str(protocol.get("symbol", "")).lower()
            if p_symbol == lowered_symbol:
                exact_symbol.append(protocol)
            if p_name == lowered_name:
                exact_name.append(protocol)
        if exact_name:
            return exact_name[0]
        if len(exact_symbol) == 1:
            return exact_symbol[0]
        return None

    def protocol_tvl(self, name: str, symbol: str) -> dict[str, Any] | None:
        protocol = self.find_protocol(name, symbol)
        if protocol is None:
            return None
        return {
            "slug": protocol.get("slug"),
            "name": protocol.get("name"),
            "tvl": protocol.get("tvl"),
            "chain": protocol.get("chain"),
            "change_1d": protocol.get("change_1d"),
            "change_7d": protocol.get("change_7d"),
            "category": protocol.get("category"),
            "source": "defillama",
        }
