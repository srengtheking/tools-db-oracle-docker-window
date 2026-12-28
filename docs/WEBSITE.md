# Website

Address after publishing: `https://srengtheking.github.io/tools-db-oracle-docker-window/`. **It is not published yet.**

```bash
python scripts/build-site.py
```

Writes `build/site` (not in Git) and fails when a link, a picture or a heading is wrong. Only Python is needed. To look at it: `python -m http.server --directory build/site 8000`.

| | |
|---|---|
| Texts of the guide | `guide/`, the same as in the program: [USER_GUIDE.md](USER_GUIDE.md) |
| Other pages | `website/pages/<language>/`, `website/text.json` |
| Changelog | `CHANGELOG.md` |
| Downloads | The releases on GitHub (`--releases FILE`), and `website/platforms.json` |
| Look | `website/style.css`, `site.js`, `theme.js` |

The site loads nothing from other servers, sets no cookies, and counts no visitors. Dark mode and the chosen system are kept in the browser.

**Downloads page**: files, sizes and SHA-256 come from GitHub, so it cannot link to something that does not exist. What was tested and how it is signed is written by a person in `platforms.json`, for each version. Without an entry the page says *No record*.

## Publish it the first time

1. Merge the branch into `main`. GitHub only offers workflows that are on the default branch.
2. *Settings > Pages > Build and deployment > Source*: **GitHub Actions**.
3. *Settings > Environments > github-pages*: allow only the branch `main`, and add yourself as required reviewer if you like.
4. *Actions > Website > Run workflow*.

Run it again after a release or a change of the texts. Nothing starts it by itself. To take it offline: *Settings > Pages > Unpublish site*.
