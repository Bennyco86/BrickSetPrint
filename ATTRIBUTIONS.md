# Attributions

BrickSetPrint uses the following third-party software, data, and services. This file is the canonical list for license compliance and attribution.

## Starting project

BrickSetPrint started from [scubar/brickgen](https://github.com/scubar/brickgen), licensed under MIT. The original LICENSE and copyright notice are retained.

## External services and data

- **LDraw** — LEGO part library and file format. Parts library downloaded from [library.ldraw.org](https://library.ldraw.org/). Used under the [Creative Commons Attribution License (CCAL)](https://ldraw.org/docs-main/licenses/legal-info.html). Attribution required when redistributing LDraw parts.

- **LDView** — LDraw viewer and STL export (CLI invoked by BrickSetPrint). [https://github.com/tcobbs/ldview](https://github.com/tcobbs/ldview). Dual-licensed under GPL-2.0 or MIT; BrickSetPrint distributes LDView under its **MIT license option**. Copyright and license remain with LDView’s authors.

- **Custom LDD Updates** — shapes for new parts and printed-part artwork, downloaded only if the user turns on printed-part artwork in Settings, from [stephan3321/LDD-custom-update-releases](https://github.com/stephan3321/LDD-custom-update-releases). MIT, Copyright (c) 2025 stephan3321. Not stored in this repository.

- **Brickset API** — owner counts for "Most popular". [https://brickset.com](https://brickset.com). Each user requests their own key.

- **LEGO building instructions** — downloaded from LEGO's public instructions page on the user's computer for personal use. LEGO's copyright; never stored in this repository.

- **Rebrickable API** — LEGO set search and parts inventory data. [https://rebrickable.com/api/](https://rebrickable.com/api/). Use subject to [Rebrickable’s API terms](https://rebrickable.com/api/).

## Key software dependencies

### Backend (Python)

| Project     | URL / description                    | License |
|------------|---------------------------------------|--------|
| FastAPI    | https://fastapi.tiangolo.com/         | MIT    |
| Uvicorn    | https://www.uvicorn.org/              | BSD    |
| Pydantic   | https://docs.pydantic.dev/            | MIT    |
| SQLAlchemy | https://www.sqlalchemy.org/           | MIT    |
| aiohttp    | https://docs.aiohttp.org/             | Apache-2.0 |
| NumPy      | https://numpy.org/                    | BSD    |
| Matplotlib | https://matplotlib.org/               | PSF-based |
| numpy-stl   | https://github.com/WoLpH/numpy-stl    | BSD    |

### Frontend

| Project     | URL / description           | License |
|------------|-----------------------------|--------|
| React      | https://react.dev/          | MIT    |
| React Router | https://reactrouter.com/  | MIT    |
| Vite       | https://vitejs.dev/         | MIT    |
| TailwindCSS | https://tailwindcss.com/   | MIT    |

For the full list of dependencies and versions, see `backend/Pipfile` (and `Pipfile.lock`) and `frontend/package.json`.
