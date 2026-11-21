from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.http_validation_error import HTTPValidationError
from ...models.operations_report import OperationsReport
from ...types import UNSET, Unset
from typing import cast



def _get_kwargs(
    *,
    days: int | Unset = 7,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["days"] = days


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/reports/operations",
        "params": params,
    }


    return _kwargs



def _parse_response(*, client: AuthenticatedClient | Client, response: httpx.Response) -> HTTPValidationError | OperationsReport | None:
    if response.status_code == 200:
        response_200 = OperationsReport.from_dict(response.json())



        return response_200

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())



        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(*, client: AuthenticatedClient | Client, response: httpx.Response) -> Response[HTTPValidationError | OperationsReport]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 7,

) -> Response[HTTPValidationError | OperationsReport]:
    """ What should have alerted, what was sent, what stayed undelivered

     Over the last `days` days: rule firing transitions and whether each left a notification row;
    notifications and per-channel deliveries and attempts; failed deliveries, input outages and rules
    without data. Read-only; lists are capped at 50 items, counts are not.

    Args:
        days (int | Unset): Window length, ending now. Default: 7.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | OperationsReport]
     """


    kwargs = _get_kwargs(
        days=days,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 7,

) -> HTTPValidationError | OperationsReport | None:
    """ What should have alerted, what was sent, what stayed undelivered

     Over the last `days` days: rule firing transitions and whether each left a notification row;
    notifications and per-channel deliveries and attempts; failed deliveries, input outages and rules
    without data. Read-only; lists are capped at 50 items, counts are not.

    Args:
        days (int | Unset): Window length, ending now. Default: 7.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | OperationsReport
     """


    return sync_detailed(
        client=client,
days=days,

    ).parsed

async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 7,

) -> Response[HTTPValidationError | OperationsReport]:
    """ What should have alerted, what was sent, what stayed undelivered

     Over the last `days` days: rule firing transitions and whether each left a notification row;
    notifications and per-channel deliveries and attempts; failed deliveries, input outages and rules
    without data. Read-only; lists are capped at 50 items, counts are not.

    Args:
        days (int | Unset): Window length, ending now. Default: 7.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | OperationsReport]
     """


    kwargs = _get_kwargs(
        days=days,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: AuthenticatedClient,
    days: int | Unset = 7,

) -> HTTPValidationError | OperationsReport | None:
    """ What should have alerted, what was sent, what stayed undelivered

     Over the last `days` days: rule firing transitions and whether each left a notification row;
    notifications and per-channel deliveries and attempts; failed deliveries, input outages and rules
    without data. Read-only; lists are capped at 50 items, counts are not.

    Args:
        days (int | Unset): Window length, ending now. Default: 7.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | OperationsReport
     """


    return (await asyncio_detailed(
        client=client,
days=days,

    )).parsed
