# Liquid Glass

A TUFU design inspired by modern iOS: floating rounded bars, frosted panels, light on the edges, soft shadows. It is not Apple's material and does not claim to look the same.

## How it is drawn

- The background is **one picture**, made when the window size or a setting changes. A second, blurred copy is the "glass". A panel paints the part of that copy that lies behind it, then its tint, edge light and shadow.
- There is no timer and no redraw while nothing changes. There is no live blur.
- Tables, SQL editors, input fields, lists and logs are nearly or fully opaque, so text stays easy to read.
- The memory for the pictures is given back when another style is chosen.

## Quality

| Quality | Panels | For |
|---|---|---|
| Low | Plain tinted colour, no blur, no shadow | Remote Desktop, little memory, transparency turned off in Windows |
| Balanced | Blur at reduced size, soft shadow | 16 GB laptops |
| High | Finer blur, larger shadow | More memory |

**Automatic** chooses from what Windows reports, and *Performance mode: Low Resource* always gives Low. The Appearance page shows the quality in use and why. It does not change how many jobs run at once, and no particular graphics card is needed.

## What Windows does

On Windows 11 build 22621 or newer the title bar uses the official Mica material. Everything else is drawn by this application on the processor. The Appearance page says which of the two is active.
