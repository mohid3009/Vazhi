# Vazhi landing page: "Sand & Charcoal"

The design rules for the public page about Case Desk. The page is **separate from the app**: it lives in `landing/`, is
built and hosted on its own, and shares no code with `ui/`. The app works offline and must never load anything from it.

Calm and editorial, like a well-kept case file. **Sand** sections (warm paper, charcoal type) alternate with
**charcoal** sections (dot grid, grain, a soft brass glow). One drawn line, the **trail**, runs down the page and ties
the sections together. It comes from the logo: a dot, a curve, a diamond.

| Reference | What we take |
| --- | --- |
| Harmoniq | Serif headline with one *italic* word, record tiles in an arc above it, a soft circular wash |
| micro | Sand with a dot grid, a centered closing call to action, a giant wordmark footer |
| Perplexity | A charcoal section with film grain and a low glow |
| Flora | Thin curved connector lines between cards |
| PlayerZero | A node diagram around a raised center tile, a strip of facts |

**Who reads it:** hackathon judges first, then police officers deciding whether to try it. Both should understand what
the app does, and why its answers can be checked, within one screen.

---

## Color

Sand and charcoal. Every other color is an earth tone. No blue sky, violet or orange glow. Values are copied from
`:root` in `ui/src/style.css`; if the app's colors change, change them here too. Define them once in
`landing/style.css` and **never write a color anywhere else**.

### Sand (default)

| Token | Value | App token | Use |
| --- | --- | --- | --- |
| `--paper` | `#F1EBDF` | `--bg` | Page background |
| `--paper-raised` | `#FDFBF6` | `--card` | Cards, tiles, secondary buttons |
| `--paper-sunk` | `#EBE1CC` | `--accent-soft` | Wells, hover fills, hero wash |
| `--ink` | `#2A2925` | `--fg` | Headlines, body, primary buttons |
| `--ink-muted` | `#5F594E` | `--muted` | Secondary copy, captions, micro labels |
| `--link` | `#765530` | `--link` | Links, the italic word in a headline |
| `--rule` | `#DED4C0` | `--line` | Hairlines, card borders (decoration only) |
| `--rule-strong` | `#8A7F6C` | `--edge` | Button borders, the trail line. Never text |

### Charcoal

| Token | Value | App token | Use |
| --- | --- | --- | --- |
| `--night` | `#2A2925` | `--nav` | Section background |
| `--night-raised` | `#3D3A32` | `--nav-on` | Cards |
| `--night-ink` | `#FBF7EE` | `--accent-fg` | Text |
| `--night-muted` | `#D3CAB7` | `--nav-muted` | Secondary text |
| `--night-rule` | `rgb(255 255 255 / 0.14)` | | Hairlines |
| `--brass` | `#D6BD8A` | `--mark` | Logo, links, trail line and glow, on charcoal only |

Brass is the one bright accent. On sand it is too pale for text or lines: use `--link` instead.

### Record colors and shapes

These mean the same thing here as in the app. Use them only for records, never as decoration, and always pair the color
with its shape and a word.

| Record | Token | Value | Shape |
| --- | --- | --- | --- |
| Phone | `--phone` | `#3F6473` | Circle |
| Handset (IMEI) | `--imei` | `#8A5A24` | Square |
| Account | `--account` | `#586B34` | Diamond |
| Other case | `--case` | `#7D4A57` | Hexagon |

On charcoal, put these shapes on a `--paper-raised` tile; they are too dark to sit on charcoal directly.

### Status

Text color on its soft fill: done `#4C5828` on `#E7E8D0`, check this `#704C0C` on `#F2E2BA`, failed `#92331E` on
`#F4DED3`.

The page has one color scheme. Charcoal sections already give the contrast, so there is no dark mode.

## Type

| Role | English | Tamil | Settings |
| --- | --- | --- | --- |
| Display | Instrument Serif 400 | Noto Serif Tamil 500 | English: tracking `-0.02em`, leading `1.0`. Tamil: tracking `0`, leading `1.35` |
| UI and body | Geist 400/500 | Noto Sans Tamil 400/500 | 17px. Leading 1.6, Tamil 1.75 |
| Records | Geist Mono 400 | Geist Mono 400 | File names, row numbers, account numbers. Nothing else |

