# hcandersen.dk as a static site

A light, static version of [hcandersen.dk](https://hcandersen.dk/) for GitHub Pages. No database and no server code.

**Status:** test site with all 939 texts (620 works, many also in modern Danish and English), the articles and the English pages. The list of works can be filtered by genre, theme and words in the titles.

## How it works

The texts are TEI files. [opm](https://pypi.org/project/open-processing-model/) from e-editiones turns them into HTML, e-books and PDF files with the edition's own rules (ODD), and `build.py` adds the pages around them. Titles, years, genres and links between versions come from the TEI headers.

| Address | Content |
|---|---|
| `/vaerker/<file name>/` | One text. The address is the name of its TEI file without `.xml`, or the short address in `site.toml` if the name is longer than 60 characters. The long one forwards |
| `/vaerker/<file name>/<xml:id>/` | One chapter. Only works of more than 24,000 words are divided; the address above then shows their contents |
| `/vaerker/<file name>/<file name>.epub` | The text as an e-book |
| `/vaerker/<file name>/<file name>.pdf` | The text as a PDF file (A5) with the word comments as footnotes |
| `/vaerker/`, `/en/works/` | Lists of all works and of the English translations, with a filter. The most popular works in each genre come first |
| `/vaerker/?genre=tale&theme=tro&searchValue=klokke&sort=-popularity` | A filtered list. The parameters are those of the old site, so old links still work |
| `/404.html`, `/sitemap.xml`, `/robots.txt` | Page for unknown addresses, and information for search engines |
| `/works.json` | The same information as data: titles, years, genres, themes, versions and sections |

Links to a place in a long work, such as `/vaerker/o-t/#div0055`, go on to the right chapter. Links with the old site's names for sections, such as `/vaerker/digte-1830/#digte-1830/#moderen-med-barnet`, go to the section's present `xml:id`. This needs a few lines of JavaScript on the page. The only other scripts are the filter (`assets/filter.js`, without libraries), without which the whole list is shown, and Ugens udvalg on the front page (`assets/weekly.js`), without which the front page shows the selection of the week the site was built.

**Ugens udvalg.** The front page has a section with texts that fit the time of year. `weekly.toml` names them, each with the days of the year when it fits and a reason that the page shows. A rule can bring in all texts with a theme, such as the uncanny tales (`uhygge`) up to Halloween, and poems written for a certain day are shown only on that day, one a day. For every week of the next five years, `weekly.py` picks one main text, at random but the same for all visitors that week, and up to five texts of further reading: at most two tales, at least one poem, at most one text of more than 30 minutes (travel accounts apart). Reading times are those of the TEI headers, or one minute for every 200 words. The build stops if `weekly.toml` names a text or section that does not exist.

Themes come from the keywords in the TEI headers. `THEMES` in `build.py` gives their names in Danish and English. A text without keywords gets those of its other versions.

Two ODDs are combined. `works.odd` from the manuscript edition (andersen-data) is the base, and `sv.odd` adds what only these texts have, such as word comments, plays and illustrations. `build.py` joins copies of them in `.build/odd`; the originals are not changed.

E-books and PDF files have no illustrations, because the illustrations have other licences than the texts.

The TEI files, the ODDs and the original images are not in this repository.

| File | Purpose |
|---|---|
| `site.toml` | Test site or live site, the editorial pages, alternative titles, short addresses and old addresses |
| `weekly.toml` | The texts of Ugens udvalg on the front page and when each fits |
| `content/` | Text of the editorial pages |
| `old_sections.json` | Old names of sections and the `xml:id` each has now |
| `comments.json` | Word comments that the TEI files refer to but do not contain |
| `templates/` | Header, menu and footer, in Danish and English, and the look of the PDF files (`text.typ.tpl`) |
| `assets/` | Stylesheet, logo, filter, the script of Ugens udvalg, the logos of the colophon and eight paper cuts by Andersen. In the lists, tales show their own picture and other works a paper cut, chosen by the file name, as on the old site |
| `opm.toml` | Settings for opm |
| `build.py` | Builds the site into `_site/` |
| `texts.py` | Reads the TEI files, divides long works and runs opm |
| `weekly.py` | Picks the texts of Ugens udvalg for each week |
| `colophon.py` | Title page and colophon of e-books and PDF files, after the specification of March 2024 |
| `ebook.py` | Packs the e-books |
| `pdf.py` | Makes the PDF files with [Typst](https://typst.app/) |
| `xpath_comments.py` | Fast lookup of word comments for the ODD |
| `check.py` | Checks the finished site |
| `publish.py` | Sends the finished site to GitHub Pages |

## Build

You need Python 3.12 or later, [ImageMagick](https://imagemagick.org/) and access to the TEI files and the ODDs.

1. `pip install -r requirements.txt`
2. Copy `local.example.toml` to `local.toml` and fill in your paths. Git ignores `local.toml`.
3. `python build.py` (one to three minutes; add file names without `.xml` to build only those texts)
4. `python check.py` (about four minutes)
5. `python -m http.server -d _site` and open <http://localhost:8000>

`check.py` stops with an error if a link or image is broken, if a page, e-book or PDF file has lost words compared with its TEI file, if texts are missing, if a word comment is empty, or if private material has ended up in `_site/`.

**Word comments.** A marked word in a TEI file refers to a row in the file's comment table. If the row is missing, the build uses `comments.json` (taken from the edition's full volumes) or the copy of the comment beside the word. A row in the TEI file always wins, so entries in `comments.json` can be deleted when the files are corrected.

**Keep the `xml:id`s of sections in the TEI files as they are.** Links from other sites depend on them, and `check.py` reports an error if one that `old_sections.json` uses is gone.

To add a text, put its TEI file in the folder named in `local.toml` and build again. If its name is longer than 60 characters, the build asks for a short address.

## Publish

`python publish.py` runs the checks and then pushes the contents of `_site/` to the `gh-pages` branch, which GitHub Pages serves. Nothing else goes to that branch.

### Publish automatically

`.github/workflows/publish.yml` builds the site and runs `publish.py` on GitHub whenever `main` changes, for instance when a pull request is merged. It can also be started by hand: Actions → Publish site → Run workflow. It takes the private sources from the repository `ogierMontanus/KlausPMortensen`:

| Needed | Path in KlausPMortensen |
|---|---|
| TEI files | `git-sv/sv-data/data/works` |
| `sv.odd`, `sv-custom.css` | `git-sv/sv/resources/odd` |
| Illustrations of the texts | `git-sv/sv-data/data/images` |
| `works.odd` (from andersen-data, `opm/odd`) | `hcandersen-v2-build/works.odd` |
| Pictures of the editorial pages (`uploads.zip`) | `hcandersen-v2-build/uploads.zip`, or unpacked in `hcandersen-v2-build/uploads/` |

GitHub refuses files over 100 MB; if `uploads.zip` is larger, commit the pictures unpacked.

Once, before the first run:

1. Make a fine-grained personal access token (GitHub → Settings → Developer settings → Fine-grained tokens) with access to the repository KlausPMortensen only and the permission Contents: Read-only.
2. In this repository, Settings → Secrets and variables → Actions → New repository secret, named `SOURCES_TOKEN`, with the token as its value.
3. If `gh-pages` is protected, let GitHub Actions push to it.

Without the secret or the two files in `hcandersen-v2-build/`, the run stops with a message that says what is missing. Its log is public, as the repository is; it shows titles and paths, never the texts.

`main` can be protected. `gh-pages` can be protected against deletion and force pushes, but must accept ordinary pushes, or `publish.py` fails.

## Go live on hcandersen.dk

The site is closed to search engines and shows a notice as long as `test = true` in `site.toml`. With `test = false` the build has no notice, is open to search engines and contains a `CNAME` file. That file makes GitHub send visitors from the test address to hcandersen.dk, so publish it only when the domain is about to move.

Before:

1. Verify the domain for the GitHub account that owns this repository (Settings → Pages → Add a domain). GitHub gives a TXT record for the DNS. This keeps others from using the domain.
2. Write down the present DNS records, and lower their TTL to 300 seconds a day ahead. Leave the mail records (MX, SPF, DKIM) alone.
3. Keep the old site and its database running until the new one has been checked. To go back, restore the old DNS records.

On the day:

1. Set `test = false`, then run `python build.py` and `python publish.py`.
2. Under Settings → Pages, check that the custom domain is `hcandersen.dk`.
3. Change the DNS: for `hcandersen.dk` the A records 185.199.108.153, 185.199.109.153, 185.199.110.153 and 185.199.111.153, the AAAA records 2606:50c0:8000::153, 2606:50c0:8001::153, 2606:50c0:8002::153 and 2606:50c0:8003::153, and no other A or AAAA records; for `www` a CNAME record to `ogiermontanus.github.io`. Compare with [GitHub's instructions](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site) first, since the addresses can change.
4. When GitHub has made the certificate (up to 24 hours), turn on "Enforce HTTPS".
5. Open some old addresses and submit `https://hcandersen.dk/sitemap.xml` in Google Search Console.
