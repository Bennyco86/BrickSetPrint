# Native Windows setup

This adaptation runs BrickGen's existing Python backend and React frontend on Windows. It uses the official Windows LDView converter, without Docker or WSL. It does not change the installed BrickForge executable.

Requires Windows 10/11, Python 3.13 or newer, Node.js compatible with Vite 7 (20.19+ or 22.12+), npm, and Google Chrome. Dependencies come from PyPI/npm; LDView and LDraw come from their original projects. See LICENSE and ATTRIBUTIONS.md.

In PowerShell, from this folder:

```powershell
.\setup-windows.ps1
```

Setup creates `.venv`, downloads portable LDView and LDraw if needed, builds the frontend, and creates `.env` only when absent. Existing `.env` and tool folders are preserved. To reuse existing downloads:

```powershell
.\setup-windows.ps1 -LdviewExecutable 'C:\path\LDView.com' -LdrawLibraryPath 'C:\path\ldraw'
```

The LDraw directory must directly contain `parts` and `p`. Prefer `LDView.com` on Windows so the caller waits for export completion and receives diagnostics. `LDVIEW_EXECUTABLE` accepts an absolute path or a command on PATH.

Enter the Rebrickable key in the app's authenticated Settings page; it saves privately to `.env` and takes effect immediately. Alternatively, open `.env` locally and fill `REBRICKABLE_API_KEY`, then restart. Obtain a key from your profile settings via https://rebrickable.com/api/. Keep this file private; it is ignored by Git. Setup generates a random JWT secret without printing it. The initial local login is `brickgen` / `brickgen`; you can change both values in `.env`. Restart after editing `.env` directly. Settings displays the actual configured Windows paths and never returns the saved key.

```powershell
.\start-windows.ps1
```

The launcher waits for `/health`, then opens Chrome at http://127.0.0.1:8765. The service binds only to the local computer. It prints the process ID and stop command. Use `-NoBrowser` for a service-only launch or `-Port 8766` if the default port is occupied. Startup errors are in `cache/server.stderr.log`.

## Calibration before a set job

Search `43015-1` only after entering the API key. Inventory is separate from geometry coverage. Review missing IDs and decorated elements before generation. Use a few common bricks and plates first; do not start a 958-piece job until the physical fits have been tested. Colours are inventory labels, not automatic AMS spool assignments.

LDView exports centimetres by default; this port's normal conversion multiplies coordinates by ten to millimetres. Verify a known brick's dimensions. A converted LDraw mesh may still require mesh repair and physical fit calibration. Successful conversion alone does not establish printability or snap fit.

## Verification checklist

- Setup and backend run under Windows Python, with no Linux subprocess or WSL call.
- `/health` responds and reports the local LDraw library.
- Chrome opens the built frontend.
- A known brick converts at expected millimetre dimensions.
- Open the calibration 3MF in Bambu Studio and inspect objects, scale, placement, and colours before slicing.
- Check missing part and decoration reports; never infer full coverage from a successful job status.

## Assembly instructions inside the print project

Build full-set print file downloads all PDF booklets linked on the official LEGO instructions page (English/NZ) when no manual instructions are supplied. PDFs are cached privately under cache/workflow/<set>/, with source URLs and SHA-256 hashes in instructions-source.json. A complete cache works offline. A failed download stops the build with retry/manual-upload instructions rather than reporting a successful project without assembly PDFs.

Each 3MF, including every file of a set split at 36 plates, includes all saved PDFs under Auxiliaries/Assembly Guide/. In Bambu Studio, open the rebuilt project and choose Project → Assembly Guide. Existing files must be rebuilt; a file already open in Bambu must be reopened to show its new attachments. Up to 40 manually supplied PDFs are supported. Keep downloaded instructions private and out of source control.

Generated full-set 3MF filenames use the set number and set name by default, for example `43015-1 Lionel Messi.3mf`. Split exports include their sequence, for example `71043-1 Hogwarts Castle - part 1 of 3.3mf`. Invalid Windows filename characters are replaced and long names are bounded. The app uses the same names for files on disk, downloads and Open with Bambu Studio. Rebuilding also removes obsolete files from the previous export recorded for that set.


## BrickSetPrint name

Launch `BrickSetPrint.exe` or the BrickSetPrint shortcut. The installation folder remains `D:\Software\BrickGen` to preserve libraries, settings and saved projects. BrickSetPrint started from scubar/brickgen (MIT); see ATTRIBUTIONS.md.
