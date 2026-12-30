"""A small client for the web service behind https://web.moneylover.me/.

Money Lover does not document this service. The requests follow what its own website
sends, as also used by leMaik/moneylover-cli and ferdhika31/moneylover-mcp.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

API_BASE = "https://web.moneylover.me/api"
TOKEN_URL = "https://oauth.moneylover.me/token"


class MoneyLoverError(RuntimeError):
    """Money Lover answered, and said no."""


class SiteUnavailable(MoneyLoverError):
    """The website is down, unreachable, or answers with something unexpected."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never carry the sign-in along to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


class MoneyLoverClient:
    def __init__(self, api_base: str = API_BASE, token_url: str = TOKEN_URL, timeout: int = 30):
        self._api_base = api_base
        self._token_url = token_url
        self._timeout = timeout
        self._token = ""
        self._opener = urllib.request.build_opener(_NoRedirect)

    def login(self, email: str, password: str) -> None:
        start = self._data(self._send(f"{self._api_base}/user/login-url", b"", {}))
        try:
            request_token = start["request_token"]
            client_id = parse_qs(urlparse(start["login_url"]).query)["client"][0]
        except (KeyError, TypeError, IndexError):
            raise SiteUnavailable("Money Lover's sign-in page has changed") from None
        answer = self._send(
            self._token_url,
            json.dumps({"email": email, "password": password}).encode(),
            {
                "Authorization": f"Bearer {request_token}",
                "Client": client_id,
                "Content-Type": "application/json; charset=utf-8",
            },
            refused="Money Lover did not accept that email and password",
        )
        if not answer.get("access_token"):
            raise MoneyLoverError("Money Lover did not accept that email and password")
        self._token = answer["access_token"]

    def use_token(self, token: str) -> None:
        self._token = token.strip().removeprefix("AuthJWT").strip()

    def wallets(self) -> list[dict[str, Any]]:
        wallets = self._list(self._form("/wallet/list", {}), "wallets")
        return [w for w in wallets if not w.get("isDelete") and not w.get("archived")]

    def categories(self, wallet_id: str) -> list[dict[str, Any]]:
        return self._list(self._form("/category/list", {"walletId": wallet_id}), "categories")

    def transactions(self, wallet_id: str, start: date, end: date) -> list[dict[str, Any]]:
        data = self._json(
            "/transaction/list",
            {"walletId": wallet_id, "startDate": start.isoformat(), "endDate": end.isoformat()},
        )
        found = data.get("transactions") if isinstance(data, dict) else None
        return self._list(found, "transactions")

    def add(self, wallet_id: str, category_id: str, amount: Decimal, note: str, day: date) -> None:
        self._json(
            "/transaction/add",
            {
                "with": [],
                "account": wallet_id,
                "category": category_id,
                "amount": plain(amount),
                "note": note,
                "displayDate": day.isoformat(),
            },
        )

    @staticmethod
    def _list(value: Any, what: str) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            raise SiteUnavailable(f"Money Lover did not send the list of {what}")
        return value

    def _form(self, path: str, fields: dict[str, str]) -> Any:
        return self._call(path, urlencode(fields).encode(), "application/x-www-form-urlencoded")

    def _json(self, path: str, body: dict[str, Any]) -> Any:
        return self._call(path, json.dumps(body).encode(), "application/json")

    def _call(self, path: str, body: bytes, content_type: str) -> Any:
        headers = {"Authorization": f"AuthJWT {self._token}", "Content-Type": content_type}
        return self._data(self._send(self._api_base + path, body, headers))

    @staticmethod
    def _data(answer: dict[str, Any]) -> Any:
        if answer.get("error") or answer.get("e"):
            reason = answer.get("msg") or answer.get("message") or "no reason given"
            raise MoneyLoverError(f"Money Lover refused: {reason}")
        return answer.get("data")

    def _send(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        refused: str = "Money Lover refused the request. The sign-in may have ended",
    ) -> dict[str, Any]:
        headers = {"User-Agent": "moneylover-import/2.0", "Accept": "application/json", **headers}
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                answer = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500 and exc.code not in (404, 429):
                raise MoneyLoverError(f"{refused} (code {exc.code})") from None
            raise SiteUnavailable(f"Money Lover's website answered with error {exc.code}") from None
        except (OSError, ValueError):
            # No connection, a timeout, or a web page where data should be.
            raise SiteUnavailable("Money Lover's website is not answering properly") from None
        if not isinstance(answer, dict):
            raise SiteUnavailable("Money Lover's website is not answering properly")
        return answer


def plain(amount: Decimal) -> str:
    """12.500 -> "12.5", 100 -> "100", never "1E+2"."""
    text = format(amount, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text
