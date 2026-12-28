# Oracle on Apple Silicon

Macs with an M1 or newer have an ARM processor. Most Oracle images, also `hunsreng/oracle12c:tufu`, are made for Intel (`amd64`).

- The program shows the processor of the image and of Docker, and **does not start a foreign image by itself**.
- *Advanced options* offers emulation. It is slow, needs more memory, and Oracle does not support it. Oracle 12c and 19c for Intel often fail to create a database or stop later. **This project has not tested it.** Use it only for data that you can lose.
- Images for `arm64` work without emulation, if Oracle offers one for the version that you need.

What works well: a database on a server or on an Intel computer. Connections, SQL, monitoring, and backup and restore through the connection need no Docker on the Mac.
