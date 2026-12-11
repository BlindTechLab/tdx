Tongdaxin Helper

Version 1.7.6 (2026-12-11). For NVDA 2026.3.1 (minimum 2023.1), mainly used with the Tongdaxin finance terminal V7.622.

Note: this add-on was formerly named liuTools. From this version it is renamed to "Tongdaxin Helper" and the version restarts at 1.0. The internal add-on ID is unchanged, so upgrading from liuTools 1.1.1 or earlier is a plain overwrite install; bound custom regions and customised gestures are kept.

Tongdaxin's watchlist table and analysis charts are self-drawn, so NVDA's native browse cursor does not match the on-screen rows and columns. This add-on organises content by the actual position of on-screen text:

1. Row/column browsing: the window's text is split into a grid; browse and read it cell by cell with the numpad, with mouse click/right-click on the current cell.
2. Watch announcements: watch up to 9 cells (e.g. prices); changed values are announced. A watch overview key reports what is being watched at any time.
3. Chart region keys: one key reads one chart region (top data, main pane, sub panes, OHLC row, five-level order book). Any lines can also be marked as a custom region bound to a key; a region overview key reports the bindings.
4. Keyboard wizard announcements: with browsing mode on, typing pops up Tongdaxin's keyboard wizard and the add-on announces the selected item and the total count; arrow-key selection is followed aloud.

The add-on only reads on-screen text, splits it and speaks it. It never simulates cursor keys or operates the target window; the only exception is the numpad slash/asterisk mouse clicks below.

New in 1.7.6
Column-title reading improved: bracketed headers such as PE (dynamic) are read in full; empty cells (dashes) are read as none instead of silence.

New in 1.7.5

- Key sound switch: NVDA+W toggles the numpad key beep, on by default, saved in the NVDA config. When off, browsing, region and watch slot keys are silent; the long-press tone and NVDA+Z are unaffected.
- Column titles: numpad 4 and 6 read the cell content followed by its column title, for example "-1.64, 涨幅" and "3.39, 换手"; the percent sign is not spoken. Numpad 9 and 3 read content only. This applies on list pages with a header row.

Install

Open the "通达信辅助-1.0.nvda-addon" file and confirm, or use "Install from external source" in NVDA's Add-on Store, then restart NVDA. NumLock must be on.

Row/column browsing mode

Toggle: NVDA+Z. On: "行列浏览开", position at the first cell. Off: all watch points are cleared.

In mode: numpad 7 = first cell, 1 = last cell, 8/2 = previous/next row (reads the row name), 9/3 = up/down within the column, 6/4 = next/previous cell (crossing rows at edges), 5 = re-read current cell, slash = click, asterisk = right-click. Only the cell content is spoken (no column names or coordinates). Every key press re-reads the screen live.

Watching (9 slots + overview key)

Slot keys: Shift+Windows+numpad 1..9 (mode only, act on press; key auto-repeat while held is ignored). Pressing a slot key with the cursor on a cell: empty slot = start watching and announce "监视 N, name, value"; slot holding another cell = replace it; slot already watching this cell = stop it; cell watched by another slot = announces which slot.

Watch overview key: Shift+Windows+numpad Plus. Single press: announces the overview in slot order, e.g. "共 3 个监视点。1号槽，…，29.05；…" or "目前没有监视点". Long press (about 0.6 s): stops all watching (a 1200 Hz beep confirms; "全部监视已停止" is announced on release).

Values are compared every 3 seconds; only changes are announced. Turning the mode off clears all watch points.

Chart region keys and custom regions

Region keys: NVDA+Shift+numpad 1..9 (Tongdaxin in foreground; mode not required). Defaults: 1 top data, 2 main pane, 3-6 sub panes 1-4, 7 OHLC data row, 8 five-level order book (price and quantity per level, all ten levels or nothing), 9 no default ("区域9未绑定" until bound).

Region overview key: NVDA+Shift+numpad Plus, single press announces the custom-region bindings (read-only). Long press enters region-delete state (announces the bindings); then pressing a region key deletes that binding, or press Plus again to cancel.

Custom regions: in browsing mode, NVDA+Shift+numpad Divide sets the start line, NVDA+Shift+numpad Multiply sets the end line, then press a region key (1..9) to bind. Binding over an existing region replaces it. Regions are stored as window-relative proportions in liuToolsRegions.json in the NVDA configuration directory, so they survive upgrades and resolution changes.

All keys except the in-mode numpad keys can be remapped under NVDA Preferences > Input gestures, category "行列浏览". Never remap watch keys to numpad Delete: on common keyboards that key is Delete, which deletes watchlist stocks in Tongdaxin.

NVDA+Shift+K and NVDA+Shift+Q are no longer bound (Q was the old region-delete entry, replaced by long-pressing Plus).

Keyboard wizard announcements

With browsing mode on, typing letters or digits in Tongdaxin pops up the keyboard wizard; the add-on announces "selected item, item N of M" (the first item is selected by default). Moving with the up/down arrows announces the newly selected item the same way. The announcement reads the actually highlighted row on screen, so list reordering cannot desync it.

The add-on only observes and speaks; it never simulates arrow keys or presses keys for you. Enter follows Tongdaxin's own rule: if the selected stock is already in the current list page (e.g. the watchlist), Enter only locates its row and a second Enter opens the chart; otherwise Enter opens the chart directly. With browsing mode off, the wizard is not announced.

Version history (brief)

