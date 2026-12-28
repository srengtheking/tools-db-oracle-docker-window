# Appearance

Three styles (**Solid**, **Liquid Glass**, **Classic**) in **Dark**, **Light** or **System** (follows Windows). A new installation starts with Solid Dark; an installation of the beta keeps its dark or light mode.

"Classic" is a style of this application. It is not the version 1 program: that is `python main.py --classic`.

## How it works

| Part | Job |
|---|---|
| `app/core/appearance.py` | The settings: defaults, allowed values, `clean()` for anything read from disk, `migrate()` for the old `theme` setting. No Qt |
| `app/ui/theme.py` | `C` (colours), `T` (sizes and fills), the style sheet, icons, `manager` |
| `app/ui/glass.py` | The picture behind the window and the panels of Liquid Glass |
| `app/ui/pages/appearance_page.py` | The page. Every change is applied at once and saved |

`theme.manager.apply()` changes the look **of the widgets that exist**. Nothing is created again, so SQL sessions, uncommitted changes, scripts, results, forms and running jobs stay as they are. `tests/test_appearance.py` proves this.

The style sheet is set on pages, bars and dialogs (`theme.dress`), not on the application: Qt works through every widget below a style sheet, and one for everything took more than 2 seconds with all pages open. A hidden page gets it when it is shown. With all pages open a change now takes about 0.3 seconds.

## Rules for new widgets

- Never write a colour. Use `theme.C["accent"]`, and read it when painting, not once at start.
- A label with a state: `theme.tint(widget, "error")`. It follows later changes.
- Anything else that depends on the look: `theme.bind(widget, function)` runs it now and after every change.
- A new top-level window: `theme.dress(window)`. `Dialog` and `Page` do it themselves.

## Adding a style, colour or background

Add the name in `appearance.py`, the colours in `theme.colours()`, and the picture in `glass.scene()` for a background. The contrast test checks text against its background for all combinations: at least 4.5 to 1, a little less for the coloured error and success words.
