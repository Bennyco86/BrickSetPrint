# BrickSetPrint setup guide

BrickSetPrint turns a LEGO® set number into a print-ready project for Bambu Studio or OrcaSlicer: every
part on plates sorted by colour, printed parts painted, and the official building instructions inside the file.

It is built on the open-source [scubar/brickgen](https://github.com/scubar/brickgen) project (MIT).

**Watch it first:** what BrickSetPrint does, start to finish.

[![BrickSetPrint: Software I Built to Automate 3D Printing Prep for LEGO-Like Bricks](https://img.youtube.com/vi/P9cbTJp276M/hqdefault.jpg)](https://www.youtube.com/watch?v=P9cbTJp276M)

You need about 15 minutes and these four things:

| What | Why | Cost |
|---|---|---|
| Windows 10 or 11 | BrickSetPrint is a Windows app | – |
| A free Rebrickable account and API key | the parts list of every set | free |
| A free Brickset account and API key (optional) | "Most popular" lists for 12 months and all time | free |
| Bambu Studio or OrcaSlicer | to slice and print | free |

## 1. Install

1. Install [Python 3.13 or newer](https://www.python.org/downloads/) (tick **Add python.exe to PATH**) and
   [Node.js LTS](https://nodejs.org/).
2. Download this project (**Code → Download ZIP**) and unzip it, for example to `C:\BrickSetPrint`.
3. Open PowerShell in that folder and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
   ```

   Setup downloads everything else from its original source, once:

   | Download | From |
   |---|---|
   | LDraw parts library | library.ldraw.org |
   | LDView (turns LDraw parts into meshes) | github.com/tcobbs/ldview |

   **Printed parts in colour (optional).** Faces, printed tiles and two-colour parts need the Custom LDD Updates
   pack (about 200 MB, from github.com/stephan3321/LDD-custom-update-releases). Its artwork belongs to the LEGO
   Group, so setup does not download it. To use it, open **Settings > Printed-part artwork**, read the notice, tick
   the box and click **Turn on**. Without it, printed parts print in their plain colour. The download is checked
   against a fixed checksum before it is unpacked.
4. Start the app with `.\start-windows.ps1`, or run `BrickSetPrint.exe` if you downloaded it from the Releases page.

## 2. Get your Rebrickable API key (required)

Rebrickable is the community LEGO catalogue. BrickSetPrint reads each set's parts list from it, so each
person uses their own free key.

1. Go to [rebrickable.com](https://rebrickable.com) and click **Sign Up** at the top right. Fill in the form and
   click the link in the confirmation email. Then log in.
2. Point at **Account** in the top menu (**1**) and click **Settings** (**2**).

   ![Rebrickable: Account menu, then Settings](images/rebrickable-1-account-settings.png)

3. Click the **API** tab on the left (**3**).
4. Click **Generate new API Key** (**4**).
5. Your new key appears in the **Key** column (**5**): 32 letters and numbers. Select it and copy it
   (**Ctrl+C**). The key in the picture is hidden on purpose.

   ![Rebrickable: API tab and Generate new API Key](images/rebrickable-2-api-key.png)

6. In BrickSetPrint, open **Set to Print**. Paste the key into **Rebrickable API key** (**6**) and click
   **Save key** (**7**).

   ![BrickSetPrint: paste the Rebrickable key](images/app-1-rebrickable-key.png)

That's it: type a set number (for example `43015-1`) and click **Check inventory**.

## 3. Get your Brickset API key (optional)

Without it, **Browse → Most popular** still shows **Last 30 days** (LEGO's bestsellers). The **Last 12 months**
and **All time** lists count how many Brickset members own each set, and need a free Brickset key.

1. Go to [brickset.com](https://brickset.com), click **Sign up** at the top and create a free account. Log in.
2. Open [brickset.com/tools/webservices/requestkey](https://brickset.com/tools/webservices/requestkey).
3. Fill in **Your full name** (**1**) and **What do you plan to use our data for?** (**2**), for example
   *"Personal use in BrickSetPrint to see popular sets."* Scroll down and click **Submit**.

   ![Brickset: request a web services key](images/brickset-1-request-key.png)

4. Brickset sends you the key by email. Copy it.
5. In BrickSetPrint, open **Browse**, click **Last 12 months** (**1**), paste the key into **Brickset API key**
   (**4**) and click **Save key** (**5**).

   ![BrickSetPrint: paste the Brickset key](images/app-2-brickset-key.png)

## Keep your keys private

- Keys are saved only in the `.env` file in the app folder. They are never uploaded or written to the logs.
- Don't share `.env`, and don't post screenshots that show a key. If a key leaks, delete it on the website
  (Rebrickable: **Delete Key** next to it) and make a new one.

## Building a set

1. **Browse** or type a set number, then **Set to Print**.
2. **Check inventory**, then **Prepare part library**.
3. **Build full-set print file**. It downloads the official instruction PDFs for your own use and puts them
   inside the file.
4. **Open with Bambu Studio** or **Open with OrcaSlicer**. The PDFs are under **Project → Assembly Guide**.
   Sets with more than 36 plates come as several files (part 1, part 2, …).

## Need help?

- Setup help, or your printer tuned for brick-accurate parts: [Aotearoa Labs](https://aotearoalabs.co.nz).
- 3D printing and printer help in New Zealand: [Quality3Ds](https://www.quality3ds.com).
- BrickSetPrint is free. If it saved you time, [☕ buy me a coffee](https://buymeacoffee.com/bennycohen).

## Credits and notices

- Built on [scubar/brickgen](https://github.com/scubar/brickgen) (MIT).
- Parts lists: [Rebrickable](https://rebrickable.com). Popularity: [Brickset](https://brickset.com).
- Part models: [LDraw.org](https://www.ldraw.org) parts library and
  [Custom LDD Updates](https://github.com/stephan3321/LDD-custom-update-releases) (MIT). Mesh conversion:
  [LDView](https://github.com/tcobbs/ldview).
- LEGO® is a trademark of the LEGO Group, which does not sponsor, authorise or endorse this project. Building
  instructions are LEGO's copyright: BrickSetPrint downloads them on your computer for your personal use and
  does not distribute them.
