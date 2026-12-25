# Data and licences

| Data | Source | Terms |
|---|---|---|
| `data/CRP_dataset_open.csv` (used to train the model) | TREATS community TB survey, open dataset, LSHTM Data Compass, doi:10.17037/DATA.00005150 | CC BY 4.0. Attribution required: cite the dataset and its paper (Lancet Global Health 2023, point-of-care CRP for TB screening, TREATS). The open file was processed by its authors to broaden participant demographics. |

The software is MIT-licensed. The trained model in `model/` is derived from the CC BY 4.0 data above, so keep this attribution when you redistribute it.
This is not legal advice; check the original terms before commercial use.

## Knowledge base of the assistant (`knowledge/docs/`)
163 documents (about 5 MB; plain CC BY papers from Europe PMC and CDC pages), all downloaded by `scripts/fetch_knowledge.py` from the sources listed in `knowledge/sources.json`. Each file starts with a header giving its title, source URL, licence, DOI and retrieval date.

| Source | Count | Terms |
|---|---|---|
| Europe PMC open-access full texts | 28 | **CC BY** only (the script rejects NC / ND licences). Attribution is in each file header and is shown next to every citation in the assistant. |
| CDC TB pages (cdc.gov/tb) | 6 | US government work, public domain. |
| WHO guideline PDFs | 0 shipped | CC BY-NC-SA 3.0 IGO. Not included. `python scripts/fetch_knowledge.py --who` downloads them for your own non-commercial use; they stay out of git (`data/kb/`). |

The assistant quotes short passages with their source and licence. If you add your own documents (`/api/assistant/kb/ingest`), their licence is yours to check.

