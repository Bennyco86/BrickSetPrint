# BrickGen continuation — 13 November 2026

Project: `D:\Software\BrickGen`. Existing Windows installation, configuration and saved credentials were reused. No secrets were copied into this document.

## Claude's latest work

Claude added a local LEGO Digital Designer geometry reader in `backend/core/ldd_source.py`, an LDD fallback in the inventory mapper, alternate LEGO design-number lookup, and corresponding geometry tests. The local update archive is `ldd-download/20260816_v1.0.zip`; extracted geometry is under `ldd/Primitives/LOD0`.

## Work completed here

- Fixed **Find missing parts** so it rechecks installed local libraries before querying LDraw online. A newly installed LDD model no longer depends on a successful LDraw download to be recognised and prepared.
- Added tests for that behaviour and for malformed LDD files. The reader now rejects short headers, empty geometry and non-finite coordinates explicitly.
- Updated the button's instructions to describe local LDraw/LDD checks followed by the online LDraw tracker.
- Excluded `ldd/` and `ldd-download/` from Git. These local third-party assets are not part of the software distribution.
- Built the frontend, activated the changes while no conversion was running, and inspected the live interface in Chrome.

Validation: **29 targeted tests passed** across `test_ldd_continuation.py`, `test_geometry_reuse.py`, `test_workflow.py` and `test_missing_feedback.py`. Frontend production build passed.

## Actual coverage and limits

For Messi `43015-1`, 958 inventory pieces now have geometry. This includes a **plain-face substitution** for printed part `117674pr0001`, using the local LDD design `117674`. It does **not** reproduce Messi's face artwork. The real LDD mesh combines three geometry files, has 1,788 triangles and measures approximately 31.83 × 23.63 × 18.76 mm after conversion. It is a closed mesh. Whole-set watertight coverage is 888 of 958 instances; all parts still need orientation and fit review. No new full-set print job was launched during this continuation.

For Barad-dûr `10333-1`, the existing inventory remains at 5,415 converted instances out of 5,431 listed regular pieces. Sixteen instances still lack geometry. `5483d` is not present in the installed local update pack. No different helmet variant was silently substituted. The inventory count remains inconsistent with published set counts and is not reconciled.

LDD files are kept locally. The downloaded archive contains an update pack, not evidence of a complete or universally redistributable CAD library. Public availability and a repository's software licence do not establish rights in every model or decoration.

## Recheck commands

From `D:\Software\BrickGen`:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_ldd_continuation.py backend/tests/test_geometry_reuse.py backend/tests/test_workflow.py backend/tests/test_missing_feedback.py -q
```

From `D:\Software\BrickGen\frontend`:

```powershell
npm run build
```

Do not restart the backend during an active conversion. The app remains available at `http://127.0.0.1:8765`.

## Video

No existing BrickGen video project was found in the app folder or the relevant Codex/AI project paths searched. A question requesting its location remains pending.

A separate narrated draft was created: `BrickGen_demo_NZ_voice_draft.mp4`, with narration in `BrickGen_video_script.md`. It uses Microsoft Edge's `en-NZ-MitchellNeural` voice at -3% speed, actual app screenshots and explanatory cards. It is not a recording of a full conversion or physical print test. It does not replace Claude's video. The underlying open-source app is [scubar/brickgen](https://github.com/scubar/brickgen).

Next useful work: locate Claude's actual video project if this draft should be integrated; source exact missing helmet geometries with suitable permissions; reconcile the Barad-dûr inventory; physically test the small calibration plate.
