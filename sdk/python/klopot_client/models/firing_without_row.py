from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset







T = TypeVar("T", bound="FiringWithoutRow")



@_attrs_define
class FiringWithoutRow:
    """ A rule went to ``firing`` and no notification row followed.

        Attributes:
            at (str):
            instance (str):
            rule (str):
            rule_id (int):
     """

    at: str
    instance: str
    rule: str
    rule_id: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        at = self.at

        instance = self.instance

        rule = self.rule

        rule_id = self.rule_id


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "at": at,
            "instance": instance,
            "rule": rule,
            "rule_id": rule_id,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        at = d.pop("at")

        instance = d.pop("instance")

        rule = d.pop("rule")

        rule_id = d.pop("rule_id")

        firing_without_row = cls(
            at=at,
            instance=instance,
            rule=rule,
            rule_id=rule_id,
        )


        firing_without_row.additional_properties = d
        return firing_without_row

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
