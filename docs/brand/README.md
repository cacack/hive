# Brand marks

One mark for hive and one for each role and App, built or planned. Every
mark is the same hexagonal cell with one change inside it, so a role is
recognizable on its own and as part of the hive.

| Mark | File | Used by | Glyph |
|---|---|---|---|
| <img src="hive.svg" width="40" alt=""> | [hive.svg](hive.svg) | The project | Half hollow, half solid: think reads, act writes |
| <img src="planner.svg" width="40" alt=""> | [planner.svg](planner.svg) | Planner (no App yet) | Three lines of narrowing scope |
| <img src="builder.svg" width="40" alt=""> | [builder.svg](builder.svg) | `hive-builder` | A cell floor of three rhombi, the first one laid |
| <img src="inspector.svg" width="40" alt=""> | [inspector.svg](inspector.svg) | `hive-inspector` | A lens: it looks and touches nothing |
| <img src="judge.svg" width="40" alt=""> | [judge.svg](judge.svg) | `hive-judge` | A beam on a fulcrum: it weighs |
| <img src="steward.svg" width="40" alt=""> | [steward.svg](steward.svg) | `hive-steward` | A sealed cell, holed like a tag |
| <img src="product-owner.svg" width="40" alt=""> | [product-owner.svg](product-owner.svg) | Product owner (planned) | Two chevrons up: it ranks what is next |
| <img src="sentinel.svg" width="40" alt=""> | [sentinel.svg](sentinel.svg) | Sentinel (planned) | A bar across the entrance |
| <img src="explorer.svg" width="40" alt=""> | [explorer.svg](explorer.svg) | Explorer (planned) | A heading: the scout reports a direction |
| <img src="oracle.svg" width="40" alt=""> | [oracle.svg](oracle.svg) | Oracle (planned) | A plumb line: it tests against the goals |
| <img src="chronicler.svg" width="40" alt=""> | [chronicler.svg](chronicler.svg) | Chronicler (planned) | A bookmark in the run records |

## Color

| Name | Value | Used for |
|---|---|---|
| Ink | `#16181b` | Dark grounds and dark linework |
| Honey | `#f2a900` | hive itself, and the steward |
| Planner | `#2ebfb3` | Planner |
| Builder | `#f4845a` | Builder |
| Inspector | `#5fa4f5` | Inspector |
| Judge | `#f075a0` | Judge |
| Product owner | `#a58cf5` | Product owner |
| Sentinel | `#dd7fd6` | Sentinel |
| Explorer | `#bcd142` | Explorer |
| Wax | `#e3dfd3` | Oracle and Chronicler |

- **Caste sets the ground.** An acting role is ink linework on its color.
  A deciding role is its color on ink. The steward runs no AI and takes
  the acting form in honey.
- **No role is green or red,** so a color never reads as pass or fail.
- **The Oracle and the Chronicler share wax,** a neutral. Both only
  consult what is already written.

## Construction

- A 240-unit square canvas, filled edge to edge. GitHub rounds the corners.
- The cell is a pointy-top hexagon of radius 84 at the center.
- One stroke weight of 16 units, with square ends and sharp corners.
- Every edge lies at a multiple of 30°. No curves, gradients or shadows.
- Two colors per mark: the ground and the linework.
- One change inside the cell per role.

## Adding a role

1. Copy an existing SVG and keep the ground and the cell outline.
2. Draw one glyph inside the cell that follows the construction rules.
3. Pick a hue that is far from the others in the same caste and close to
   them in lightness.
4. Check it at 20px, which is the size beside a pull request event, and
   in grayscale beside the other marks.

## Exporting for GitHub

An App's logo is uploaded as an image on the App's settings page. Render
the PNGs with [librsvg](https://gitlab.gnome.org/GNOME/librsvg), from the
repository root:

```sh
mkdir -p docs/brand/png
for f in docs/brand/*.svg; do
  rsvg-convert -w 512 -h 512 "$f" -o "docs/brand/png/$(basename "$f" .svg).png"
done
```

`docs/brand/png/` is ignored by git; the SVGs are the source.
