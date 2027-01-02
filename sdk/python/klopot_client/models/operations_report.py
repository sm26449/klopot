from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast

if TYPE_CHECKING:
  from ..models.expected_section import ExpectedSection
  from ..models.report_window import ReportWindow
  from ..models.sent_section import SentSection
  from ..models.undelivered_section import UndeliveredSection





T = TypeVar("T", bound="OperationsReport")



@_attrs_define
class OperationsReport:
    """ 
        Attributes:
            expected (ExpectedSection):
            notes (list[str]):
            sent (SentSection):
            undelivered (UndeliveredSection):
            window (ReportWindow):
            truncated (list[str] | Unset):
     """

    expected: ExpectedSection
    notes: list[str]
    sent: SentSection
    undelivered: UndeliveredSection
    window: ReportWindow
    truncated: list[str] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.expected_section import ExpectedSection # noqa: PLC0415
        from ..models.report_window import ReportWindow # noqa: PLC0415
        from ..models.sent_section import SentSection # noqa: PLC0415
        from ..models.undelivered_section import UndeliveredSection # noqa: PLC0415
        expected = self.expected.to_dict()

        notes = self.notes



        sent = self.sent.to_dict()

        undelivered = self.undelivered.to_dict()

        window = self.window.to_dict()

        truncated: list[str] | Unset = UNSET
        if not isinstance(self.truncated, Unset):
            truncated = self.truncated




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "expected": expected,
            "notes": notes,
            "sent": sent,
            "undelivered": undelivered,
            "window": window,
        })
        if truncated is not UNSET:
            field_dict["truncated"] = truncated

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.expected_section import ExpectedSection # noqa: PLC0415
        from ..models.report_window import ReportWindow # noqa: PLC0415
        from ..models.sent_section import SentSection # noqa: PLC0415
        from ..models.undelivered_section import UndeliveredSection # noqa: PLC0415
        d = dict(src_dict)
        expected = ExpectedSection.from_dict(d.pop("expected"))




        notes = cast(list[str], d.pop("notes"))


        sent = SentSection.from_dict(d.pop("sent"))




        undelivered = UndeliveredSection.from_dict(d.pop("undelivered"))




        window = ReportWindow.from_dict(d.pop("window"))




        truncated = cast(list[str], d.pop("truncated", UNSET))


        operations_report = cls(
            expected=expected,
            notes=notes,
            sent=sent,
            undelivered=undelivered,
            window=window,
            truncated=truncated,
        )


        operations_report.additional_properties = d
        return operations_report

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
