# Privacy

## The program

TUFU DB Tools sends nothing to us. It has no account, no usage statistics and no automatic update check.

It makes connections only for what you do:

- to the Oracle databases that you enter
- to Docker on your computer, and through Docker to a registry when you pull an image
- to your browser, when you open a link

**What it keeps on your computer**

| What | Where |
|---|---|
| Passwords of connections | Windows Credential Manager or the macOS Keychain. If neither works, only in memory until you close the program |
| Connections without passwords, settings, history of jobs and SQL, schedules | A folder of your user account |
| Logs | The same folder. Passwords that the program knows are masked |
| Backups | The folder that you choose. **Dump files are not encrypted**: whoever has the file can read the data |

The history keeps the last 1000 SQL statements that you ran, with passwords masked. Uninstalling keeps these files; you can delete them yourself.

**Connections to a server** are encrypted only when you turn on TLS and the server supports it. Without it, others on the way could read your data. The program asks before it sends a dump over such a connection.

A version 1 `config.json` next to the old program still holds passwords in plain text. Delete it when you no longer need version 1.

## This website

These are fixed pages. The site sets no cookies, has no forms and no analytics, and loads nothing from other companies. Your browser keeps three choices on your own computer: dark or light, Windows or macOS, and whether the list of topics is shown.

The hosting company, Vercel, receives your IP address and browser name when a page is loaded, as every web server does. Downloads come from GitHub. Their own privacy rules apply there: [Vercel](https://vercel.com/legal/privacy-policy), [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
