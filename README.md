# dxf2plasmac
A basic application to produce PlasmaC compliant G-code from a dxf file.

It can be embedded into QtPlasmaC as an additional tab or can be run standalone using either PyQt5 or PyQt6.

| Embedded in QtPlasmaC | Standalone (PyQt5 or PyQt6) |
| :---: | :---: |
| ![First image](images/dxf2plasmac_qtplasmac.png) | ![Second image](images/dxf2plasmac_standalone.png) |

## Embedding in QtPlasmaC

> [!CAUTION]
Not tested on 2.9 branch

  Copy the complete d2p directory into your plasma table configuration directory as a sub-directory.

  Edit the .ini file by adding the following line in the [DISPLAY] section.

    USER_COMMAND_FILE = d2p/dxf2plasmac_tab.py

### Debian Bookworm

Install the following dependencies from a terminal:

    pip3 install ezdxf==1.4.0 --break-system-packages
    pip3 install shapely==2.0.7 --break-system-packages --no-deps

### Debian Trixie

Install the following dependencies from a terminal:

    sudo apt install python3-ezdxf
    sudo apt install python3-shapely

# Standalone

Required dependencies are Python, PyQT(5 or 6), qtpy, ezdxf, and shapely

macOS and Windows users should be able to use the latest versions available as should Linux users if LinuxCNC is not installed. It runs on my iMac with PyQt5 installed via Homebrew and ezdxf and shapely installed via pip3.

Run the app with the following command:

    python3 path/to/d2p/dxf2plasmac.py


## Installation

Download the latest archive for your operating system from the [Releases](../../releases) page.

### macOS (Apple Silicon)
1. Download `dxf2plasmac-macos-arm64.zip` and double-click it to extract `dxf2plasmac.app`.
2. Move `dxf2plasmac.app` to your **Applications** folder.
3. Because this app is not notarized with a paid Apple Developer certificate, macOS Gatekeeper will block it on first launch (reporting that the app cannot be verified or is damaged). Open **Terminal** and run:
   ```bash
   xattr -dr com.apple.quarantine /Applications/dxf2plasmac.app
   ```
4. Double-click **dxf2plasmac** in Applications to launch.

### Windows (64-bit)
1. Download `dxf2plasmac-windows-amd64.zip` and extract the folder to a location of your choice (e.g., `C:\Program Files\dxf2plasmac`).
2. Open the extracted folder and double-click `dxf2plasmac.exe` (you can right-click it and select **Create shortcut** or **Pin to Start** for easy access).
3. If **Windows Defender SmartScreen** displays *"Windows protected your PC"*, click **More info** and then click **Run anyway**.

### Linux (x86_64 & ARM64)
1. Download either `dxf2plasmac-linux-amd64.tar.gz` (Intel/AMD) or `dxf2plasmac-linux-arm64.tar.gz` (ARM64 / Raspberry Pi).
2. Extract the archive and run the executable:
   ```bash
   tar -xzf dxf2plasmac-linux-*.tar.gz
   cd dxf2plasmac
   ./dxf2plasmac
   ```
3. *(Optional)* If the app does not launch on a minimal desktop environment, ensure system XCB/OpenGL cursor libraries are installed (e.g., `sudo apt install libxcb-cursor0 libgl1`).
