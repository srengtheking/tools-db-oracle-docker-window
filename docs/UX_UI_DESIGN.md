# Interface design

- **Colours**: dark navy (background `#0B1120`, sidebar `#101929`, cards `#152136`, primary `#2563EB`, accent `#60A5FA`, text `#F1F5F9`, secondary `#94A3B8`, input borders `#334155`, soft lines `#22304A`, warning `#F59E0B`, error `#EF4444`) and a light theme. All in `app/ui/theme.py`; pages never use fixed colours.
- **State is always written, never colour only** (for example "running", "fail").
- **Menu**: all pages are always visible under six headings; nothing folds. It scrolls on small windows. Import and Pull are buttons on *Images*; sessions, storage, archive logs and performance are tabs of *Database Monitor*.
- **Dashboard**: one card names the next useful step and has the button for it. Four numbers, four shortcuts, recent jobs, computer load.
- **Every page**: title, one line that explains it, page actions at the top right, actions for the selected row above its table. No dropdown menus for actions: the main ones are in the bar, the others are smaller buttons in a line that wraps. Buttons that do not fit the selected row are greyed out.
- **Buttons that need a row** are disabled until one is selected (`DataTable.needs`).
- **Rare options** are in closed sections (`Section`). The defaults must be right for most people.
- **Empty and not connected**: the page says what is missing and has the button that fixes it (`EmptyState`), not empty tables.
- **Dangerous actions**: a plain confirmation that names the target; for data loss, the user types the object's name. SQL that changes the database is shown before it runs.
- **Progress** is shown as a percentage only when it is real (Oracle's DBCA, file copies). Otherwise the bar only shows activity.
- **Production** connections have a red border in the header.
- **Low resources**: pages are created when first opened, monitors stop when hidden, lists are loaded in pages.
- **Keyboard**: Ctrl+1 to Ctrl+6 pages, F6 refresh, Ctrl+B sidebar, Ctrl+Enter run statement, F5 run script.
- **Languages**: English and Khmer. Khmer covers the navigation and common words only and needs a review by a native speaker.
