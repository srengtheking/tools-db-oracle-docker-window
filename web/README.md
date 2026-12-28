# Website

React with JSX, made from the template of `npm create vite@latest web -- --template react`. Every page is drawn by React components, and React Router changes the pages. `npm run build` also writes each page as a finished file, so that it opens at once and search engines can read it.

```bash
npm install
```
```bash
npm run dev
```

| Command | |
|---|---|
| `npm run dev` | Development server; changes appear at once |
| `npm run build` | The finished website in `dist/` |
| `npm run preview` | Shows `dist/` on this computer |
| `npm run lint` | Finds mistakes in the code |

| Folder | |
|---|---|
| `src/main.jsx`, `src/App.jsx` | The start |
| `src/routes.jsx` | The addresses: `/about`, `/docs/backup`, `/km/about` ... |
| `src/pages/` | One component for each kind of page |
| `src/components/` | Header, search, pictures. `Text.jsx` draws the texts, with a component for each kind of block |
| `src/content.js` | Loads the texts from `content/` |
| `src/index.css` | The look |
| `content/` | Texts and downloads as JSON, and pictures. **Made by a script, do not edit**: change the sources and run `python scripts/build-site.py` in the main folder ([docs/WEBSITE.md](../docs/WEBSITE.md)) |
| `prerender.js` | Last step of the build: the finished files in `dist/` |

## Publish on Vercel

*Add New > Project*, import the GitHub repository, then:

| Setting | Value |
|---|---|
| Project Name | `tufu-db-tools` |
| Framework Preset | Vite |
| Root Directory | `web` |
| Build Command | `npm run build` |
| Output Directory | `dist` |
| Install Command | `npm ci` |
| Environment Variables | none |

`vercel.json` says the same, so after choosing the *Root Directory* nothing else has to be typed. Node.js 22.12 or newer is needed.

The address is then `https://tufu-db-tools.vercel.app/`, **if that name is still free**. With another address, change `url` in `website/platforms.json`, run `python scripts/build-site.py` and commit: the pages, `sitemap.xml` and `robots.txt` contain it.

> **After the project is connected, Vercel publishes by itself.** Every push to the production branch (normally `main`) changes the public website, and every push to another branch gets a preview address. This folder must be on the production branch: merge the branch first, or choose another one in *Settings > Environments > Production*.

To publish only by hand, add `"git": { "deploymentEnabled": false }` to `vercel.json` and use *Create Deployment* in Vercel.

## What is never here

The program itself, settings, passwords, connections, dumps, certificates and tokens. The pictures show sample data. The website has no server code, no cookies and no visitor counting. Vercel, as the host, sees the IP address of visitors, as every web server does.
