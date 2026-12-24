# Zudo Long Cat: Uneri

One reversible 3U 6HP blank panel. Either face can be mounted outward.

| Face | Approved artwork | Content |
| --- | --- | --- |
| Front | 03B | Double traces follow the wave of the body, with dots and small stars. |
| Back | 03B-03 | Seven woven strands crossing at the side edges. |

## Files

- `zudo-long-cat-uneri.kicad_pcb`: native board. Generated; do not edit artwork by hand.
- `zudo-long-cat-uneri.kicad_pro`: project rules. Every DRC check is an error.
- `fp-lib-table`: resolves the series slot footprint from `artwork-resources/zudo-long-cat/footprints`.

## Mechanical data

- Outline 30.0 x 128.5 mm, 1.6 mm FR-4, two copper layers.
- Two non-plated rail slots, 10.28 x 3.2 mm overall, centred at (10.16, 3.0) and (19.84, 125.5) mm from the front top left. No other holes or vias.
- In the rear view the slot centres are (19.84, 3.0) and (10.16, 125.5) mm.

## Finish

- Black solder mask on both sides, ENIG, white silkscreen on the front only.
- Both faces have a gold outline around each slot and a gold border along the top and bottom edges.
- Gold is a solder mask opening over copper on the same face. Black circles inside gold rings are solder mask, not holes.
- The back artwork is stored reflected left to right once, as KiCad and Gerber expect.

## Regeneration and evidence

See [the series documentation](../../artwork-resources/zudo-long-cat/README.md) for the generator, manufacturing policy, recorded adaptations, comparison sheets and verified Gerber packages. Supplier acceptance, sample inspection and physical fit are still open.
