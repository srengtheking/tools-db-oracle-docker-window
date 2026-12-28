# Website for Vercel

The finished pages of the website. Everything in `public/` is **made by a script**: do not edit it, change the sources ([docs/WEBSITE.md](../docs/WEBSITE.md)) and run this in the main folder:

```bash
python scripts/build-site.py
```

Then commit `web/` together with the sources. `ci.yml` fails when `public/` does not fit the sources.

| | |
|---|---|
| `public/` | The pages, pictures, styles and scripts. The only thing that Vercel serves |
| `public.files.txt` | Files that the script made. It replaces and deletes only these, and never your own files |
| `vercel.json` | Settings for Vercel: no build, no installation, security headers, addresses with `/` at the end |

## Settings in Vercel

*Add New > Project*, import the GitHub repository, then:

| Setting | Value |
|---|---|
| Project Name | `tufu-db-tools` |
| Framework Preset | Other |
| Root Directory | `web` |
| Build Command | empty (switch *Override* on) |
| Output Directory | `public` |
| Install Command | empty (switch *Override* on) |
| Environment Variables | none |

The address is then `https://tufu-db-tools.vercel.app/`, **if that name is still free**. With another address, change `url` in `website/platforms.json` and run the script again: the pages, `sitemap.xml` and `robots.txt` contain it.

> **After the project is connected, Vercel publishes by itself.** Every push to the production branch (normally `main`) changes the public website, and every push to another branch gets a preview address. This folder must be on the production branch: merge the branch first, or choose another one in *Settings > Environments > Production*.

To publish only by hand, add `"git": { "deploymentEnabled": false }` to `vercel.json` and use *Create Deployment* in Vercel.

## What is never here

The program itself, settings, passwords, connections, dumps, certificates and tokens. The pictures show sample data. The website has no server code, no cookies and no visitor counting. Vercel, as the host, sees the IP address of visitors, as every web server does.
