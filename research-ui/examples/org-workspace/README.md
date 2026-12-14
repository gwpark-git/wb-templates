# Calibration notebook

[AI-generated text](credits.txt) · Project direction by **Gunwoo Park**

Change a measurement, follow a named equation and turn a question into an agenda entry. The example uses one invented document with a known answer. A five-pixel displacement at 0.4 µm per pixel gives 2.0 µm. Editing the text changes the reading pane. It never recalculates the table.

## Build a local copy

Start in a **copy** of [research-ui](../../README.md) with Node 24 and npm 11. Keep the lockfile. With a reviewed local npm cache you can add `--offline` to the install command.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run typecheck
npm test
npm run example -- ../calibration
```

Choose a destination that does not exist. Keep the five files together. The page uses `index.html`, `desk.css` and `desk.js`. It links to `credits.txt` and `NOTICES.txt`. Open `index.html` in a modern browser with Web Crypto. Chromium can read this folder offline. If your browser restricts local files, serve only the built directory on the loopback interface.

```sh
python3 -m http.server 8021 --bind 127.0.0.1 --directory ../calibration
```

Visit <http://127.0.0.1:8021/> on that machine. Close the server when finished. The example requires neither a Jupyter account nor a Python kernel.

## Try a round trip

On a narrow screen, scroll the reading pane below the text editor.

1. In **Check three readings**, choose **the equation**. The editor selects the name `eq-scale` on line 9. Find the original TeX just below it.
2. Select **Agenda** and open **Verify the scale**. Choose **Capture → Task**, check **This tab / Lab / Calibration.org** and enter “Repeat the measurement”. Choose **Review and save…**. Cancel the browser confirmation. The source should remain unchanged.
3. Choose **Review and save…** again and confirm once. This host appends to the open tab. Use **Download Org** and check for one new TODO. If you also kept a passage comment, use **Download notes** to keep it separately.
4. Choose **Export**, change the title, then choose **Preview**. The title change applies only to the reading copy. Check the table and formula before downloading HTML. Print through the browser for a PDF. Reopening the downloaded HTML displays a static edition. It contains no editor, live agenda or runnable scripts.

Reloading the example starts over. It never opens another file automatically. Reading a notes file and copying a selection require explicit actions. Browser or clipboard permissions may limit those actions.

## Adapt the host

[desk.tsx](desk.tsx) supplies the editor, an edition digest, one in-memory registration and explicit clipboard, print and download callbacks. It delegates parsing, passage validation, scheduling, Capture and preview to the [shared interfaces](../../docs/CONTRACT.org#org-workspace). [index.html](index.html) supplies the document shell and local content policy. [desk.css](desk.css) lays out the controls and reading panes. [build.mjs](build.mjs) bundles the example and writes the licenses of the included modules. Keep `NOTICES.txt` with the build.
