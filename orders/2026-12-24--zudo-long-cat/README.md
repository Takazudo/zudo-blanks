# Zudo Long Cat order

**Status: prepared, not ordered.** Seven cart lines for JLCPCB, one per design.

- `gerbers/`: one ZIP per cart line. Upload these as they are.
- `previews/`: front and back of each board, drawn from the same Gerber files.
- `order.json`: settings, quantities and hashes.
- `MOYA_PROMPT.md`: a self-contained prompt for the assistant that places the order.
- `SHA256SUMS`: checksums. Run `sha256sum -c SHA256SUMS` in this folder.

## Settings, the same for every line

| Setting | Value |
| --- | --- |
| Material | FR-4, 2 layers, 1.6 mm, 1 oz outer copper |
| Size | 30 x 128.5 mm, single PCB, one design per ZIP |
| Colour | Black solder mask, white silkscreen |
| Finish | ENIG, 1U" gold |
| Mark on PCB | Remove Mark, because both faces are artwork |
| Confirm Production file | Yes |
| PCB remark | No added marks or copper thieving, mask openings unchanged; text in `order.json` |
| Assembly, stencil | None |

**Quantity: 25 of each is a proposal**, taken from the previous order. The owner
confirms it when starting the order. Shipping and payment are also the owner's choice.

Each ZIP holds seven files: copper and solder mask for both faces, front silkscreen,
outline and the non-plated drill file. There is no rear silkscreen, paste or plated
drill file because the boards have none.

JLCPCB charges extra when the gold on both faces adds up to more than 30% of the
board. That applies to God (about 53%) and Crystal (about 39%).

## Checks

KiCad DRC and the independent Gerber checks pass for these exact ZIPs. See
`artwork-resources/zudo-long-cat/validation/verification.json`. Supplier acceptance,
sample inspection and a physical fit test are still open. No sample of this series
has been made yet, so a small first quantity is the lower-risk option.

## After ordering

Change the status here, in `order.json` and in `orders/README.md`. Record the order
date, the final quantities and the quote, then refresh `SHA256SUMS`. If the ZIPs are regenerated
before ordering, update the links and hashes in `MOYA_PROMPT.md` too. From then on
`make_order.py` refuses to overwrite the folder.
