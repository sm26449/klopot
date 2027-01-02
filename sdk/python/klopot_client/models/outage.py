from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast






T = TypeVar("T", bound="Outage")



@_attrs_define
class Outage:
    """ An input down, or a rule without data. ``started`` is None when it
    began before the window; ``ended`` is None while it still lasts.

        Attributes:
            detail (None | str):
            duration_sec (int):
            ended (None | str):
            name (str):
            started (None | str):
            instance (str | Unset):  Default: ''.
     """

    detail: None | str
    duration_sec: int
    ended: None | str
    name: str
    started: None | str
    instance: str | Unset = ''
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        detail: None | str
        detail = self.detail

        duration_sec = self.duration_sec

        ended: None | str
        ended = self.ended

        name = self.name

        started: None | str
        started = self.started

        instance = self.instance


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "detail": detail,
            "duration_sec": duration_sec,
            "ended": ended,
            "name": name,
            "started": started,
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


        duration_sec = d.pop("duration_sec")

        def _parse_ended(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        ended = _parse_ended(d.pop("ended"))


        name = d.pop("name")

        def _parse_started(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        started = _parse_started(d.pop("started"))


        instance = d.pop("instance", UNSET)

        outage = cls(
            detail=detail,
            duration_sec=duration_sec,
            ended=ended,
            name=name,
            started=started,
            instance=instance,
        )


        outage.additional_properties = d
        return outage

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
