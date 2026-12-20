# Use or Lose · Android splash screen

**Issue [#103](https://github.com/joshua-guthrie/use-or-lose/issues/103) · Design proposal; not approved for implementation.**

**Recommendation: 01 — Centered mark.** It gives the app name and existing logo equal prominence, keeps the disclosure in a predictable place, and is the easiest layout to adapt to large text. All eight options use the same copy and behavior; the choice is about layout, not how the app starts.

## Copy on every candidate

| Element | On-screen text |
| --- | --- |
| App name | **Use or Lose** |
| Tagline | An Interactive Federal Leave Calendar |
| Author | Joshua Guthrie |
| Version | Version 0.1.0 in the mockups; show the installed app's version in production |
| Website | **https://useorloseapp.com** (shown in full), linking to `https://useorloseapp.com/` |
| Disclaimer | This project is not associated with or endorsed by the U.S. federal government. |
| Dismiss button | **OK** |

**OK** dismisses an informational screen. It is not consent, acceptance of terms, or an acknowledgment that needs to be saved. Keep the splash offline; open the website in the default browser only when the user taps the link.

## Layout options

Each sheet shows two candidates, each in a light and dark portrait phone frame. View the full-size image for the footer text.

| Candidate | Composition and logo treatment | Preview |
| --- | --- | --- |
| **01 · Centered mark** | Center the standalone Flip-Flop Friday mark in a tinted circle. Set the live title and two-line tagline underneath. Leave the rest of the background plain. | ![01–02](splash-01-02.png) |
| **02 · Left masthead** | Start the logo, title, tagline and supporting copy on a common left edge. A short blue rule and open space give the lockup a clear end without boxing it in. | ![01–02](splash-01-02.png) |
| **03 · Brand ticket** | Use the existing horizontal logo lockup on its original sand panel. The logo already includes the name; don't repeat it visually. Center the tagline outside the panel. | ![03–04](splash-03-04.png) |
| **04 · Welcome card** | Set the standalone mark, title and tagline inside one outlined, softly tinted card. Keep the metadata, link and OK outside it. | ![03–04](splash-03-04.png) |
| **05 · Two-tone cover** | Use a tinted top field, with a square logo tile just above its lower edge. Group the title and tagline just below that edge on the plain field. | ![05–06](splash-05-06.png) |
| **06 · Calendar window** | Put a decorative grid in a wide inset panel and highlight one of its cells. Layer the existing mark in a small outlined tile on the right. Place the live title and tagline below, aligned to the panel edge. | ![05–06](splash-05-06.png) |
| **07 · Title first** | Set the name large at left, with the standalone mark beside it rather than above it. Place the tagline underneath; a vertical blue rail anchors the grouping. Stack the mark above the name when the row cannot fit. | ![07–08](splash-07-08.png) |
| **08 · Calendar page** | Echo a bound calendar with a full-width upper sheet, two binder tabs and a ruled footer edge. Center the standalone mark and live text on the upper sheet. The lower sheet holds the metadata, link and OK. | ![07–08](splash-07-08.png) |

Reuse the [standalone calendar-and-flip-flops mark](../logo/useorlose-icon.svg) or, for 03 only, the [horizontal lockup](../logo/useorlose-logo.svg). Preserve the original shape, colors and white keyline in both themes. The lockup's sand (`#FFF3DC`) is part of the logo, not a new app surface color. Do not add an agency seal, flag or other suggestion of official status. Decorative artwork is silent for screen readers; announce the app name once, including in 03 where it is only visible in the artwork.

## Theme, type and spacing

Follow the same fixed light/dark theme selection as the rest of Android. Match the shipped [Material palette](../../android/app/src/main/java/com/westmouthbay/useorlose/ui/theme/Theme.kt); do not use wallpaper-derived colors. Keep the status and navigation bars legible against their actual backdrop.

| Material role | Light | Dark | Use |
| --- | --- | --- | --- |
| `surface` | `#FFFFFF` | `#0E1524` | Main background |
| `onSurface` | `#0B1B33` | `#E6ECF5` | Name and main copy |
| `onSurfaceVariant` | `#46536B` | `#A9B6CC` | Author, version and disclaimer on neutral surfaces |
| `primary` | `#1F4FA8` | `#A8C3F0` | Link, OK fill and small accents |
| `onPrimary` | `#FFFFFF` | `#0B1B33` | OK label |
| `primaryContainer` | `#EAF1FB` | `#1D3A66` | Blue-tinted fields and highlight |
| `onPrimaryContainer` | `#0B1B33` | `#EAF1FB` | Text on blue-tinted fields |
| `surfaceContainerLow` | `#F4F7FC` | `#141D2F` | Neutral panels |
| `outline` | `#C5D2E6` | `#39455E` | Decorative rules and panel edges only |

- Keep the Android system family used by Material (typically Roboto). The PNGs use Noto Sans as a preview substitute. Use `headlineLarge` (32 sp) with medium weight for the name; 07 uses `displaySmall` (36 sp). Use `bodyLarge` (16 sp) for the tagline and link, `bodyMedium` (14 sp) for the author and disclaimer, and `bodySmall` (12 sp) for the version. Use the regular Material filled button with a `labelLarge` (14 sp) label. The logo artwork retains its existing wordmark.
- Use 24 dp horizontal gutters and center most content in a column. Keep the disclaimer near the website and above the bottom **OK** button. Give the link and button at least 48 dp touch targets and underline the link. Respect system insets. The mockups use a 360 × 800 design viewport, not fixed pixel positions for implementation.
- Let text wrap and scale. On narrow or short screens, reduce decorative space first and let the body scroll above the pinned button. If 03's lockup becomes too small to read at the selected text size, use the standalone mark and live title instead. Read in order: name, tagline, author, version, website, disclaimer, OK.

## Launch and handoff

1. Leave Android's system launch screen in charge of the first frame. Show this informational screen once on a fresh launch, as app content, not as a second blocking load step. Do not repeat it on rotation, a normal resume, or a return from the browser. Start the existing startup work immediately; the splash neither reads nor writes leave data.
2. **OK** or Back dismisses immediately. Otherwise dismiss after **3 seconds** of foreground display at default settings. This is a proposed timing for a brief welcome, not a universal industry standard. Start the timer when content is visible; pause while backgrounded, and honor Android's recommended accessibility timeout for text and controls. With touch exploration enabled, or if the content must scroll to be read, leave dismissal to the user. A successful website handoff cancels the timer and skips the splash on return.
3. No entrance animation. Use a short exit fade (about 120 ms) with no slide, zoom, progress bar or countdown. Skip the fade when animations are disabled. Do not fade through a blank or opposite-theme frame.
4. Reveal the app's existing startup destination: **Calendar** for a ready store, **Welcome** for first setup, or the existing recovery/error screen when necessary. If initialization is still running, reveal the existing loading state rather than holding the splash longer. The destination receives focus; Back does not reopen the splash. This proposal does not change any startup or recovery decision.

Before implementation, the owner chooses one candidate and confirms the timing. Then check fresh launch, resume and rotation; immediate and timed dismissal; screen-reader and large-text behavior; the website link and return path; and all existing startup destinations in both themes.
