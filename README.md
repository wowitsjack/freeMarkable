# freeMarkable Revived

Support for Remarkable PaperPro has been repaired

**Big thanks to [@BSkando](https://github.com/BSkando) and [@eyeplum](https://github.com/eyeplum) for bringing this project back to life!**
______________________

![freeMarkable Interface](image.png)

**Python GUI for installing XOVI on reMarkable devices over USB**

Python GUI application for installing XOVI+AppLoad on **all reMarkable devices**, including the new **reMarkable Paper Pro**. Features automatic device detection, graphical interface, and backup system for safe installations using the USB ethernet built into the device.

Please only use this software with a USB cable, WiFi use is not recommended.

## NEW: reMarkable Paper Pro Support

**freeMarkable now supports the new reMarkable Paper Pro with full 64-bit architecture detection!**

- **Automatic Device Detection** - Detects reMarkable 1, 2, and Paper Pro automatically
- **Architecture-Aware Installation** - Uses correct 32-bit or 64-bit binaries based on device
- **Seamless Experience** - Same interface works for all reMarkable generations
- **Future-Ready** - Built to support new reMarkable devices as they're released

## Supported Devices

| Device | Architecture | Binary Type | Status |
|--------|-------------|-------------|---------|
| **reMarkable 1** | armv6l | 32-bit ARM |  Fully Supported |
| **reMarkable 2** | armv7l/armhf | 32-bit ARM |  Fully Supported |
| **reMarkable Paper Pro** | aarch64/arm64 | 64-bit ARM |  Fully Supported |

## Features

- **Universal Device Support** - Works with reMarkable 1, 2, and Paper Pro
- **Smart Architecture Detection** - Automatically detects device type and uses appropriate binaries
- **GUI Interface** - Built with CustomTkinter for cross-platform compatibility
- **Complete XOVI Installation** - Full framework with proper tmpfs overlay activation
- **AppLoad Integration** - Application launcher system for reMarkable devices
- **KOReader Installation** - Popular eBook reader with full integration
- **XOVI Triple-Tap Launch** - Optional power button handler for triple-press XOVI activation
- **Automatic Backup & Restore** - System backups created before any modifications
- **Connection Management** - Easy device setup with configuration wizard
- **Real-time Progress Tracking** - Live installation progress with detailed logging
- **Cross-Platform Support** - Works on both Linux and Windows systems
- **Error Recovery** - Comprehensive error handling and recovery options

## System Requirements

- **Python 3.10 or higher** installed on your system
- **reMarkable device** (any generation: 1, 2, or Paper Pro) with SSH access enabled
- **USB or WiFi connection** to your reMarkable device
- **Internet connection** for downloading required components

## Installation & Usage

### Linux Users
```bash
chmod +x launch.sh
./launch.sh
```
`launch.sh` keeps its Python packages in `.venv` next to it, so it also works on
distributions that block system-wide `pip install` (Arch, Debian 12+, Fedora).
You need Tk for Python (`sudo pacman -S tk`, `sudo apt install python3-tk`).

**Wayland:** the UI runs through XWayland and scales itself to your monitor
(Hyprland with `xwayland:force_zero_scaling`, or `Xft.dpi` on KDE/GNOME).
Dialogs open as floating windows. To pick the size yourself:
`FREEMARKABLE_SCALE=1.5 ./launch.sh`. The window class is `freeMarkable`,
for window rules.

### Windows Users
```cmd
launch.bat
```
(or simply double-click the launch.bat file)

The launcher scripts will automatically:
1. Check for Python installation
2. Install required Python dependencies
3. Launch the freeMarkable application

## First Time Setup

1. Run the appropriate launcher script for your operating system
2. Complete the initial setup wizard to configure your reMarkable connection
3. Test the connection to ensure proper communication with your device
4. **Device Auto-Detection** - The app will automatically detect your device type (RM1/RM2/Paper Pro)
5. Choose your installation type (Full installation or Launcher-only)
6. Follow the on-screen instructions to complete the installation

## Technical Details

### Architecture Detection

freeMarkable uses hardware-level architecture detection to identify your reMarkable device:

- **SSH-Based Detection** - Connects to device and runs `uname -m` to get CPU architecture
- **Automatic Binary Selection** - Downloads correct binaries based on detected architecture
- **No Manual Configuration** - Device type detection is completely automatic

### Binary Compatibility

The application automatically selects the correct binaries for your device:

**reMarkable 1/2 (32-bit ARM):**
- XOVI Extensions: `extensions-arm32-testing.zip`
- AppLoad: `appload-arm32.zip`
- XOVI Binary: `xovi-arm32.so`
- KOReader: Standard reMarkable build

**reMarkable Paper Pro (64-bit ARM):**
- XOVI Extensions: `extensions-aarch64.zip`
- AppLoad: `appload-aarch64.zip` 
- XOVI Binary: `xovi-aarch64.so`
- KOReader: Architecture-specific aarch64 build

## Project Structure

```
freeMarkable/
├── launch.sh              # Linux launcher script
├── launch.bat             # Windows launcher script  
├── README.md              # Documentation (this file)
├── LICENSE                # Project license
├── image.png              # Application screenshot
└── resources/             # Core application files
    ├── main.py            # Application entry point
    ├── requirements.txt   # Python dependencies
    └── remarkable_xovi_installer/
        ├── gui/           # User interface components
        ├── services/      # Core installation services
        ├── models/        # Data models and device detection
        ├── utils/         # Utility functions and helpers
        └── config/        # Application configuration
```

## Ready for Use

freeMarkable supports all reMarkable devices with reliable installations. Features include:

- **Tested Installation Process** - Successful XOVI installations across device types
- **Device Coverage** - Full support for all reMarkable generations including Paper Pro
- **Error Handling** - Backup and recovery systems
- **Cross-platform** - Works on Linux, Windows, and macOS
- **Active Development** - Regular updates with bug fixes and improvements

## XOVI Triple-Tap Launch Feature

freeMarkable now includes optional support for **XOVI Triple-Tap Launch** - a power button handler that enables launching XOVI by triple-pressing the power button.

### How It Works
- **Triple-Press Detection**: Uses evtest to monitor power button presses
- **Systemd Service**: Runs as a background service for reliable detection
- **Architecture Support**: Automatically selects correct binaries for your device (armv6l/armv7l/aarch64)
- **Optional Installation**: Can be enabled during XOVI installation or added later

### Usage
1. **During Installation**: Check "Install xovi-tripletap" in the GUI (on by default) or use the `--enable-tripletap` flag in CLI
2. **Triple-Press Power**: Press the power button three times quickly to launch XOVI

### Requirements
- **XOVI Installation**: Triple-tap feature requires XOVI to be installed first
- **All Devices Supported**: Works on reMarkable 1, 2, and Paper Pro

### Command Line Usage
```bash
# Enable triple-tap during full installation
python resources/main.py --enable-tripletap

# Enable triple-tap with launcher-only installation
python resources/main.py --launcher-only --enable-tripletap
```

## Recent Updates

**v1.2.0**: XOVI that actually starts, and a safe reinstall
- **Current packages**: installs the upstream XOVI bundle (xovi.so, `xovi/start`,
  `xovi/stock`, `xovi/rebuild_hashtable`), AppLoad 0.6.0 and KOReader 2026.07.1.
  The old pinned AppLoad 0.4.1 crashed the UI on reMarkable OS 3.29 and the
  tablet rebooted, so AppLoad never appeared.
- **Verified activation**: the installer starts XOVI and checks that the UI is
  running with XOVI and AppLoad loaded, instead of asking for a "hard reboot".
- **Crash fallback**: if an extension crashes the UI, the stock UI comes back
  without a reboot and the reason goes to `/home/root/xovi/freemarkable/fallback.log`.
- **XOVI after a reboot**: XOVI is tethered by design and stops on reboot.
  Triple-tap (v1.1.1, recommended) starts it with the power button. On the
  Paper Pro its service is now kept across reboots (it used to vanish because
  `/etc` is a tmpfs overlay there). Starting XOVI automatically at boot is
  opt-in (`--enable-autostart`), because the XOVI developers advise against it.
- **Reinstall** removes the previous installation first and keeps KOReader's
  settings and history.
- **No reboot mid-install**: the reMarkable UI may start only 4 times in 10
  minutes, and one more start reboots the tablet. An install restarts it
  several times, so freeMarkable resets that counter before each restart. It
  also refuses to run two installs at once (for example the GUI and the CLI).
- **Fixes**: backups to another filesystem (`Invalid cross-device link`),
  saved device type not loading, BusyBox `head -1` errors, TLS certificate
  checks re-enabled.
- **Linux/Wayland UI**: HiDPI scaling, floating centered dialogs, readable
  colours in dark mode, `launch.sh` uses a virtual environment.


**v1.0.13**: XOVI Triple-Tap Launch Integration
- **New Feature**: Added optional XOVI triple-tap launch support via power button
- **Architecture Detection**: Automatic binary selection for all reMarkable devices
- **GUI Integration**: Checkbox option for easy triple-tap feature selection
- **CLI Support**: Command-line flag for automated installations
- **Systemd Service**: Background service for reliable power button monitoring

**v1.0.12**: UI scaling improvements for standard Windows displays
- **Enhanced Interface**: Improved GUI scaling and readability
- **Windows Compatibility**: Better display handling across different screen sizes

**v1.0.11**: Remove codexctl auto-download and fix GUI scaling
- **CodexCtl Changes**: Removed automatic download functionality
- **GUI Fixes**: Improved scaling for standard Windows displays

**v1.0.9**: Major reliability improvements and cross-platform fixes
- **KOReader Detection Fix**: Resolved detection issues for proper installation status reporting
- **macOS SSL Support**: Added SSL compatibility for seamless macOS operation
- **Enhanced Stability**: Improved error handling and connection reliability
## Known Issues:
Sometimes, if the main app (Xochitl) fails to reload properly, a bug in the reMarkable OS (Codex), will cause the USB connection to fail to engage.

In this case, connect your computer, and reMarkable to the same WiFi network, ensure you can reach it over ping/ssh, then use freeMarkable and select the 'Ethernet Fix' option in the settings menu.

This is why we have the safeguard of the WiFi connection before freeMarkable will proceed.

## Contributing

freeMarkable welcomes contributions from the community. If you encounter issues or have suggestions for improvements, please report them through the project's issue tracker.

We especially appreciate feedback from users across all reMarkable device generations to ensure continued compatibility and performance.

## Safety & Backups

freeMarkable includes backup systems for device safety. The application automatically creates device backups before any modifications, allowing you to restore your device to its original state.

**Safety Features:**
- **Automatic Backups**: Created before every installation
- **Backup Management**: Easily manage and restore from previous backups
- **Reversible Installation**: Complete uninstall option available
- **Error Recovery**: Error handling with safe fallback options

Always ensure your reMarkable device is adequately charged during installation processes.

## License

This project is licensed under the terms specified in the LICENSE file.

---

**freeMarkable** - XOVI installation made simple and safe for all reMarkable devices.

## Credits & Contributors

- **[@BSkando](https://github.com/BSkando)** - Paper Pro fixes, project revival, and v1.1.1 release
