# BrickGen: video brief

Everything you need to explain what BrickGen does, with real numbers from the Messi set (43015-1).
Updated on 14 November 2026. Latest edition includes automatic splitting of large sets,
descriptive 3MF filenames and assembly PDFs included by default.

## In one sentence

Type a LEGO set number, and BrickGen prepares the available part models on Bambu Studio plates by
colour, applies supported printed artwork, and includes the official assembly PDFs. Large sets
automatically split into several clearly named 3MF project files.

## What's new in this edition

- **Large sets split automatically:** each 3MF holds up to 36 plates. More plates produce part 1,
  part 2 and so on. These are parts of the same set's print job, not separate LEGO sets.
- **Useful filenames by default:** generated files use the set number and name. A single-file
  export is named like `43015-1 Lionel Messi - Football Legend.3mf`. A split export is named like
  `71043-1 Hogwarts Castle - part 1 of 3.3mf`. The exact set name comes from the inventory catalogue.
  Downloads and **Open with Bambu Studio** use these same names; no manual renaming is needed.
- **Assembly PDFs included by default:** **Build full-set print file** downloads the official
  instruction booklets when none have been supplied manually. Every split 3MF includes all saved
  booklets under **Bambu Studio → Project → Assembly Guide**, alongside the parts list and plate guide.

Verified examples from the latest exports:

| Set | Exported pieces | Plates | 3MF files | Assembly PDFs in each file |
|---|---:|---:|---:|---:|
| 31212-1 The Milky Way Galaxy | 3,091 | 57 | 2: 36 + 21 plates | 6 |
| 71043-1 Hogwarts Castle | 5,990 | 90 | 3: 36 + 36 + 18 plates | 4 |

The PDFs were checked in all five files. Bambu Studio's Project tab was observed showing six PDFs
for Milky Way part 2 and four for Hogwarts part 1. This checks import and attachments; it does not
mean every plate has been sliced or physically printed. The Messi timings and print estimates below
are retained from the earlier brief and were not remeasured for this update.

## What happens when you press the buttons

