# Design of Mead

The base is `mead/static/base.css`. Do not edit it. The product components are
in `mead/static/site.css`.

## Colours

The staff chooses the colours on the Theme page. `/theme.css` serves them.
The defaults come from the KGSA logo.

| Variable | Default | Used for |
|---|---|---|
| `--ink` | `#16191c` | text |
| `--paper` | `#ffffff` | background |
| `--accent` | `#25613a` | main action, links, current menu item |
| `--accent-hover` | 85% of the accent, mixed with black | main action on hover |
| `--secondary` | `#f2c430` | the line above the header, the bar of a quote |

`mead/theme.py` refuses a text or an accent below a contrast of 4.5:1.

## Deviations from the base

- `--secondary` is a second colour. The brief of the association asks for it.
  It is decoration only: it never carries text or a state.
- The staff can upload a font file (WOFF2). The brief asks for one font for the
  headings and one for the text. The site serves the file itself.
- `.notice-error` has a red bar. It is the one colour outside the theme.
- `.grid` uses `auto-fill`, so a single card does not fill the row.
