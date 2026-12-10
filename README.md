# hcandersen.dk as a static site

A light, static version of [hcandersen.dk](https://hcandersen.dk/) for GitHub Pages. No database, no server code and no JavaScript.

**Status:** test site with 11 texts and 2 editorial pages. Links to anything not built here go to hcandersen.dk.

## How it works

The texts are TEI files. [opm](https://pypi.org/project/open-processing-model/) from e-editiones turns them into HTML with the edition's own ODD, and `build.py` adds the page around them. Titles, years, genres and links between versions come from the TEI headers. A text's file name is its address: `keiserens-nye-klaeder.xml` becomes `/vaerker/keiserens-nye-klaeder/`.

The TEI files, the ODD and the original images are not in this repository.

| File | Purpose |
|---|---|
| `site.toml` | Which texts and pages to build |
| `content/` | Text of the front page, "Om sitet" and the articles |
| `templates/page.html` | Header, menu and footer for all pages |
| `assets/` | Stylesheet and logo |
| `opm.toml` | Settings for opm |
| `build.py` | Builds the site into `_site/` |
| `check.py` | Checks the finished site |
| `publish.py` | Sends the finished site to GitHub Pages |

## Build

You need Python 3.12 or later, [ImageMagick](https://imagemagick.org/) and access to the TEI files and the ODD.

1. `pip install -r requirements.txt`
2. Copy `local.example.toml` to `local.toml` and fill in your paths. Git ignores `local.toml`.
3. `python build.py`
4. `python check.py`
5. `python -m http.server -d _site` and open <http://localhost:8000>

`check.py` stops with an error if a link or image is broken, if a page has lost or gained words compared with its TEI file, or if private material has ended up in `_site/`.

To add a text, add its file name without `.xml` to `texts` in `site.toml` and build again.

## Publish

`python publish.py` runs the checks and then pushes the contents of `_site/` to the `gh-pages` branch, which GitHub Pages serves. Nothing else goes to that branch.
