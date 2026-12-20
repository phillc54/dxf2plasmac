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

## Standalone

Two options are available:

### Installation

Follow the installation instructions on the [Releases](../../releases) page.

### Manual Copy

Copy the d2p directory to your machine.

Install the required dependencies: Python, PyQT(5 or 6), qtpy, ezdxf, and shapely

macOS and Windows users should be able to use the latest versions available as should Linux users if LinuxCNC is not installed. It runs on my iMac with PyQt5 installed via Homebrew and ezdxf and shapely installed via pip3.

Run the app with the following command:

    python3 path/to/d2p/dxf2plasmac.py
