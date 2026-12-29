from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..gadgets.identity import USB_GADGET_PID_COMBO, USB_GADGET_VID_LINUX, USB_MANUFACTURER

if TYPE_CHECKING:
    from ..args import Arguments


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    devices: tuple[str, ...]
    auto: bool
    grab: bool
    shortcut: tuple[str, ...]
    debug: bool
    uac2: bool = False
    usb_vid: int = USB_GADGET_VID_LINUX
    usb_pid: int = USB_GADGET_PID_COMBO
    usb_manufacturer: str = USB_MANUFACTURER
    usb_product: str = ""


def runtime_config_from_args(args: Arguments) -> RuntimeConfig:
    return RuntimeConfig(
        devices=tuple(args.devices or ()),
        auto=args.auto,
        grab=args.grab,
        shortcut=tuple(args.shortcut or ()),
        debug=args.debug,
        uac2=args.uac2,
        usb_vid=args.usb_vid,
        usb_pid=args.usb_pid,
        usb_manufacturer=args.usb_manufacturer,
        usb_product=args.usb_product,
    )
