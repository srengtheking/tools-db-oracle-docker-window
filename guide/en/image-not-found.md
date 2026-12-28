---
title: The Oracle image is not found
summary: Docker does not have this image, or may not download it.
category: trouble
order: 3
open: images
related: import-image
keywords: no such image pull access denied manifest unknown repository does not exist
---
## Meaning

The image is not on this computer, and Docker could not download it.

## Possible causes

- The name or the tag is spelled differently. `oracle12c:tufu` and `oracle12c:latest` are two images.
- The image is private and you are not signed in to the registry.
- It was never loaded on this computer.

## Check safely

```bash
docker image ls
```

## Solution

- Compare the name, letter by letter, with the list in **Images**.
- For a private image, sign in with `docker login` in a terminal, then pull again.
- Ask the owner for a TAR file and use **Import Image**.

## In TUFU DB Tools

*Images > Pull Image* or *Import Image*. See [Get an Oracle image](import-image).
