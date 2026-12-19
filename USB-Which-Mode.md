# Which USB mode should I use?

On the Linux host, open **Hardware → USB Devices** for the Windows or macOS VM. Both use the same controls. Availability depends on the running VM and its USB support. Printer sharing and Windows driver guidance are separate Windows features.

[See the USB controls (one-page PDF)](USB-Streams.pdf) · [Streaming guide](https://github.com/the-cave-dweller/guesthouse-plugins/blob/641292896298bb7dfce986e6dea0d3768b235f78/docs/usb-streams.md)

| What you need | Choose | What the guest sees |
| --- | --- | --- |
| A manufacturer driver or custom device protocol | **Attach** | The physical USB device forwarded by QEMU |
| A name or help identifying a device | **Read only** | Nothing. Inspection stays in Linux. |
| A camera, microphone or gamepad while Linux keeps the device | **Stream to VM** in the streaming proposal | A virtual USB input with the supported functions |
| A printer already working through Linux CUPS (Windows guest) | **Printers → Manage → Add to Windows** for an existing IPPS share | A printer on the network |

## Select individual inputs

1. Open **Read only** for the device. The hardware ID stays visible under its alias. Choose **Add** beside each input you want to send. Camera and microphone are independent.
2. Use **Remove** to drop one input or **Clear** to empty the local group. No capture begins while you choose.
3. Choose **Stream to VM**. The host checks all selected inputs and chooses the controller format automatically. If a check fails, use **Look Again**. A build missing a required model cannot stream the group.

## How to undo the selection

- **Printers → Manage → Remove from Windows** removes the selected Windows copy after confirmation. Linux and other VMs keep their own queues. Older or renamed queues can be removed under Windows **Printers & scanners**.
- **Stop stream** ends the whole virtual input group. Reconnecting a cable requires a new selection.
- **Detach** returns a physical USB device to Linux. **Stop sharing** ends future updates to the plugin about the selected group.

## When only Windows has the driver

No profile is required for **Attach**. A plugin can add a [suggestion inside Read only](https://github.com/the-cave-dweller/guesthouse-plugins/blob/72d70394babed7151c6e6b036f6c2e7276071c70/docs/usb-windows-driver.md). For an existing secure queue, see the [printer guide](https://github.com/the-cave-dweller/guesthouse-plugins/blob/f6c5d85e0f4dac600f82ff942ed36c814c90ab7c/docs/windows-printers.md).

If **Setup instructions** appears, open **i** next to the device name for guidance from the plugin. **Driver installer included** means the plugin references a packaged installer. Review its files and arguments in **Windows installation** before approving the plugin. Windows setup can run at VM startup without the device. **Attach** never triggers the installer. Removing a plugin can leave drivers installed. Use the manufacturer's removal procedure if needed.

1. Check that Linux lists the USB device. Linux needs to enumerate it and allow Guesthouse to open the USB node. It does not need a working printer, scanner or application driver to perform physical forwarding.
2. Stop any active stream and close applications using the device. For storage, unmount the relevant volumes first. For a printer, wait for pending jobs to finish.
3. In the running VM, choose **Hardware → USB Devices → Attach** for the device itself. Hubs are excluded. A composite USB device can take several functions away from Linux at once.
4. In Windows Device Manager, review the device status and hardware IDs. Install the appropriate driver through Windows Update or the manufacturer. Test the function in its application.
5. Close the application and choose **Detach** to give the device back to Linux.

If Linux does not enumerate the device, the host cannot open it, or the VM cannot claim its interfaces, a Windows driver cannot fix that handoff. Compatibility also depends on the device, resets, USB timing and the guest driver. **Stream to VM** cannot recreate an unknown vendor protocol from an alias or USB IDs alone.

## References

- [Guesthouse Linux USB enumeration and physical attachment](https://github.com/ruxnlabs/guesthouse/blob/530c470936c621a6ad69f152e2149b0733648035/linux/app-core/src/usb.rs#L124-L207)
- [QEMU USB device forwarding](https://www.qemu.org/docs/master/system/devices/usb.html#using-host-usb-devices-on-a-linux-host)
- [How Windows selects a driver](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/how-windows-selects-a-driver-for-a-device)
- [Sharing a CUPS printer](https://openprinting.github.io/cups/doc/sharing.html)
