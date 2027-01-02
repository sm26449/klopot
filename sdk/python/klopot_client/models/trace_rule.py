from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast

if TYPE_CHECKING:
  from ..models.trace_rule_values import TraceRuleValues
  from ..models.trace_transition import TraceTransition





T = TypeVar("T", bound="TraceRule")



@_attrs_define
class TraceRule:
    """ 
        Attributes:
            id (int):
            name (str):
            condition (None | str | Unset):
            condition_now (None | str | Unset):
            instance (str | Unset):  Default: ''.
            persist_n (int | None | Unset):
            phase (str | Unset):  Default: 'firing'.
            recorded (bool | Unset):  Default: True.
            recovery (None | str | Unset):
            transitions (list[TraceTransition] | Unset):
            values (TraceRuleValues | Unset):
            values_omitted (int | Unset):  Default: 0.
     """

    id: int
    name: str
    condition: None | str | Unset = UNSET
    condition_now: None | str | Unset = UNSET
    instance: str | Unset = ''
    persist_n: int | None | Unset = UNSET
    phase: str | Unset = 'firing'
    recorded: bool | Unset = True
    recovery: None | str | Unset = UNSET
    transitions: list[TraceTransition] | Unset = UNSET
    values: TraceRuleValues | Unset = UNSET
    values_omitted: int | Unset = 0
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.trace_rule_values import TraceRuleValues # noqa: PLC0415
        from ..models.trace_transition import TraceTransition # noqa: PLC0415
        id = self.id

        name = self.name

        condition: None | str | Unset
        if isinstance(self.condition, Unset):
            condition = UNSET
        else:
            condition = self.condition

        condition_now: None | str | Unset
        if isinstance(self.condition_now, Unset):
            condition_now = UNSET
        else:
            condition_now = self.condition_now

        instance = self.instance

        persist_n: int | None | Unset
        if isinstance(self.persist_n, Unset):
            persist_n = UNSET
        else:
            persist_n = self.persist_n

        phase = self.phase

        recorded = self.recorded

        recovery: None | str | Unset
        if isinstance(self.recovery, Unset):
            recovery = UNSET
        else:
            recovery = self.recovery

        transitions: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.transitions, Unset):
            transitions = []
            for transitions_item_data in self.transitions:
                transitions_item = transitions_item_data.to_dict()
                transitions.append(transitions_item)



        values: dict[str, Any] | Unset = UNSET
        if not isinstance(self.values, Unset):
            values = self.values.to_dict()

        values_omitted = self.values_omitted


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "name": name,
        })
        if condition is not UNSET:
            field_dict["condition"] = condition
        if condition_now is not UNSET:
            field_dict["condition_now"] = condition_now
        if instance is not UNSET:
            field_dict["instance"] = instance
        if persist_n is not UNSET:
            field_dict["persist_n"] = persist_n
        if phase is not UNSET:
            field_dict["phase"] = phase
        if recorded is not UNSET:
            field_dict["recorded"] = recorded
        if recovery is not UNSET:
            field_dict["recovery"] = recovery
        if transitions is not UNSET:
            field_dict["transitions"] = transitions
        if values is not UNSET:
            field_dict["values"] = values
        if values_omitted is not UNSET:
            field_dict["values_omitted"] = values_omitted

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.trace_rule_values import TraceRuleValues # noqa: PLC0415
        from ..models.trace_transition import TraceTransition # noqa: PLC0415
        d = dict(src_dict)
        id = d.pop("id")

        name = d.pop("name")

        def _parse_condition(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        condition = _parse_condition(d.pop("condition", UNSET))


        def _parse_condition_now(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        condition_now = _parse_condition_now(d.pop("condition_now", UNSET))


        instance = d.pop("instance", UNSET)

        def _parse_persist_n(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        persist_n = _parse_persist_n(d.pop("persist_n", UNSET))


        phase = d.pop("phase", UNSET)

        recorded = d.pop("recorded", UNSET)

        def _parse_recovery(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        recovery = _parse_recovery(d.pop("recovery", UNSET))


        _transitions = d.pop("transitions", UNSET)
        transitions: list[TraceTransition] | Unset = UNSET
        if _transitions is not UNSET:
            transitions = []
            for transitions_item_data in _transitions:
                transitions_item = TraceTransition.from_dict(transitions_item_data)



                transitions.append(transitions_item)


        _values = d.pop("values", UNSET)
        values: TraceRuleValues | Unset
        if isinstance(_values,  Unset):
            values = UNSET
        else:
            values = TraceRuleValues.from_dict(_values)




        values_omitted = d.pop("values_omitted", UNSET)

        trace_rule = cls(
            id=id,
            name=name,
            condition=condition,
            condition_now=condition_now,
            instance=instance,
            persist_n=persist_n,
            phase=phase,
            recorded=recorded,
            recovery=recovery,
            transitions=transitions,
            values=values,
            values_omitted=values_omitted,
        )


        trace_rule.additional_properties = d
        return trace_rule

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