- **Scale:** display `clamp(44px, 7vw, 92px)`, h2 `clamp(34px, 5vw, 60px)`, h3 20px, body 17px, small 14px, micro 13px.
  In Tamil, use about three quarters of the display and h2 sizes, because Tamil words are longer.
- **The accent word:** one word per headline, *italic* and `--link` on sand, `--brass` on charcoal. Tamil has no italic,
  so there it changes color only.
- **Micro labels:** Geist 500, sentence case, no wide tracking. Do not use uppercase: it has no Tamil equivalent.
- **Numbers:** `font-variant-numeric: tabular-nums`. Amounts use Indian grouping: ₹4,85,000.
- Self-host all fonts through Fontsource, as the app does. No requests to font servers.

## Language

- English at `/`, Tamil at `/ta/`, with a switch in the header. Set `lang` on `<html>`.
- **One language per page.** No Tamil decoration on the English page and no English on the Tamil page. The product name
  and the switch itself are the only exceptions.
- Start from the wording in `ui/src/strings.js` (`aboutTitle`, `aboutAsk`, `aboutTrail`, `aboutGraph`, `aboutSafe`).
  A fluent Tamil speaker must check the Tamil page before it goes public.

## Page, in order

| # | Section | Ground | Content |
| --- | --- | --- | --- |
| 1 | Header | Sand | Logo and name, language switch, one button |
| 2 | Hero | Sand | Headline, one sentence, two buttons. Four record tiles in an arc. The trail starts here |
| 3 | Ask | Sand | A real question and its answer, with the source file and row marked |
| 4 | Follow the money | Charcoal | The money trail, drawn payment by payment. The page's one big moment |
| 5 | See the links | Sand | Node diagram: a phone in the center, linked to handsets, accounts and another case |
| 6 | Why you can check it | Charcoal | Question → fixed search → ordinary code → answer with its source |
| 7 | Facts | Sand | Three or four facts from the table below |
| 8 | Limits | Sand | What it does not do, in plain words |
| 9 | Closing | Charcoal | One line, one button, giant "Case Desk" wordmark. The trail ends in its diamond |

Draft copy:

- **Hero:** "Follow the *money*, and see every record behind it." Then: "Case Desk reads call records, IP records,
  subscriber forms and bank statements, and answers questions about them in Tamil or English. It works offline."
- **Follow the money:** "Trace a payment from account to account, and see which accounts to act on *first*."
- **Closing:** "Open a made-up case and *try* it."

**Buttons.** Three, in the hero and the closing section: **Download installer** (primary), **GitHub** and **Watch on
YouTube**. Their addresses are in `src/links.js`. An empty address shows the button disabled with "coming soon", so the
page never offers something that does not exist.

## What the page may say

| Fact | Source |
| --- | --- |
| Works without the internet and sends nothing out | `README.md` |
| Every answer shows the file and row it came from | `README.md` |
| The model picks one of 16 fixed searches; ordinary code fills in every number, name and date | `README.md` |
| 0 wrong values in 150 test questions | `docs/MODEL.md` |
| Right search: English 94%, Tamil 96%, Tamil typed in English letters 74% | `docs/MODEL.md` |

- Next to any test result, say that the project wrote the questions and ran them on made-up records. Show all three
  languages together, including the weak one.
- **Never claim** that it proves guilt, gives legal advice, is used or approved by any police force, or encrypts its
  database. Shared case files are encrypted; the database is not.
- **Never use** the Tamil Nadu Police emblem, any government seal, or invented quotes, customers or usage numbers.
- **Made-up records only.** Every screenshot, name and number comes from demo mode, with "Made-up records" shown beside
  it. Never show a real case, even blurred.
- The Limits section says: scanned PDFs are not read, a dashed step means "check this" and not "this happened", and an
  officer must check each answer against its source.

## Shape, depth, texture

- **Round everything**, as in the app: `9999px` for buttons, chips and the header bar; `18px` for tiles; `24px` for
  cards; `32px` for large panels. The record shapes are the only sharp corners.
- **Shadow:** one, for floating tiles only: `0 10px 30px -12px rgb(42 41 37 / 0.25)`.
- **Dot grid:** a CSS `radial-gradient`, 24px apart, in the hero and on charcoal. Keep it faint and never behind body text.
- **Grain:** one small tiled noise image on charcoal sections, so the brass glow does not band.