- liuTools 1.0/1.0.1 (2026-11-30): row/column browsing, watching, seven chart region keys, custom regions; 1.0.1 fixed custom regions reading a neighbouring row.
- liuTools 1.1/1.1.1 (2026-12-01): nine watch slots (Shift+Win+numpad 1..9); custom regions extended to 9 slots; five-level order book key (NVDA+Shift+numpad 8); 1.1.1 added prices to the order book readout.
- Tongdaxin Helper 1.0 (2026-12-01): renamed, version reset. Watch overview key (Shift+Win+numpad Plus: single press overview, long press stop all); slot keys act on press without long-press; region overview key (NVDA+Shift+numpad Plus single press); region delete moved to long-pressing NVDA+Shift+numpad Plus; NVDA+Shift+Q removed.
- Tongdaxin Helper 1.0.2 (2026-12-07): chart region keys (NVDA+Shift+numpad 1..9) no longer repeat while held: same-key triggers within 0.35 s are ignored, one press one readout, same suppression as the watch slot keys since 1.0.
- Tongdaxin Helper 1.0.3 (2026-12-07): only the startup log version string is fixed (the 1.0.2 package still carried a hard-coded 1.0.1 string, so the log always read 1.0.1); the repeat suppression is identical to 1.0.2.
- Tongdaxin Helper 1.0.4 (2026-12-07): chart region key repeat suppression now tracks key release (registers inputCore.decide_handleRawKey to watch the nine numpad keys' press/release): the 1.0.2 0.35 s window was useless for region keys, because one region readout takes 0.5–3.5 s, so repeated executions while held are seconds apart and never fall inside the window (user hold test on 2026-12-07: the main panel was read 7 times in 10 s). Old NVDA versions without that interface fall back to the 0.35 s window.
- Tongdaxin Helper 1.0.5 (2026-12-07): adds a second line of defence for region key repeat suppression (busy flag plus a 0.35 s sliding window after each execution ends; every ignored repeat extends the window): the 1.0.4 key-release tracking did not work on the real machine (user hold test on 2026-12-07 still read 12 times, and the raw key callback apparently never received the keys), and the new defence does not depend on that callback. Registration result is now logged at INFO level so the log shows whether the callback is active.
- Tongdaxin Helper 1.0.7 (2026-12-07): widens the post-execution suppression window from 1.0 s to 2.0 s (the 1.0.6 hold test still repeated, with the ohlc row reading once every 1.5 s, so the effective repeat interval of about 1.0–1.5 s was already at the 1.0 s window's edge); the main panel key no longer reads the order book's top row into the main panel (that row sits near the left edge at about x=56, so the 1.0.6 left-edge filter could not catch it — order book rows are now removed from the indicator area by content, while numpad 8 still reads the order book separately and panels read only indicators); adds a diagnostic: the raw key hook only records the raw key events, and the main thread logs them when a suspected hold-repeat slips through, so the next log shows why it slipped through.
- Tongdaxin Helper 1.0.8 (2026-12-07): the watchlist grid's bottom index bar no longer loses its tail (when assigning cells to header-anchored columns, blocks in the same column are always merged in, never dropped): user test on 2026-12-07 showed the bottom bar's last cell only read "总成交" and the amount after it (11574亿) plus the server name could not be read, because the bottom bar extends past the header's rightmost column and the tail blocks were more than 100 px from the merged cell, so the old rule dropped them; in the chart there is no header, so every block is its own cell and the amount is readable.
- Tongdaxin Helper 1.2 (2026-12-07): fixes since the last public release 1.0.1: (1) the watchlist grid's bottom index bar now reads the "总成交" amount — the last cell includes the amount and the server name; real-machine test on 2026-12-07 read "总成交 12036亿" at 13:47 and "总成交 12257亿" at 13:53, updating live with the market; (2) the chart main panel key no longer reads the order book's top row (委比/委差) into the main panel — panels read indicators only, while numpad 8 still reads the order book separately (verified on 通威股份, where the main panel starts with the 支点 text); (3) region key repeat suppression improved: the post-execution suppression window is widened to 2.0 s with a raw key event diagnostic (hold-repeat is still being tuned; single taps work normally).
- Tongdaxin Helper 1.3 (2026-12-07): (1) high-frequency diagnostic logs are now DEBUG level (cell reads, key tracking, full chart rows, capture timing, and similar), while errors, watch changes and key states stay at INFO; spoken content, keys and capture timing are unchanged, and the log is much quieter (adapted from a community fork's 1.2.1). (2) Custom regions now read only the text actually captured inside the region box, without indicator regrouping or title announcements; regions are still stored and restored by their relative position in the Tongdaxin window (adapted from the same fork's 1.2.2). The five-level order book keeps the 1.2 recognition and announcement method with up to six capture attempts (the fork's 1.2.7 cut to two attempts was not adopted, to avoid reporting "no order book" more often).
- Tongdaxin Helper 1.5 (2026-12-08): keyboard wizard announcements (browsing mode on): typing announces the selected item with its index and the total count, arrow-key selection is followed by reading the actually highlighted row (dark-blue background detected via format fields), so Tongdaxin's list reordering cannot desync the announcement. The add-on only observes keys and speaks; it never simulates cursor keys.
- Tongdaxin Helper 1.6 (2026-12-09): steadier chart reading (a new capture is adopted only when it reaches 85% of the working grid, so row numbers stop jumping between capture states; values may be a few seconds old between rich captures); keyboard wizard announces "16 or more" when the match list overflows one screen; custom regions box only the segment under the cursor (old regions need re-binding to narrow); page switches no longer mis-anchor the cursor; small robustness fixes (monotonic block positioning, scaled tolerances, hole-fill collision).


What's new in 1.7 (2026-12-10)
- Separate stock and index region sets, Alt+NumpadPlus to switch, 9 slots each; index set Numpad8 reads rise/fall distribution by default.
- Whole-row reading on Numpad2/8, toggled by NumpadPlus, saved in NVDA config.
- Quote and custom region fallback to the latest rich capture.
- Higher early-exit thresholds, less log noise.
