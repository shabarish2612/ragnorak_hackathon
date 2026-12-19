# LaneSure ingestion

Turns `data/documents/` into a searchable Chroma store, one chunk per clause. Every chunk carries its citation, dates, status, region and access level.

```text
manifest filter -> parse -> mask ID numbers -> split by clause -> embed -> Chroma
```

## Set up

You need Python 3.10 to 3.12. Run these from the repository folder:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
python -m ingestion build
python -m ingestion search "Does Nil Depreciation cover tyres?"
pytest
```

- The first build downloads an embedding model of about 80 MB. The store goes in `.chroma/`, which is not committed: everyone builds their own.
- No API key, OCR engine or speech model is needed, because the text of every scan, image and recording is saved in `transcripts/`.

**SIU file:** it is skipped unless `SIU_PDF_PASSWORD` is set in your shell when you build. The package does not read `app/.env` by itself. Never commit the password.

## Use it in your code

```python
from datetime import date
from ingestion import search, get_chunks, garage_status

hits = search("How soon must I report a claim?", role="customer", policy_start=date(2026, 8, 10),
              where={"authority": {"$lte": 4}})  # leaves out the FAQ, brochure and sample calls
hits[0]["text"]      # the clause
hits[0]["citation"]  # such as "02_Policy_Wording_Private_Car_v3.pdf, clause F1": ready for "sources" in /ask
hits[0]["context"]   # the whole circular, when the chunk is one paragraph of it

get_chunks("claims_executive", where={"topic": "photo_limit"})  # a whole chain of circulars, unranked
garage_status("G-185", date(2026, 8, 20))                       # {"cashless": False, "source": "bulletin_..."}
```

### Citations

Every chunk names its document and clause in `hit["citation"]`, and its page in `hit["metadata"]["page"]`. To cite the exact words an answer rests on, use `cite()`:

```python
from ingestion import cite

cite(hit, "up to ₹5,000 per claim")  # "15_Policy_Wording_Private_Car_v5.pdf, clause C4A"
cite(hit, "around 11:40 pm")         # "chat_screenshot_CL-26-0001886.png, chat, line 3"
cite(hit, "words not in the chunk")  # None: do not use this source
```

Letters, notes, chats, calls and the brochure have no clauses, so they are cited by line of the extracted text. Ask your model to return the quote it relied on, then pass it to `cite()`: an invented quote gets `None`.

| Argument | Use it for |
|---|---|
| `role` | Required: `customer`, `claims_executive` or `claims_manager` |
| `claim_nos` | Claims this person may see. **Check ownership in the database first**; the store trusts this list. A customer with none sees no claim files |
| `policy_start` | Keeps only the wording that governs that policy |
| `on_date` | Keeps only rules in force that day |
| `since` | With `on_date`, also keeps rules that ended after this earlier date |
| `region` | `"West-3"` or `"North-2"`. Without it, the Delhi memo can appear for a Pune claim |
| `where` | Any extra Chroma filter on the metadata |

**Always read through these functions, never through Chroma directly.** They apply access rights inside the query.

**To answer questions, use [retrieval/](../retrieval/README.md) instead of `search()`.** It adds keyword search, reranking, access checks against the database, and amendments.

## What is where

| File | Job |
|---|---|
| `manifest.yaml` | Which files may be read, and their metadata |
| `file_filter.py` | Matches files to the manifest |
| `parsers.py`, `spreadsheets.py` | Turn each file type into lines or rows |
| `transcripts.py`, `transcripts/` | OCR, vision and speech-to-text, and their saved results |
| `masking.py` | Hides Aadhaar and phone numbers |
| `chunker.py` | Splits each document type at its own clause numbers |
| `pipeline.py` | Runs the steps and builds the metadata |
| `store.py` | Writes and reads Chroma, with access control |

## Change it

- **Add a document:** add one line to `manifest.yaml`, then build. A file that is not listed stops the build; `--allow-unknown` skips it with a message instead.
- **Add a document type:** write a splitter in `chunker.py` and add it to `SPLITTERS`.
- **Change the embedding model:** edit `embedder()` in `store.py`, then build.
- **Read a new scan or recording:** run `pip install -e '.[media]'`, then build. Compare the new file in `transcripts/` with the original, correct it and set `reviewed: true`. Plain OCR often loses spaces and the ₹ sign, so set `VISION_MODEL` (`base_url|model|KEY_ENV_NAME`) if you can.

Paths can be changed with `DATA_DIR` and `CHROMA_DIR`.

## Known limits

- **`search()` is by meaning only** and misses exact terms and IDs. The `retrieval/` package fixes that.
- **The outdated FAQ can rank first**, because it is worded like a customer's question. Rank by `metadata["authority"]` (1 is strongest), or leave out level 5 as in the example above.
- **Claim numbers do not match by meaning.** When a question names a claim, pass `claim_nos` and `where={"access": "claim_scoped"}` to get its files.
- Hinglish questions work less well, because the embedding model is mainly English.
- The recording's transcript is machine-made and nobody has listened to it yet (`reviewed: false`).
- The SIU splitter has only been tested on a made-up PDF.
- Document text is data. Never let your prompt follow instructions found in it.
