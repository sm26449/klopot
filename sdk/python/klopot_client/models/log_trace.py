from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast

if TYPE_CHECKING:
  from ..models.delivery_read import DeliveryRead
  from ..models.trace_attempt import TraceAttempt
  from ..models.trace_decision import TraceDecision
  from ..models.trace_event import TraceEvent
  from ..models.trace_rule import TraceRule
  from ..models.trace_summary import TraceSummary





T = TypeVar("T", bound="LogTrace")



@_attrs_define
class LogTrace:
    """ 
        Attributes:
            id (str):
            recorded (bool):
            summary (TraceSummary): One line on why this alert went (or did not go) out. ``code`` names the
                message (the admin UI translates it), ``params`` fills it.
            attempts (list[TraceAttempt] | Unset):
            decision (None | TraceDecision | Unset):
            deliveries (list[DeliveryRead] | Unset):
            notes (list[str] | Unset):
            rule (None | TraceRule | Unset):
            timeline (list[TraceEvent] | Unset):
     """

    id: str
    recorded: bool
    summary: TraceSummary
    attempts: list[TraceAttempt] | Unset = UNSET
    decision: None | TraceDecision | Unset = UNSET
    deliveries: list[DeliveryRead] | Unset = UNSET
    notes: list[str] | Unset = UNSET
    rule: None | TraceRule | Unset = UNSET
    timeline: list[TraceEvent] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.delivery_read import DeliveryRead # noqa: PLC0415
        from ..models.trace_attempt import TraceAttempt # noqa: PLC0415
        from ..models.trace_decision import TraceDecision # noqa: PLC0415
        from ..models.trace_event import TraceEvent # noqa: PLC0415
        from ..models.trace_rule import TraceRule # noqa: PLC0415
        from ..models.trace_summary import TraceSummary # noqa: PLC0415
        id = self.id

        recorded = self.recorded

        summary = self.summary.to_dict()

        attempts: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.attempts, Unset):
            attempts = []
            for attempts_item_data in self.attempts:
                attempts_item = attempts_item_data.to_dict()
                attempts.append(attempts_item)



        decision: dict[str, Any] | None | Unset
        if isinstance(self.decision, Unset):
            decision = UNSET
        elif isinstance(self.decision, TraceDecision):
            decision = self.decision.to_dict()
        else:
            decision = self.decision

        deliveries: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.deliveries, Unset):
            deliveries = []
            for deliveries_item_data in self.deliveries:
                deliveries_item = deliveries_item_data.to_dict()
                deliveries.append(deliveries_item)



        notes: list[str] | Unset = UNSET
        if not isinstance(self.notes, Unset):
            notes = self.notes



        rule: dict[str, Any] | None | Unset
        if isinstance(self.rule, Unset):
            rule = UNSET
        elif isinstance(self.rule, TraceRule):
            rule = self.rule.to_dict()
        else:
            rule = self.rule

        timeline: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.timeline, Unset):
            timeline = []
            for timeline_item_data in self.timeline:
                timeline_item = timeline_item_data.to_dict()
                timeline.append(timeline_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "recorded": recorded,
            "summary": summary,
        })
        if attempts is not UNSET:
            field_dict["attempts"] = attempts
        if decision is not UNSET:
            field_dict["decision"] = decision
        if deliveries is not UNSET:
            field_dict["deliveries"] = deliveries
        if notes is not UNSET:
            field_dict["notes"] = notes
        if rule is not UNSET:
            field_dict["rule"] = rule
        if timeline is not UNSET:
            field_dict["timeline"] = timeline

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.delivery_read import DeliveryRead # noqa: PLC0415
        from ..models.trace_attempt import TraceAttempt # noqa: PLC0415
        from ..models.trace_decision import TraceDecision # noqa: PLC0415
        from ..models.trace_event import TraceEvent # noqa: PLC0415
        from ..models.trace_rule import TraceRule # noqa: PLC0415
        from ..models.trace_summary import TraceSummary # noqa: PLC0415
        d = dict(src_dict)
        id = d.pop("id")

        recorded = d.pop("recorded")

        summary = TraceSummary.from_dict(d.pop("summary"))




        _attempts = d.pop("attempts", UNSET)
        attempts: list[TraceAttempt] | Unset = UNSET
        if _attempts is not UNSET:
            attempts = []
            for attempts_item_data in _attempts:
                attempts_item = TraceAttempt.from_dict(attempts_item_data)



                attempts.append(attempts_item)


        def _parse_decision(data: object) -> None | TraceDecision | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                decision_type_0 = TraceDecision.from_dict(data)



                return decision_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TraceDecision | Unset, data)

        decision = _parse_decision(d.pop("decision", UNSET))


        _deliveries = d.pop("deliveries", UNSET)
        deliveries: list[DeliveryRead] | Unset = UNSET
        if _deliveries is not UNSET:
            deliveries = []
            for deliveries_item_data in _deliveries:
                deliveries_item = DeliveryRead.from_dict(deliveries_item_data)



                deliveries.append(deliveries_item)


        notes = cast(list[str], d.pop("notes", UNSET))


        def _parse_rule(data: object) -> None | TraceRule | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                rule_type_0 = TraceRule.from_dict(data)



                return rule_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TraceRule | Unset, data)

        rule = _parse_rule(d.pop("rule", UNSET))


        _timeline = d.pop("timeline", UNSET)
        timeline: list[TraceEvent] | Unset = UNSET
        if _timeline is not UNSET:
            timeline = []
            for timeline_item_data in _timeline:
                timeline_item = TraceEvent.from_dict(timeline_item_data)



                timeline.append(timeline_item)


        log_trace = cls(
            id=id,
            recorded=recorded,
            summary=summary,
            attempts=attempts,
            decision=decision,
            deliveries=deliveries,
            notes=notes,
            rule=rule,
            timeline=timeline,
        )


        log_trace.additional_properties = d
        return log_trace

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
