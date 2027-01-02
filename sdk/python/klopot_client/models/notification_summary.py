from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.notification_summary_by_status import NotificationSummaryByStatus
  from ..models.notification_summary_by_suppressed_reason import NotificationSummaryBySuppressedReason
  from ..models.suppressed_type import SuppressedType





T = TypeVar("T", bound="NotificationSummary")



@_attrs_define
class NotificationSummary:
    """ 
        Attributes:
            by_status (NotificationSummaryByStatus):
            by_suppressed_reason (NotificationSummaryBySuppressedReason):
            dispatch_latency_avg_ms (int | None):
            dispatch_latency_max_ms (int | None):
            tests (int):
            top_suppressed (list[SuppressedType]):
            total (int):
     """

    by_status: NotificationSummaryByStatus
    by_suppressed_reason: NotificationSummaryBySuppressedReason
    dispatch_latency_avg_ms: int | None
    dispatch_latency_max_ms: int | None
    tests: int
    top_suppressed: list[SuppressedType]
    total: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.notification_summary_by_status import NotificationSummaryByStatus # noqa: PLC0415
        from ..models.notification_summary_by_suppressed_reason import NotificationSummaryBySuppressedReason # noqa: PLC0415
        from ..models.suppressed_type import SuppressedType # noqa: PLC0415
        by_status = self.by_status.to_dict()

        by_suppressed_reason = self.by_suppressed_reason.to_dict()

        dispatch_latency_avg_ms: int | None
        dispatch_latency_avg_ms = self.dispatch_latency_avg_ms

        dispatch_latency_max_ms: int | None
        dispatch_latency_max_ms = self.dispatch_latency_max_ms

        tests = self.tests

        top_suppressed = []
        for top_suppressed_item_data in self.top_suppressed:
            top_suppressed_item = top_suppressed_item_data.to_dict()
            top_suppressed.append(top_suppressed_item)



        total = self.total


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "by_status": by_status,
            "by_suppressed_reason": by_suppressed_reason,
            "dispatch_latency_avg_ms": dispatch_latency_avg_ms,
            "dispatch_latency_max_ms": dispatch_latency_max_ms,
            "tests": tests,
            "top_suppressed": top_suppressed,
            "total": total,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.notification_summary_by_status import NotificationSummaryByStatus # noqa: PLC0415
        from ..models.notification_summary_by_suppressed_reason import NotificationSummaryBySuppressedReason # noqa: PLC0415
        from ..models.suppressed_type import SuppressedType # noqa: PLC0415
        d = dict(src_dict)
        by_status = NotificationSummaryByStatus.from_dict(d.pop("by_status"))




        by_suppressed_reason = NotificationSummaryBySuppressedReason.from_dict(d.pop("by_suppressed_reason"))




        def _parse_dispatch_latency_avg_ms(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        dispatch_latency_avg_ms = _parse_dispatch_latency_avg_ms(d.pop("dispatch_latency_avg_ms"))


        def _parse_dispatch_latency_max_ms(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        dispatch_latency_max_ms = _parse_dispatch_latency_max_ms(d.pop("dispatch_latency_max_ms"))


        tests = d.pop("tests")

        top_suppressed = []
        _top_suppressed = d.pop("top_suppressed")
        for top_suppressed_item_data in (_top_suppressed):
            top_suppressed_item = SuppressedType.from_dict(top_suppressed_item_data)



            top_suppressed.append(top_suppressed_item)


        total = d.pop("total")

        notification_summary = cls(
            by_status=by_status,
            by_suppressed_reason=by_suppressed_reason,
            dispatch_latency_avg_ms=dispatch_latency_avg_ms,
            dispatch_latency_max_ms=dispatch_latency_max_ms,
            tests=tests,
            top_suppressed=top_suppressed,
            total=total,
        )


        notification_summary.additional_properties = d
        return notification_summary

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
