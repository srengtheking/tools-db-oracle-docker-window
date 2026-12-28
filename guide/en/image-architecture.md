---
title: The image is for another processor
summary: An Intel image on an ARM computer, or the other way round.
category: trouble
order: 4
open: engine
related: apple-silicon,without-docker
keywords: exec format error platform linux/amd64 arm64 does not match no matching manifest
---
## Meaning

Every image is made for a type of processor. Messages such as `exec format error` or `requested image's platform (linux/amd64) does not match the detected host platform (linux/arm64/v8)` say that image and computer do not fit.

## Possible causes

- An Oracle image for Intel (`amd64`) on a Mac with Apple Silicon (`arm64`).
- The image was exported on another type of computer.

## Check safely

```bash
docker image inspect --format "{{.Os}}/{{.Architecture}}" yourname/oracle19c:tag
docker version --format "{{.Server.Arch}}"
```

The two results should name the same processor.

## Solution

Use a database on another computer, or an image for your processor. Emulation is possible but not reliable: read [Oracle on Apple Silicon](apple-silicon).

## In TUFU DB Tools

*Create Container* compares both and warns before anything is created.
