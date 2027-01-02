from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.channel_summary_attempt_outcomes import ChannelSummaryAttemptOutcomes
  from ..models.channel_summary_by_state import ChannelSummaryByState





T = TypeVar("T", bound="ChannelSummary")



@_attrs_define
class ChannelSummary:
    """ 
        Attributes:
            attempt_outcomes (ChannelSummaryAttemptOutcomes):
            attempts (int):
            by_state (ChannelSummaryByState):
            channel (str):
            deliveries (int):
            last_error (None | str):
            last_error_at (None | str):
            max_ms (int | None):
            p95_ms (int | None):
            retried (int):
     """

    attempt_outcomes: ChannelSummaryAttemptOutcomes
    attempts: int
    by_state: ChannelSummaryByState
    channel: str
    deliveries: int
    last_error: None | str
    last_error_at: None | str
    max_ms: int | None
    p95_ms: int | None
    retried: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.channel_summary_attempt_outcomes import ChannelSummaryAttemptOutcomes # noqa: PLC0415
        from ..models.channel_summary_by_state import ChannelSummaryByState # noqa: PLC0415
        attempt_outcomes = self.attempt_outcomes.to_dict()

        attempts = self.attempts

        by_state = self.by_state.to_dict()

        channel = self.channel

        deliveries = self.deliveries

        last_error: None | str
        last_error = self.last_error

        last_error_at: None | str
        last_error_at = self.last_error_at

        max_ms: int | None
        max_ms = self.max_ms

        p95_ms: int | None
        p95_ms = self.p95_ms

        retried = self.retried


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "attempt_outcomes": attempt_outcomes,
            "attempts": attempts,
            "by_state": by_state,
            "channel": channel,
            "deliveries": deliveries,
            "last_error": last_error,
            "last_error_at": last_error_at,
            "max_ms": max_ms,
            "p95_ms": p95_ms,
            "retried": retried,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.channel_summary_attempt_outcomes import ChannelSummaryAttemptOutcomes # noqa: PLC0415
        from ..models.channel_summary_by_state import ChannelSummaryByState # noqa: PLC0415
        d = dict(src_dict)
        attempt_outcomes = ChannelSummaryAttemptOutcomes.from_dict(d.pop("attempt_outcomes"))




        attempts = d.pop("attempts")

        by_state = ChannelSummaryByState.from_dict(d.pop("by_state"))




        channel = d.pop("channel")

        deliveries = d.pop("deliveries")

        def _parse_last_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_error = _parse_last_error(d.pop("last_error"))


        def _parse_last_error_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_error_at = _parse_last_error_at(d.pop("last_error_at"))


        def _parse_max_ms(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        max_ms = _parse_max_ms(d.pop("max_ms"))


        def _parse_p95_ms(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        p95_ms = _parse_p95_ms(d.pop("p95_ms"))


        retried = d.pop("retried")

        channel_summary = cls(
            attempt_outcomes=attempt_outcomes,
            attempts=attempts,
            by_state=by_state,
            channel=channel,
            deliveries=deliveries,
            last_error=last_error,
            last_error_at=last_error_at,
            max_ms=max_ms,
            p95_ms=p95_ms,
            retried=retried,
        )


        channel_summary.additional_properties = d
        return channel_summary

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
