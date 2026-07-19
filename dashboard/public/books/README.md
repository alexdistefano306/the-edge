# Book chips (`public/books/`)

These `.svg` files are **original placeholder chips** — a solid colored circle with
the book's initials — rendered by `components/BookLogo.tsx` in the Line Discrepancy
matrix header. They are **not** the real sportsbook logos: no brand logotypes, no
crowns, no traced or fetched trademarked artwork. Their only job is to make the
matrix read cleanly (and with zero 404s) before any official logos are dropped in.

## Dropping in a real logo

To replace a placeholder chip with an official logo, drop the book's own logo file
into this folder named by its **canonical key** (below), as `<key>.svg`:

```
public/books/fanduel.svg   ← replaces the FD placeholder chip
```

`BookLogo` loads `/books/<key>.svg`. Overwrite the placeholder with the real file
(keep the `.svg` name) and it renders instead — no code change needed.

- Prefer a roughly square, transparent-background SVG; it is masked to a circle
  (`rounded-full`) at ~22px, so a square or circular mark reads best.
- If a chip's file is missing or fails to load, `BookLogo` automatically falls back
  to an in-code colored-initial chip (same look as these SVGs), so the header never
  shows a broken image.

### Using PNGs instead of SVGs

If you only have PNGs, change the `src` extension in `components/BookLogo.tsx`
from `.svg` to `.png` and name the files `<key>.png`. Pick **one** extension
convention and keep every book on it. `.svg` is recommended (crisp at any size).

## Canonical keys (9)

| key          | book        | placeholder color |
|--------------|-------------|-------------------|
| `pinnacle`   | Pinnacle    | red    `#dc2626`  |
| `fanduel`    | FanDuel     | blue   `#1e88e5`  |
| `dk`         | DraftKings  | green  `#53d337`  |
| `prizepicks` | PrizePicks  | purple `#7c3aed`  |
| `underdog`   | Underdog    | amber  `#f59e0b`  |
| `parlayplay` | ParlayPlay  | pink   `#ec4899`  |
| `rebet`      | Rebet       | cyan   `#06b6d4`  |
| `prophetx`   | ProphetX    | indigo `#6366f1`  |
| `onyxodds`   | OnyxOdds    | ink    `#111827`  |

Keys, names, colors, and initials come from `BOOK_META` in `lib/discrepancy.ts` —
keep this table and the chips in sync with that source of truth.
