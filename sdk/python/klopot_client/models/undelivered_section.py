from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.failed_delivery import FailedDelivery
  from ..models.outage import Outage
  from ..models.rule_no_data import RuleNoData





T = TypeVar("T", bound="UndeliveredSection")



@_attrs_define
class UndeliveredSection:
    """ 
        Attributes:
            deliveries_without_attempts (int):
            failed (list[FailedDelivery]):
            failed_deliveries (int):
            input_outages (list[Outage]):
            pending_overdue (int):
            rule_no_data (list[RuleNoData]):
     """

    deliveries_without_attempts: int
    failed: list[FailedDelivery]
    failed_deliveries: int
    input_outages: list[Outage]
    pending_overdue: int
    rule_no_data: list[RuleNoData]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.failed_delivery import FailedDelivery # noqa: PLC0415
        from ..models.outage import Outage # noqa: PLC0415
        from ..models.rule_no_data import RuleNoData # noqa: PLC0415
        deliveries_without_attempts = self.deliveries_without_attempts

        failed = []
        for failed_item_data in self.failed:
            failed_item = failed_item_data.to_dict()
            failed.append(failed_item)



        failed_deliveries = self.failed_deliveries

        input_outages = []
        for input_outages_item_data in self.input_outages:
            input_outages_item = input_outages_item_data.to_dict()
            input_outages.append(input_outages_item)



        pending_overdue = self.pending_overdue

        rule_no_data = []
        for rule_no_data_item_data in self.rule_no_data:
            rule_no_data_item = rule_no_data_item_data.to_dict()
            rule_no_data.append(rule_no_data_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "deliveries_without_attempts": deliveries_without_attempts,
            "failed": failed,
            "failed_deliveries": failed_deliveries,
            "input_outages": input_outages,
            "pending_overdue": pending_overdue,
            "rule_no_data": rule_no_data,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.failed_delivery import FailedDelivery # noqa: PLC0415
        from ..models.outage import Outage # noqa: PLC0415
        from ..models.rule_no_data import RuleNoData # noqa: PLC0415
        d = dict(src_dict)
        deliveries_without_attempts = d.pop("deliveries_without_attempts")

        failed = []
        _failed = d.pop("failed")
        for failed_item_data in (_failed):
            failed_item = FailedDelivery.from_dict(failed_item_data)



            failed.append(failed_item)


        failed_deliveries = d.pop("failed_deliveries")

        input_outages = []
        _input_outages = d.pop("input_outages")
        for input_outages_item_data in (_input_outages):
            input_outages_item = Outage.from_dict(input_outages_item_data)



            input_outages.append(input_outages_item)


        pending_overdue = d.pop("pending_overdue")

        rule_no_data = []
        _rule_no_data = d.pop("rule_no_data")
        for rule_no_data_item_data in (_rule_no_data):
            rule_no_data_item = RuleNoData.from_dict(rule_no_data_item_data)



            rule_no_data.append(rule_no_data_item)


        undelivered_section = cls(
            deliveries_without_attempts=deliveries_without_attempts,
            failed=failed,
            failed_deliveries=failed_deliveries,
            input_outages=input_outages,
            pending_overdue=pending_overdue,
            rule_no_data=rule_no_data,
        )


        undelivered_section.additional_properties = d
        return undelivered_section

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
