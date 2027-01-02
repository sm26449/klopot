from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, BinaryIO, TextIO, TYPE_CHECKING, Generator

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.channel_summary import ChannelSummary
  from ..models.notification_summary import NotificationSummary





T = TypeVar("T", bound="SentSection")



@_attrs_define
class SentSection:
    """ 
        Attributes:
            channels (list[ChannelSummary]):
            notifications (NotificationSummary):
     """

    channels: list[ChannelSummary]
    notifications: NotificationSummary
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)





    def to_dict(self) -> dict[str, Any]:
        from ..models.channel_summary import ChannelSummary # noqa: PLC0415
        from ..models.notification_summary import NotificationSummary # noqa: PLC0415
        channels = []
        for channels_item_data in self.channels:
            channels_item = channels_item_data.to_dict()
            channels.append(channels_item)



        notifications = self.notifications.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "channels": channels,
            "notifications": notifications,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.channel_summary import ChannelSummary # noqa: PLC0415
        from ..models.notification_summary import NotificationSummary # noqa: PLC0415
        d = dict(src_dict)
        channels = []
        _channels = d.pop("channels")
        for channels_item_data in (_channels):
            channels_item = ChannelSummary.from_dict(channels_item_data)



            channels.append(channels_item)


        notifications = NotificationSummary.from_dict(d.pop("notifications"))




        sent_section = cls(
            channels=channels,
            notifications=notifications,
        )


        sent_section.additional_properties = d
        return sent_section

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