### The trail

- One SVG path, 2px, `--rule-strong` on sand and `--brass` on charcoal. It starts at a dot in the hero and ends at a
  diamond in the closing section.
- **Solid** means the records show it. **Dashed** (`5 4`) means it needs checking. Keep that meaning everywhere on the
  page, and never dash a line for looks.
- It passes beside text, never behind it. Below 760px it becomes a straight line down the left edge.

## Components

React, built with Vite, with plain CSS in `src/style.css`. No Tailwind or component library. The build writes the
text of both languages into the HTML (`prerender.mjs`), so it can be read without JavaScript.

| Component | Notes |
| --- | --- |
| Primary button | `--ink` pill, `--night-ink` text, 48px tall. On charcoal: `--brass` pill, `--ink` text |
| Secondary button | `--paper-raised` pill, `--rule-strong` border. On charcoal: clear, `--night-muted` border |
| Card | `--paper-raised`, 1px `--rule`, 24px corners, no shadow. On charcoal: `--night-raised`, `--night-rule` |
| Record tile | 72px, 18px corners, one record shape, its name beneath |
| Source chip | Pill with file name and row in Geist Mono. Goes with every example answer |
| Answer card | Question, answer, source chips. Real text, not a screenshot |
| Money trail | Inline SVG using the demo case's accounts, with a text list of the same steps for screen readers |
| Icons | Phosphor (`@phosphor-icons/core`), as in the app |
| Logo | Copy `ui/src/logo.svg` for charcoal and `ui/src/badge.svg` for sand and the browser tab |

## Motion

- **One big moment:** when section 4 comes into view, the trail draws one payment at a time with a dot travelling along
  each, two seconds in all. It plays once, with a **Play again** button.
- Everything else is quiet: blocks rise 12px and fade in over 400ms with `cubic-bezier(0.2, 0.8, 0.2, 1)`. Hero tiles
  and headline do not loop or blur.
- With `prefers-reduced-motion: reduce`, everything is shown finished and still.
- All content is visible without JavaScript.

## Imagery

No painted landscapes, stock photos, hooded hackers, handcuffs, padlocks or glowing code. The pictures are the product:
the trail, the graph and answers with their sources, drawn from the demo cases. The footer's scene is the trail itself
crossing the wordmark.

## Before publishing

- Text contrast is at least 4.5:1, and 3:1 for button borders and record shapes.
- Everything works by keyboard, with a visible 2px focus ring: `--ink` on sand, `--brass` on charcoal.
- The page works at 360px wide in both languages, with no sideways scrolling.
- No trackers, cookies or requests to other sites. A page that promises "sends nothing out" must keep to it.
- Every number on the page still matches `docs/MODEL.md`.

## Layout update: after onecliq-eta.vercel.app

This section replaces the page order, hero and footer described above. Colors, language and content rules still apply.

Header that is bare at the top and becomes a floating pill on scroll, with a scroll bar above it · tilted icon tiles around the hero · dot-matrix numbers (Doto) on a near-black section · a moving strip of file types · three view cards with small previews ·
the money trail in a rounded charcoal panel · numbered steps · feature cards · questions · closing · footer with a
"casedesk" wordmark over the landscape.

The landscape is drawn in `src/Landscape.jsx` in earth tones. Icon tiles bob gently and the file strip moves; both
stop with `prefers-reduced-motion`, and the strip also pauses on hover.

## Color update: OneCLIQ palette

The page now uses off-white paper, black ink, a soft blue wash, a blue-sky landscape and near-black panels with a violet
glow. This replaces "Sand & Charcoal" and the tables under Color, for the page only. The app keeps sand and charcoal.
The current values are in `:root` in `src/style.css`. Record colors and shapes are unchanged.

## Accent

No purple. The accent on dark panels is a light ember orange (`--spark`), which replaces the violet named above.

## Name and logo

The page calls the product **Vazhi** (வழி, "way" or "path"), and this replaces "Case Desk" above. The logo is
`src/badge.svg`: a trail shaped like a V, from a dot to an ember diamond. The app itself is still named Case Desk.
