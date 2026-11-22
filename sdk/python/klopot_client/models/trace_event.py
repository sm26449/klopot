from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast

if TYPE_CHECKING:
  from ..models.trace_event_params import TraceEventParams





T = TypeVar("T", bound="TraceEvent")



@_attrs_define
class TraceEvent:
    """ One step of the timeline: ``kind`` rule | fired | decision | attempt |
    acknowledged | escalated; ``code`` + ``params`` as in the summary.

        Attributes:
            at (None | str):
            code (str):
            kind (str):
            params (TraceEventParams | Unset):
     """

    at: None | str
    code: str
    kind: str
    params: TraceEventParams | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.trace_event_params import TraceEventParams # noqa: PLC0415
        at: None | str
        at = self.at

        code = self.code

        kind = self.kind

        params: dict[str, Any] | Unset = UNSET
        if not isinstance(self.params, Unset):
            params = self.params.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "at": at,
            "code": code,
            "kind": kind,
        })
        if params is not UNSET:
            field_dict["params"] = params

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.trace_event_params import TraceEventParams # noqa: PLC0415
        d = dict(src_dict)
        def _parse_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        at = _parse_at(d.pop("at"))


        code = d.pop("code")

        kind = d.pop("kind")

        _params = d.pop("params", UNSET)
        params: TraceEventParams | Unset
        if isinstance(_params,  Unset):
            params = UNSET
        else:
            params = TraceEventParams.from_dict(_params)




        trace_event = cls(
            at=at,
            code=code,
            kind=kind,
            params=params,
        )


        trace_event.additional_properties = d
        return trace_event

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
