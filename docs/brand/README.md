# CaseFlow brand

| File | Use |
|---|---|
| `caseflow-wordmark-light.svg` | Logo on light backgrounds: header, login screen, documents, README |
| `caseflow-wordmark-dark.svg` | Logo on dark backgrounds |
| `caseflow-mark-light.svg` | Square mark on light backgrounds, where the wordmark does not fit |
| `caseflow-mark-dark.svg` | Square mark on dark backgrounds |
| `app-icons/` | Favicon, home-screen and app icons, made from the mark (see below) |

## Design

- **No sharp corners in the graphic:** the "C" is a circle with a round end, and the line, the arrowhead and its ends are round (round caps and joins).
- **Wordmark:** the "C" is a circle (radius 837.9 in the SVG's units), like the round "o" of the font. It reaches slightly above the capital "F", as round letters do, and runs into the line under the word, which ends in the arrow. "aseFlow" sits close to the "C", with the "a" just under its upper end, so the word reads as one; the arrow ends the same distance after the "w" as before.
- **Font:** "aseFlow" is set in [Nunito](https://github.com/googlefonts/nunito) ExtraBold (weight 800), with the font's kerning, at the cap height of the earlier wordmark. Nunito is licensed under the SIL Open Font License 1.1, so it may be used in a logo. The letters are outlines in the SVG, so the logo needs no font installed.
- **Square mark:** the "C" of the wordmark (same circle, stroke and round end). Instead of turning into the straight line under the word, the arc runs on past the bottom and curves up to the right, following the C's own curve, and ends in a filled arrowhead pointing along the curve (2.4 stroke widths wide, 1.3 long, corners rounded by 0.2 stroke widths). The mark therefore stays within the C's outline and leaves the lower right corner free. The centre of the circle is the centre of the square, in every file here. The background is transparent.

## Colors

| Role | Light | Dark |
|---|---|---|
| Accent (arc, arrow) | `#2563EB` | `#60A5FA` |
| Text | `#0F172A` | `#F1F5F9` |

## Icons

| File | Size | What it is |
|---|---|---|
| `app-icons/favicon.svg` | any | Browser tab. A bolder stroke and a small margin, so it reads at 16 px; switches to the light blue when the browser UI is dark |
| `app-icons/favicon.ico` | 16, 32, 48 | Fallback for browsers without SVG favicons (same drawing) |
| `app-icons/apple-touch-icon.png` | 180 | iPhone/iPad home screen: blue mark on white, full bleed (iOS rounds the corners). The C reaches 62 % of the way from the centre to the edge |
| `app-icons/icon-192.png`, `app-icons/icon-512.png` | 192, 512 | Web app manifest (Android, desktop install), same drawing as the home-screen icon. All of the mark stays inside the safe zone of maskable icons (a circle of 40 % of the side around the centre), so the 512 file is also listed as `maskable` |
| `app-icons/site.webmanifest` | | Manifest with the icons, name and theme color |

In the web app, copy `app-icons/` to where the app serves its static files and add to `<head>`, with the paths adjusted:

```html
<link rel="icon" href="/app-icons/favicon.ico" sizes="48x48">
<link rel="icon" href="/app-icons/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/app-icons/apple-touch-icon.png">
<link rel="manifest" href="/app-icons/site.webmanifest">
<meta name="theme-color" content="#2563EB">
```

Keep the folder name: a folder called `icons` is ignored by the repository's `.gitignore` (the macOS rule `Icon?`, which matches `icons` since git ignores case here).

`start_url` and `display` in the manifest are a proposal for an installable app; adjust them to how the app is served. Icon paths in the manifest are relative to the manifest file.

The mark uses the circle, stroke width and round end of the wordmark's "C", so a change to the wordmark should be carried over to the mark and the icons together.
