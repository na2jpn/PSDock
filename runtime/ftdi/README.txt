FT-710 USB SPI scope / Windows x64

Unmodified FTDI LibFT4222-64.dll and ftd2xx.dll are included.
They are intended exclusively for the FTDI FT4222 device inside the FT-710.
FTDI rights and conditions are retained in the original LibFT4222.h / ftd2xx.h.
The python-ft4222 MIT notice is also retained for the distribution used as source.
No python-ft4222 Python extension is used or installed by PSDock.

Source: PyPI python-ft4222 1.13.0, Windows x64 CPython 3.12 wheel.
DLL bytes match the win/amd64 DLLs in the corresponding original source archive.
See bundle.json for original package URLs and SHA-256 checksums.

Install the official Yaesu FT-710 USB driver separately (OS device driver).
On the radio enable SCU-LAN10; no SCU-LAN10 hardware is required.
No registry or OS driver changes are made automatically by PSDock.
For FTDI DLL dependencies install the Microsoft Visual C++ runtime indicated
by FTDI if loading fails. Do not copy random DLLs into Windows system folders.

Leave the library folder blank to use this bundle. If replacing compatible
DLLs, specify a separate folder in radio Advanced settings. Both DLLs must
be Windows x64. See Help > Scope connection guide.
