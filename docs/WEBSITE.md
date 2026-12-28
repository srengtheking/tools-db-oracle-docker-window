# Website

React pages for Vercel, in `web/`. Planned address: `https://tufu-db-tools.vercel.app/`, if the name is free. **It is not published yet.**

Two steps. The first needs only Python, the second Node.js 22.12 or newer:

```bash
python scripts/build-site.py
```
```bash
cd web && npm ci && npm run build
```

The first one turns the texts of the project into data (JSON, no HTML) in `web/content`, which is in Git, and stops without changing anything when a link in a text or a release entry is wrong. The second one draws the pages into `web/dist`, which is not in Git; Vercel does it itself. Working on the look: [web/README.md](../web/README.md).

| Option of `build-site.py` | |
|---|---|
| `--check` | Changes nothing. Fails when `web/content` does not fit the sources |
| `--check-pages web/dist` | Checks the finished pages: every link, picture and heading, nothing from other servers |
| `--update-releases` | First reads the published releases from GitHub. Use it after publishing one |
| `--url ADDRESS` | Another address |

`ci.yml` does all of this for every push.

## Sources

| | |
|---|---|
| Texts of the guide | `guide/`, the same as in the program: [USER_GUIDE.md](USER_GUIDE.md) |
| Other texts | `website/pages/<language>/`, `website/text.json` |
| Changelog | `CHANGELOG.md` |
| Downloads | `website/releases.json` (from GitHub), `website/metadata/` (signatures), `website/platforms.json` (address, what was tested) |
| Look and behaviour | `web/src/` |

The site loads nothing from other servers, sets no cookies, and counts no visitors. Dark mode, the chosen system and the hidden list of topics are kept in the browser.

## Downloads page

Each file has its own line, also when only some files of a release exist.

- **Files, sizes and SHA-256** come from GitHub, so the page cannot link to something that does not exist.
- **Signature** comes from `release-metadata.json` of the release. The release scripts write it after reading the real signature of every file. The checksum must be the one of GitHub, otherwise the script stops. Without an entry the page says that it is not known.
- **Tested** is written by a person in `platforms.json`, for each version and file. Without an entry the page says *No record*.

## Publish it the first time

1. Merge the branch into `main`, or choose the branch in Vercel as the production branch. `web/` must be on it.
2. Import the repository in Vercel with the settings in [web/README.md](../web/README.md).
3. Open the address. Check a page of the guide, a Khmer page, the search, *Downloads*, and an address that does not exist.
4. If the address is not the planned one, change `url` in `website/platforms.json`, run the script, commit.

From then on **every push to the production branch changes the public website**. To undo a change: *Deployments*, the older one, *Promote to Production*. To take it offline: delete the project in Vercel; the repository is not affected.

## After a release

1. Write into `website/platforms.json` what was tested, and publish the release on GitHub.
2. `python scripts/build-site.py --update-releases`
3. Look at *Downloads*, commit `website/` and `web/content`, and push.

## GitHub Pages

`pages.yml` still exists and can put the same pages on GitHub Pages. It starts only by hand (*Actions > Website > Run workflow*) and needs *Settings > Pages > Source: GitHub Actions*. It has never run. Use one of the two, so that there are not two public copies.
