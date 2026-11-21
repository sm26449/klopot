from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.expected_section_outcomes import ExpectedSectionOutcomes
  from ..models.firing_without_row import FiringWithoutRow





T = TypeVar("T", bound="ExpectedSection")



@_attrs_define
class ExpectedSection:
    """ 
        Attributes:
            firing_transitions (int):
            missing (list[FiringWithoutRow]):
            outcomes (ExpectedSectionOutcomes):
            with_notification (int):
            without_notification (int):
     """

    firing_transitions: int
    missing: list[FiringWithoutRow]
    outcomes: ExpectedSectionOutcomes
    with_notification: int
    without_notification: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.expected_section_outcomes import ExpectedSectionOutcomes # noqa: PLC0415
        from ..models.firing_without_row import FiringWithoutRow # noqa: PLC0415
        firing_transitions = self.firing_transitions

        missing = []
        for missing_item_data in self.missing:
            missing_item = missing_item_data.to_dict()
            missing.append(missing_item)



        outcomes = self.outcomes.to_dict()

        with_notification = self.with_notification

        without_notification = self.without_notification


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "firing_transitions": firing_transitions,
            "missing": missing,
            "outcomes": outcomes,
            "with_notification": with_notification,
            "without_notification": without_notification,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.expected_section_outcomes import ExpectedSectionOutcomes # noqa: PLC0415
        from ..models.firing_without_row import FiringWithoutRow # noqa: PLC0415
        d = dict(src_dict)
        firing_transitions = d.pop("firing_transitions")

        missing = []
        _missing = d.pop("missing")
        for missing_item_data in (_missing):
            missing_item = FiringWithoutRow.from_dict(missing_item_data)



            missing.append(missing_item)


        outcomes = ExpectedSectionOutcomes.from_dict(d.pop("outcomes"))




        with_notification = d.pop("with_notification")

        without_notification = d.pop("without_notification")

        expected_section = cls(
            firing_transitions=firing_transitions,
            missing=missing,
            outcomes=outcomes,
            with_notification=with_notification,
            without_notification=without_notification,
        )


        expected_section.additional_properties = d
        return expected_section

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
