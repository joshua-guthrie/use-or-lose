# Use or Lose artwork

The **Flip-Flop Friday** mark, redrawn from [candidate 09](../logo-candidates/candidate-09.svg), pairs a bound calendar with two beach sandals stepping off its lower-right edge. The full-size mark uses five date squares in a 3+2 arrangement: the pair takes the place of the last date. The sandals have opposite insteps and toe-post offsets, with slightly different angles and matching navy straps.

| Color | Value | Use |
| --- | --- | --- |
| Navy | `#252C53` | Calendar, date squares, sole outlines, straps, wordmark |
| White | `#FFFFFF` | Calendar page and the keylines that separate the silhouettes |
| Coral | `#DC5C65` | Left sandal |
| Golden yellow | `#FFCC66` | Right sandal |
| Sand | `#FFF3DC` | Horizontal lockup and Android launcher background |

| File | Use |
| --- | --- |
| [`useorlose-icon.svg`](useorlose-icon.svg) | Square 128-unit icon master. Transparent outside the white keyline; works on light and dark backgrounds. |
| [`useorlose-icon-small.svg`](useorlose-icon-small.svg) | 16–24 px optical variant: pixel-aligned dates at 16 px, one fewer date square, wider straps and more color in the soles. |
| [`useorlose-logo.svg`](useorlose-logo.svg) | Horizontal lockup. The outlined Space Grotesk wordmark needs no installed fonts. The sand panel keeps the navy type readable in either theme. |
| [`../useorlose-logo.png`](../useorlose-logo.png) | 1080×360 RGBA lockup for the project README and desktop About dialog. |
| [`../useorlose-icon-source.png`](../useorlose-icon-source.png) | 1024×1024 RGBA export of the square master. |
| [`../use-or-lose-icon.ico`](../use-or-lose-icon.ico) | Windows, Qt and NSIS icon. PNG frames at 16, 24, 32, 48, 64, 128 and 256 px; 16 and 24 use the small master. |
| [`previews/icon-512.png`](previews/icon-512.png), [`previews/desktop-sizes.png`](previews/desktop-sizes.png) | Master at 512 px; shipped icon sizes at native scale on white and dark surfaces, with 4× detail for 16–32 px. |
| [`previews/launcher-circle.png`](previews/launcher-circle.png), [`previews/launcher-108.png`](previews/launcher-108.png), [`previews/launcher-48.png`](previews/launcher-48.png) | Coder-generated review renders emulating the Android adaptive icon (45% master on the sand background, circular mask at 432 px, flat at 108 and 48 px). Evidence for the image-agent visual pass, not build inputs. |

Export the PNGs with Inkscape. For the ICO, render each target size directly and pack those frames rather than downsampling the 256 px image. If the icon geometry changes, update the inlined copy in the lockup and the Android `ic_launcher_foreground.xml` VectorDrawable too. Android uses the square master at 45% scale, centered in a 108-unit viewport so the keyline fits inside the central 66-unit circle.
