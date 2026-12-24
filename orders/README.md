# Orders

Every factory order has one folder here: `<YYYY-MM-DD>--<name>/`. The folder holds
the exact files sent, or prepared to be sent, to the factory. Editable boards stay in `panels/`, and artwork
and generators stay in `artwork-resources/`.

| Folder | Status | Contents |
| --- | --- | --- |
| [2026-12-24--zudo-long-cat](2026-12-24--zudo-long-cat/README.md) | Prepared, not ordered | Seven two-sided black ENIG 3U 6HP art panels |
| [2026-10-10--four-art-series](2026-10-10--four-art-series/README.md) | Completed, reported by the owner | Spider Nest, Coral Vault, Fault Line and Kumiko Void wide |
| [2026-04-16--alumi-blanks](2026-04-16--alumi-blanks/README.md) | Snapshot of files for an order | Eleven plain 3U aluminum blanks, 1HP to 16HP |

Strip Mine was ordered before this layout existed. Its files stay in its own project.

## Rules

- The date is the reported order date. The aluminum folder uses its commit date,
  because no order date was recorded. A prepared order uses its preparation date
  and keeps that folder name afterwards.
- `README.md` states the status, the settings and what is not known.
- New orders keep factory ZIPs in `gerbers/`, one per cart line, with `order.json`
  for settings, quantities and hashes, and `SHA256SUMS` for every other file.
- Once an order is placed, its fabrication files are frozen. A changed design or a
  repeat order gets a new folder.
- Record only what is known. A quote is not a receipt.
- Never put addresses, payment details or account names here.
- Generators must not write to a placed order.
- Do not commit a ZIP that only wraps other files in the folder.

Folders older than this layout keep their internal structure. The four-series order
was `order-packages/four-art-series/ordered/` before, and the aluminum files were
`jlcpcb-order-snapshots/2026-04-16--alumi-blanks/`.
