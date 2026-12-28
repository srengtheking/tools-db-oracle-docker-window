---
title: Get an Oracle image
summary: Use an image that you have, load a TAR file, or pull from a registry.
category: container
order: 2
open: images
pages: images
related: first-container,image-not-found,image-architecture
keywords: image tar import export pull registry load
---
An image is the packed Oracle software. TUFU DB Tools does not bring one. An image that is already on this computer is never downloaded again.

## Load a TAR file

1. Open **Images** and press **Import Image**.
2. Choose the `.tar` file. Loading several gigabytes takes some minutes.
3. The image appears in the list. Press **Create Container** to use it.

## Pull from a registry

Press **Pull Image** and enter the name with its tag, for example `yourname/oracle19c:tag`. Private images need a login first; do that in a terminal with `docker login`. TUFU DB Tools does not store registry passwords.

> [!WARNING] Use only images from people you trust. An image is a program that runs on your computer.

## Pass an image to a friend

Select it and press **Export**. The TAR file can be loaded on another computer. Both of you need the right to use the Oracle software in it, and the same type of processor: see [Oracle on Apple Silicon](apple-silicon).
