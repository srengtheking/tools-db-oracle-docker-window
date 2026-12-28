---
title: Encrypted connections
summary: Turn on TLS for databases on a network.
category: connect
order: 2
open: connections
related: connections,remote-backup
keywords: tls tcps ssl wallet certificate encryption
---
Without encryption, others on the network could read your data on its way. TLS prevents that, if the server offers it. Ask the administrator for the TCPS port.

## Turn it on

1. Open the connection and *More options*.
2. Turn on **Encrypted connection (TLS)** and enter the TCPS port, often `2484`.
3. If the server uses a private certificate, choose the **Certificate folder** with `ewallet.pem`. Leave it empty if your computer already trusts the certificate.
4. Press **Test connection**.

## What is checked

The certificate and the server name are always checked, and there is no switch to ignore a wrong one. If the test fails, the host name in the connection must be the name in the certificate.

## Limits

- Oracle's own *native network encryption* needs an Oracle Client. Set its folder in *Settings* and restart.
- TLS was tested through a TLS relay in front of a test database, not against Oracle's own TCPS listener.
- A connection to a container on your own computer does not leave the computer and needs no TLS.
