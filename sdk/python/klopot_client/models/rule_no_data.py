from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast






T = TypeVar("T", bound="RuleNoData")



@_attrs_define
class RuleNoData:
    """ The time a rule (or one instance of it) spent in ``no_data``.

        Attributes:
            detail (None | str):
            longest_sec (int):
            ongoing (bool):
            periods (int):
            rule (str):
            total_sec (int):
            instance (str | Unset):  Default: ''.
     """

    detail: None | str
    longest_sec: int
    ongoing: bool
    periods: int
    rule: str
    total_sec: int
    instance: str | Unset = ''
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        detail: None | str
        detail = self.detail

        longest_sec = self.longest_sec

        ongoing = self.ongoing

        periods = self.periods

        rule = self.rule

        total_sec = self.total_sec

        instance = self.instance


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "detail": detail,
            "longest_sec": longest_sec,
            "ongoing": ongoing,
            "periods": periods,
            "rule": rule,
            "total_sec": total_sec,
        })
        if instance is not UNSET:
            field_dict["instance"] = instance

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        def _parse_detail(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        detail = _parse_detail(d.pop("detail"))


        longest_sec = d.pop("longest_sec")

        ongoing = d.pop("ongoing")

        periods = d.pop("periods")

        rule = d.pop("rule")

        total_sec = d.pop("total_sec")

        instance = d.pop("instance", UNSET)

        rule_no_data = cls(
            detail=detail,
            longest_sec=longest_sec,
            ongoing=ongoing,
            periods=periods,
            rule=rule,
            total_sec=total_sec,
            instance=instance,
        )


        rule_no_data.additional_properties = d
        return rule_no_data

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
