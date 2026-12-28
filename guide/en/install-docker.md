---
title: Install Docker Desktop
summary: Needed only for databases on your own computer.
category: start
order: 6
open: engine
related: first-container,without-docker,docker-not-running
keywords: docker desktop wsl2 virtualization
---
Skip this if you only connect to databases on other computers.

## Install

1. Download Docker Desktop from [docker.com](https://www.docker.com/products/docker-desktop/) and install it.
2. Start it and wait until it says that the engine is running.
3. In TUFU DB Tools open **Docker Status**. It shows the version, the memory and whether Oracle can run.

::: windows
Docker Desktop uses WSL 2 or Hyper-V. If it asks for WSL 2, follow its instructions and restart the computer. Virtualization must be turned on in the BIOS. Use **Linux containers**: Oracle images do not run as Windows containers.
:::

::: macos
Take the Docker Desktop file for your chip: *Apple silicon* or *Intel chip*. Docker asks for your password to install its helper programs.
:::

## Give Docker enough memory

Open *Docker Desktop > Settings > Resources*. One Oracle database needs at least 2 GB; 4 GB is comfortable. With WSL 2 the limit is set by Windows and there is no slider.

TUFU DB Tools never changes the settings of Docker Desktop.
