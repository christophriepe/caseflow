# CaseFlow brand

| File | Use |
|---|---|
| `caseflow-wordmark-light.svg` | Logo on light backgrounds: header, login screen, documents, README |
| `caseflow-wordmark-dark.svg` | Logo on dark backgrounds |
| `caseflow-mark-light.svg` | Square mark on light backgrounds, where the wordmark does not fit |
| `caseflow-mark-dark.svg` | Square mark on dark backgrounds |
| `app-icons/` | Favicon, home-screen and app icons, made from the mark (see below) |

The square mark is the "C" of the wordmark (same arc, stroke and arrowhead) with the line under the word shortened to a short arrow. The C is centred: the centre of its arc is the centre of the square, in every file here. The arrow reaches as far right as it reaches down, so it ends in the lower right corner. The background is transparent.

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
| `app-icons/apple-touch-icon.png` | 180 | iPhone/iPad home screen: blue mark on white, full bleed (iOS rounds the corners). The arrow ends at 80 % of the way from the centre to the edge |
| `app-icons/icon-192.png`, `app-icons/icon-512.png` | 192, 512 | Web app manifest (Android, desktop install), same drawing as the home-screen icon |
| `app-icons/icon-maskable-512.png` | 512 | Maskable icon for Android, which crops icons to its own shapes: the mark is smaller, so all of it stays inside the safe zone (a circle of 40 % of the side around the centre) |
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

The mark's path uses the arc, stroke width and arrowhead of the wordmark's path, so a change to the wordmark should be carried over to the mark and the icons together.
