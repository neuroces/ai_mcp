"""Thin synchronous client for the Allen Brain Atlas RMA REST API.

The RMA ("RESTful Model Access") API answers queries against a single endpoint:

    http://api.brain-map.org/api/v2/data/query.json

A query is encoded entirely in the ``criteria`` URL parameter, composed of stages:

    model::<Model>,rma::criteria,<criteria>,rma::include,<include>,rma::options[...]

Responses share a common envelope::

    {"success": true, "start_row": 0, "num_rows": 50, "total_rows": 1327, "msg": [ ... ]}

No API key or auth is required. The default page size is 50 and the maximum is
2000 rows per request, so this client paginates with ``start_row``/``num_rows``
until ``total_rows`` is exhausted. Requests are serialized with a small inter-request
delay to stay polite to the public API.
"""

from __future__ import annotations

import time
from types import TracebackType

import httpx

DEFAULT_BASE_URL = "http://api.brain-map.org/api/v2/data/query.json"

#: RMA hard cap on rows returned per request.
MAX_PAGE_SIZE = 2000

#: Safety valve so a runaway query can never loop forever.
MAX_PAGES = 1000


class RMAError(RuntimeError):
    """Raised when the RMA API returns ``success: false`` or an unusable response."""


class RMAClient:
    """A small, polite, paginating client for the Allen RMA API.

    Args:
        base_url: RMA query endpoint.
        timeout: Per-request timeout in seconds.
        max_retries: Number of retries on transient transport/5xx errors.
        page_size: Rows requested per page (clamped to ``MAX_PAGE_SIZE``).
        min_request_interval: Minimum seconds between requests (politeness throttle).
        client: Optional pre-built ``httpx.Client`` (mainly for testing).
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 3,
        page_size: int = MAX_PAGE_SIZE,
        min_request_interval: float = 0.2,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url
        self.max_retries = max_retries
        self.page_size = min(page_size, MAX_PAGE_SIZE)
        self.min_request_interval = min_request_interval
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)
        self._last_request_at: float | None = None

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> RMAClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- query building ----------------------------------------------------

    @staticmethod
    def build_criteria(
        model: str,
        *,
        criteria: str | None = None,
        include: str | None = None,
        order: str | None = None,
        only: str | None = None,
        start_row: int = 0,
        num_rows: int = MAX_PAGE_SIZE,
    ) -> str:
        """Assemble the RMA ``criteria`` parameter string for one page."""
        parts = [f"model::{model}"]
        if criteria:
            parts.append(f"rma::criteria,{criteria}")
        if include:
            parts.append(f"rma::include,{include}")

        options = f"[start_row$eq{start_row}][num_rows$eq{num_rows}]"
        if order:
            options += f"[order$eq'{order}']"
        if only:
            options += f"[only$eq'{only}']"
        parts.append(f"rma::options{options}")
        return ",".join(parts)

    # -- HTTP --------------------------------------------------------------

    def _throttle(self) -> None:
        if self.min_request_interval <= 0 or self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        wait = self.min_request_interval - elapsed
        if wait > 0:
            time.sleep(wait)

    def _get(self, criteria: str) -> dict:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self._client.get(self.base_url, params={"criteria": criteria})
                self._last_request_at = time.monotonic()
                if response.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"server error {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                return response.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise RMAError(f"RMA request failed after retries: {exc}") from exc
        # Unreachable, but keeps type-checkers satisfied.
        raise RMAError(f"RMA request failed: {last_exc}")

    @staticmethod
    def _unwrap(envelope: dict) -> dict:
        if not isinstance(envelope, dict) or not envelope.get("success", False):
            message = envelope.get("msg") if isinstance(envelope, dict) else envelope
            raise RMAError(f"RMA query unsuccessful: {message}")
        return envelope

    # -- public query API --------------------------------------------------

    def query(
        self,
        model: str,
        *,
        criteria: str | None = None,
        include: str | None = None,
        order: str | None = None,
        only: str | None = None,
        max_rows: int | None = None,
    ) -> list[dict]:
        """Run a query and return all matching rows, paginating as needed.

        Args:
            model: RMA model name, e.g. ``"Structure"`` or ``"SectionDataSet"``.
            criteria: Raw RMA criteria clause (without the ``rma::criteria,`` prefix).
            include: Raw RMA include clause (without the ``rma::include,`` prefix).
            order: Optional sort expression, e.g. ``"structures.graph_order"``.
            only: Optional comma-separated list of fields to return.
            max_rows: Optional cap on the total number of rows fetched.

        Returns:
            A list of row dicts (the concatenated ``msg`` arrays across pages).
        """
        rows: list[dict] = []
        start_row = 0
        for _ in range(MAX_PAGES):
            page_size = self.page_size
            if max_rows is not None:
                remaining = max_rows - len(rows)
                if remaining <= 0:
                    break
                page_size = min(page_size, remaining)

            criteria_str = self.build_criteria(
                model,
                criteria=criteria,
                include=include,
                order=order,
                only=only,
                start_row=start_row,
                num_rows=page_size,
            )
            envelope = self._unwrap(self._get(criteria_str))
            page = envelope.get("msg") or []
            rows.extend(page)

            total = int(envelope.get("total_rows", len(rows)))
            returned = int(envelope.get("num_rows", len(page)))
            start_row += returned if returned else len(page)
            if not page or start_row >= total:
                break

        if max_rows is not None:
            return rows[:max_rows]
        return rows

    @staticmethod
    def _is_transient_service_error(message: object) -> bool:
        text = str(message).lower()
        return (
            "informatics service request failed" in text
            or "failed on parsing response" in text
        )

    def query_service(
        self, service_name: str, params: str = "", *, num_rows: int | None = None
    ) -> list[dict]:
        """Run a ``service::`` query and return its rows.

        Service endpoints use a different option syntax (parameters live inside the
        service brackets, not in an ``rma::options`` stage) and their envelopes omit
        ``total_rows`` and ignore pagination, so a single request returns all rows.
        Some services reject large ``num_rows`` values, so it is omitted by default.

        The mouse-connectivity service intermittently returns a transient
        ``success: false`` parse error, so this method retries those.

        Args:
            service_name: e.g. ``"mouse_connectivity_injection_structure"``.
            params: Bracketed parameter string, e.g. ``"[injection_structures$eq385]"``.
            num_rows: Optional explicit row cap; omitted by default.
        """
        criteria = f"service::{service_name}{params}"
        if num_rows is not None:
            criteria += f"[num_rows$eq{num_rows}]"

        for attempt in range(self.max_retries + 1):
            envelope = self._get(criteria)
            if isinstance(envelope, dict) and envelope.get("success"):
                return envelope.get("msg") or []
            message = envelope.get("msg") if isinstance(envelope, dict) else envelope
            if attempt < self.max_retries and self._is_transient_service_error(message):
                time.sleep(0.5 * (2**attempt))
                continue
            raise RMAError(f"Service query unsuccessful: {message}")
        raise RMAError("Service query failed after retries.")
