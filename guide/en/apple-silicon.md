---
title: Oracle on Apple Silicon
summary: Why Oracle images may not run on an M1 or newer Mac, and what to do.
category: container
order: 6
open: engine
related: without-docker,image-architecture,install-macos
keywords: m1 m2 m3 m4 arm64 amd64 rosetta emulation qemu architecture
---
Macs with an Apple chip have an **ARM** processor. Most Oracle 12c and 19c images are made for **Intel and AMD** (`linux/amd64`).

## What the program does

It compares the processor of the image with the one of Docker, and tells you before you create anything. If they differ, creation is blocked until you turn on **Run with emulation** yourself.

## What emulation means

Docker Desktop can translate Intel programs, for example with *Rosetta*. For Oracle this is not reliable:

- the database can stop during creation or crash later
- it is much slower and needs more memory
- neither Oracle nor this project has tested it

> [!WARNING] Do not use an emulated Oracle database for data that you cannot lose. We cannot promise that an image for Intel runs on Apple Silicon.

## Better ways

1. **Connect to a database on another computer.** This works fully. See [Connect without Docker](without-docker).
2. **Use an image for ARM**, if one exists for your version. Oracle has published ARM versions of some releases; check Oracle's documentation and license terms.
3. **Ask a friend with a Windows or Intel computer** to run the container and open its port to your network.

## Turn on emulation

*Create Container > Advanced options > Image > Run with emulation*. In Docker Desktop, *Settings > General* has an option for Rosetta. Then test with data that you can lose.
