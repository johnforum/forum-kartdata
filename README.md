# forum-kartdata

Öppna kartdata som Fältstöd läser via appens server.

- **NMD2023 trädslag** (Naturvårdsverket, CC0): release `nmd2023-v1-2`, en Cloud Optimized GeoTIFF per trädslag (% krontäckning, 10 m, SWEREF 99 TM). Byggs av arbetsflödet *NMD trädslag till COG*.

## Kopia hos Cloudflare (Workern faltstod-nmd)

GitHub spärrar ibland appens server (Cloudflare delar utgående adresser med många andra), så appen läser NMD från en egen kopia hos Cloudflare:
arbetsflödet *NMD till Cloudflare* delar releasens filer i bitar om 2 MiB (ca 4 900 filer, gratisgränsen är 20 000 à 25 MiB) och laddar upp dem som statiska filer i Workern `faltstod-nmd` (mappen `cloudflare/`). Appens Worker når den via en service binding. Kräver repo-hemligheterna `CLOUDFLARE_API_TOKEN` och `CLOUDFLARE_ACCOUNT_ID`. Kör arbetsflödet igen om releasen ändras.