| Step | Button | What BrickGen does |
|---|---|---|
| 1 | **Browse** | Opens on **Most popular** (last 30 days: LEGO's bestsellers; last 12 months and all time: how many Brickset members own each set). Or pick one of 150 categories, filter by year, size or name, or type a set number. **Set to Print** carries the set number over. |
| 2 | **Check inventory** | Downloads the set's parts list from Rebrickable: every part, its colour and how many. Messi: 958 pieces, 180 different parts, 27 colours. |
| 3 | **Prepare part library** | Finds a 3D shape for every part, converts it to a printable mesh and closes it into a solid. About 1 second when the shapes are already stored, about 14 seconds from scratch. |
| 4 | **Find missing parts** | Looks for shapes the main library lacks in the other sources (below). |
| 5 | **Building instructions** (optional manual upload) | You can add your own downloaded instruction PDFs. Otherwise the build fetches the official booklets automatically. |
| 6 | **Build full-set print file** | Arranges available pieces by colour, fetches or reuses the assembly PDFs, and includes them in every project. Sets over 36 plates split automatically into files named with the set number, set name and part number. The earlier Messi build took about 10 seconds; first-time PDF downloads add time. |
| 7 | **Open with Bambu Studio** / **Open part 1**, **Open part 2**, etc. / **Open project folder** | Opens the correctly named result or chosen part. Assembly PDFs are under **Project → Assembly Guide**. |

## Where the parts come from

1. **Parts list:** [Rebrickable](https://rebrickable.com), the community LEGO catalogue. It gives the
   part numbers, colours and quantities, and links each part to its 3D model number.
2. **3D shapes**, tried in this order:
   - **LDraw official library:** the open, community-made library of LEGO part models, stored on
     the PC. Messi: 946 pieces.
   - **LDraw unofficial parts tracker:** parts submitted but not yet certified, fetched online.
     Messi: 11 pieces (the curved 3 x 1 bricks and an inverted slope).
   - **Custom LDD Updates:** a community library for LEGO Digital Designer, covering brand-new
     parts. Messi: 1 piece, Messi's face.
   - **Your own model:** drop an STL named after the part number into the set's `custom` folder.
3. **Same part in another colour:** a shape has no colour, so one model serves every colour of
   that part. A part only needs a model to exist once.
4. **Conversion:** LDView turns LDraw parts into meshes at real size, in millimetres.

What can't be found is listed, never silently replaced. For Messi, every piece has a shape.

## Why the meshes need repairing ("watertight")

LDraw models are drawn for on-screen pictures. Studs, tubes and ribs are separate open shells that
only touch the brick, which slicers dislike. BrickGen closes each shell where it meets the brick
and merges them into one solid. It doesn't smooth or move anything: a repair is rejected if any
surface moves more than 0.12 mm. Messi: 888 of 958 pieces are closed solids. The rest are left as
  they were; check these surfaces in the slicer's preview before printing.

## How the colours work

- **Plain parts:** every LEGO colour gets its own filament entry, named and coloured to match
  (Messi: 27). Each plate holds one colour, so you load one spool per plate.
- **Printed parts** (faces, numbers, logos) are painted with Bambu Studio's own colour painting, so
  the shape stays exactly as it was:
  1. **Artwork:** the LDD library's image of the print, found by LEGO's own number for the
     printed piece (e.g. 117535 for Messi's face).
  2. **Where it goes:** the part's artwork surface from LDD. For tiles and slopes that have none,
     the artwork is laid straight onto the printed face, the right way round.
  3. **Which colours:** the colours named in the catalogue name ("with Dark Pink/Dark Azure/Black
     Markings Print"), otherwise the nearest real LEGO colour. Soft edges in the artwork are cleaned
     up so they don't add extra colours.
  4. **Two-colour mouldings:** moulded in two colours, like Messi's hair on his face, taken from the
     LDD example models.
- Messi: 13 printed pieces in colour, grouped onto 5 "Multi-colour pieces" plates of up to 4
  filaments each (one AMS), except the face, which needs 5.

## How the plates are prepared

- Every piece starts studs up. A piece that would have almost nothing touching the bed (bars,
  pins, balls) is turned onto its largest flat face.
- Pieces are packed onto 256 x 256 mm plates, sorted by colour, and each plate is named after its
  colour.
- More than 36 plates are automatically divided across multiple 3MFs, with plate numbering local
  to each file. The plate guide tells you which file and plate contains each group of pieces.
- Every generated filename identifies the set. Split filenames also identify the part and total,
  for example `31212-1 The Milky Way Galaxy - part 2 of 2.3mf`.
- Earlier Messi result: 958 pieces on 36 plates, about 950 g of PLA and about 69 hours of printing
  (Bambu Lab X2D profile, 0.4 mm nozzle). These are earlier-run estimates. Review and slice the
  plates with your own printer and filament settings; import alone is not a printability check.

## Where the instructions PDF comes from

When you press **Build full-set print file**, BrickGen checks for saved instruction PDFs. If none
were supplied manually, it visits LEGO's official instructions page for that set and downloads all
linked PDF booklets. Automatic downloads currently use the English/New Zealand instructions page.
The PDFs and their source URLs/checksums are cached locally, so a complete saved download can be
reused offline.

BrickGen embeds every saved booklet in **every** generated 3MF, including every part of a split
export. In Bambu Studio, choose **Project → Assembly Guide**, then click the PDF you need. Milky Way
has six booklets, so all six are included in both project files. Hogwarts has four, included in all
three files. The earlier Messi brief lists two booklets of 148 pages each.

You can still use **Open LEGO's instructions page** and **Add instructions PDF** to supply booklets
manually; up to 40 PDFs are supported. If an automatic download fails, the build reports the problem
and asks you to retry or add the PDFs manually, rather than reporting success without instructions.
Manually supplied booklets are used as provided, so add the complete set of booklets you need.

Existing exports must be rebuilt to gain the new attachments and filenames. If a project was
already open in Bambu Studio, reopen the newly generated file to load the updated PDFs.

## Honest limits (worth saying in the video)

- **Fit:** nothing is fit-tested yet. Print the 6-piece calibration plate first to check how the
  studs and tubes fit on your printer.
- **Fine print detail:** detail finer than the nozzle (0.4 mm) won't print. The thin signature
  strokes on the nameplate mostly disappear; the bold "10"s, the "C" and the face print well.
- **Parts lists:** about 8,400 catalogue entries (bags, clothing, books, sets not yet released) have
  no parts list. Browse hides them by default.
- **Personal use:** LEGO's instructions are LEGO's copyright, so keep the file for personal use.
  LEGO is a trademark of the LEGO Group, which doesn't sponsor or endorse this project.

## Credits to show

- BrickGen started from the open-source [scubar/brickgen](https://github.com/scubar/brickgen) (MIT).
- Parts lists: Rebrickable. Part models: LDraw.org (CC BY 4.0) and Custom LDD Updates.
- Mesh conversion: LDView. Slicer: Bambu Studio.

## Suggested shots

1. Browse → Star Wars → sort by most pieces (UCS Millennium Falcon on top) → **Set to Print**.
2. Messi set: **Check inventory**, showing the counters (958 pieces, 958 / 958 shapes found).
3. **Prepare part library** with the progress bar, then **Build full-set print file**.
4. **Open with Bambu Studio**: show the descriptive filename, zoom out over the 36 Messi plates,
   then into a colour plate.
5. The multi-colour plates: Messi's face, the "10" bricks and the football.
6. **Project → Assembly Guide**: show the instruction PDFs included automatically, then open one.
7. A large-set example: Milky Way's 57 plates become two files. Show
   `31212-1 The Milky Way Galaxy - part 1 of 2.3mf` and
   `31212-1 The Milky Way Galaxy - part 2 of 2.3mf`, with all six PDFs in each.
8. The plate guide: which file, plate and inventory colour to use. Match colours to your own
   filament; the inventory does not automatically assign AMS spools.
