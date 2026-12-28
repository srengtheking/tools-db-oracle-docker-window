---
title: Advanced options
summary: CPU, memory, SID, variables, networks and the command preview.
category: container
order: 3
open: create
related: first-container,storage-safety
keywords: advanced cpu memory sid pdb environment network restart template compose
---
Press **Advanced options** in *Create Container*. The nine steps use the same values as Quick Create.

| Step | What you set |
|---|---|
| Image | The image, and the processor type if it differs from your computer |
| Database | SID, pluggable database, password, character set |
| Ports | Host port, extra ports, access from your network |
| Storage | Volume or folder, dump folder, more folders |
| Resources | Memory, processors, shared memory |
| Advanced | Environment variables, network, labels, restart rule |
| Checks | Everything that would go wrong, before anything is created |
| Review | The Docker command, a script and a Compose file |
| Create | Progress and the login test |

## Good to know

- **SID and service.** The SID names the instance. You connect to the *service*: the pluggable database, for example `ORCLPDB1`.
- **Character set.** Keep `AL32UTF8`. It stores Khmer and all other languages.
- **Network access.** By default only your own computer can connect. Turn on access for other computers only when you need it, with a strong password and a firewall rule.
- **Environment variables.** The program warns about variables that the image does not read.
- **Passwords** never appear in the preview, the script or the Compose file.

## Templates

*Save template* writes the settings to a file, without passwords. Your team can load it with *Load template*.
