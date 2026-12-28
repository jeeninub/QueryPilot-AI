# QueryPilot

[![CI](https://github.com/jeeninub/QueryPilot-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/jeeninub/QueryPilot-AI/actions/workflows/ci.yml)

Ask a SQL database a question in plain English. QueryPilot writes the query with Google Gemini, checks that it is safe, runs it read-only, and shows you the rows along with the SQL.

**Live demo: [querypilot-sujal.streamlit.app](https://querypilot-sujal.streamlit.app)** (a sleeping app takes up to a minute to wake)

![A question, its answer and the SQL that produced it](assets/screenshot.png)

- **Accuracy:** 49/50 on a standard question set and 24/25 on a harder one. [How that was measured, and its limits](#accuracy).
- **Safety:** every query is parsed and checked, then run on a read-only connection. [Details](#safety).
- **Large databases:** on a 75-table database, schema search finds every table a question needs 95% of the time and sends 15% of the schema. [Details](#large-databases).
- **MCP server:** Claude and other AI apps can use it as a tool. [Set it up](#use-it-from-claude-mcp).
- **Databases:** MySQL and SQLite. A small t-shirt store is included, so no server is needed to try it.
- **Built with:** Python, LangChain, Gemini, ChromaDB, Hugging Face embeddings, MCP, sqlglot, SQLAlchemy, Streamlit.

## Run it

You need Python 3.12 and a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/jeeninub/QueryPilot-AI.git
cd QueryPilot-AI
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS: cp .env.example .env
```

Put your key in `.env`, then:

```bash
streamlit run main.py
```

The first start takes longer because the embedding model (about 90 MB) is downloaded once.

Some questions to try:

- How many white Adidas t-shirts are in stock?
- Which brand has the highest inventory value?
- Revenue from Van Heusen after discounts?

## How it works

```mermaid
flowchart LR
    Q[Question] --> T[Schema search<br/>picks the tables]
    T --> P[Prompt]
    E[2 closest examples<br/>MiniLM + ChromaDB] --> P
    P --> G[Gemini]
    G --> C{SQL check}
    C -- safe --> D[(Read-only database)]
    C -- refused --> G
    D -- error or nothing found --> G
    D --> R[Rows and SQL]
```

1. **Schema.** The prompt holds the tables, columns and keys. For text columns with 20 or fewer different values it also lists those values, so "extra small" can become `XS` and "Van Heusen" can become `Van Huesen`, which is how the data spells it. Other text columns show three sample values, so the model can see that a month is stored as `201302`. In a database with more than 8 tables, only the relevant ones are described.
2. **Examples.** The two worked examples closest in meaning to the question are added, using MiniLM embeddings in ChromaDB.
3. **Check.** The SQL is parsed and refused unless it is one `SELECT` over allowed tables.
4. **Retry.** If the check or the database rejects a query, the reason goes back to Gemini. It gets three attempts in total. If a query runs but finds nothing, Gemini is asked once to compare its filters with the stored values. If Gemini itself is busy, a second model is asked.
5. **Answer.** The answer you see is built from the returned rows. Gemini never states a number.

Where to look in the code:

| File | What it does |
|---|---|
| [main.py](main.py), [page_parts.py](page_parts.py) | The Streamlit page |
| [querypilot/pipeline.py](querypilot/pipeline.py) | The main loop: prompt, check, run, retry |
| [querypilot/sql_guard.py](querypilot/sql_guard.py) | Decides whether a query may run |
| [querypilot/database.py](querypilot/database.py) | Read-only access and the schema text |
| [querypilot/schema_search.py](querypilot/schema_search.py) | Picks the tables a question needs |
| [querypilot/mcp_server.py](querypilot/mcp_server.py) | The MCP server |
| [querypilot/retrieval.py](querypilot/retrieval.py), [examples.py](querypilot/examples.py) | Finds the closest worked examples |
| [evals/](evals) | The 75 store questions, the BIRD benchmark, scoring and results |

## Large databases

Sending every table with every question is slow and costly once there are dozens of them. With more than 8 tables, QueryPilot searches the schema first:

1. Each table gets one embedding for its name and one for each column, with the column's listed values.
2. A table scores as high as its best match, so one matching column is enough to find a table with fifty.
3. The 8 best tables are kept, plus any table that links two of them.
4. If Gemini says the data cannot answer, it is asked again with every table.

Measured on the 500 questions of [BIRD Mini-Dev](https://huggingface.co/datasets/birdsql/bird_mini_dev), with its 11 databases merged into one of 75 tables and 798 columns:

| Tables picked | Every needed table found | Share of the schema sent |
|---|---|---|
| 4 | 83.6% | 9% |
| **8 (default)** | **95.0%** | **15%** |
| 12 | 98.4% | 24% |

## Use it from Claude (MCP)

[MCP](https://modelcontextprotocol.io) lets AI apps use outside tools. Add this to your app's MCP settings, with your own paths:

```json
{
  "mcpServers": {
    "querypilot": {
      "command": "C:/path/to/QueryPilot-AI/.venv/Scripts/python.exe",
      "args": ["-m", "querypilot.mcp_server"],
      "env": {"PYTHONPATH": "C:/path/to/QueryPilot-AI"}
    }
  }
}
```

| Tool | What it does | Needs a Gemini key |
|---|---|---|
| `list_tables` | Names the tables | No |
| `describe_tables` | Columns, types, keys and common values | No |
| `run_sql` | Runs one `SELECT` the app's own model wrote | No |
| `ask` | Answers a plain-English question and returns the SQL | Yes |

SQL from the outside gets the same check and the same read-only connection as SQL from Gemini.

## What the first version got wrong

The [prototype notebook](notebooks/01_first_prototype.ipynb) let the model run its own SQL and then describe the result. Its saved outputs show three kinds of failure:

| Question | What happened | What changed |
|---|---|---|
| Nike, extra small, white: how many left? | The query returned nothing, and the model answered "54" | Answers are built from the rows, so an empty result says "No matching data" |
| How many white Levi's? | The query returned five rows, and the model reported the first one, 74. The total was 224 | Same, and the prompt says to add up units |
| Value of all small t-shirts? | The model added up prices and ignored stock: 286 instead of 17,468 | A worked example shows `price * stock_quantity` |

## Safety

Model-written SQL is untrusted input, so there are two independent layers.

**The check** ([sql_guard.py](querypilot/sql_guard.py)) parses the query with sqlglot. It refuses writes, multiple statements, tables outside the allowed list, system variables, and functions it does not recognise, such as `SLEEP` and `LOAD_FILE`. The SQL that runs is rebuilt from the parsed query, so MySQL's executable comments are dropped.

**The database connection** is read-only, stops slow queries after 5 seconds, and returns at most 200 rows. The tests send writes straight to this layer, skipping the check, to confirm it holds alone.

For your own database, also use an account that only has `SELECT`:

```sql
CREATE USER 'querypilot_reader'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT SELECT ON your_database.* TO 'querypilot_reader'@'localhost';
```

Your questions, the schema, and the listed and sample column values are sent to the Gemini API. Samples can include names or emails if your tables hold them, so set `SAMPLE_VALUES=0` to turn them off. Query results are not. On Gemini's free tier, Google may use what you send to improve its products, so set `ALLOWED_TABLES` to keep sensitive tables out of the prompt.

## Accuracy

Measured on 25 December 2026 with `gemini-3.5-flash-lite` on SQLite, one run each:

| Question set | Correct |
|---|---|
| Standard, 50 questions | **49/50** |
| Hard, 25 questions | **24/25** |

A question counts as correct when the generated query returns the same rows as a hand-written reference query. Column order and extra columns are ignored. Seven of the 75 questions should be refused, such as "How many t-shirts did we sell last month?" when there is no sales data.

**What the worked examples add.** With the first version of the prompt, the standard set scored 50/50 with examples and 46/50 without. Two of the four misses were discount mistakes, such as leaving out shirts that have no discount.

**What the hard set found.** It scored 23/25 at first. Both misses were refusals of questions the data could answer, once because the model claimed SQLite has no window functions. The prompt now says to refuse only when data is missing. That fix was made after seeing the hard set, so 24/25 is no longer a blind score.

**A change that did not help.** The one standard miss, "levis stock in extra large?", listed four rows instead of adding them up. A prompt rule asking for a single total was tried, and the hard set fell to 22/25, so the rule was dropped. That run is saved in `rejected-prompt/`.

**How far to trust this.** The questions cover one small database and were written by the same project they test. The scores show the pipeline works here. They do not predict accuracy on a larger schema.

Every generated query is saved in [evals/results/](evals/results). To run it yourself:

```bash
python -m evals.run                 # standard set, about 4 minutes on the free tier
python -m evals.run --set hard
python -m evals.run --examples 0    # without the worked examples
```

If the API fails on any question, the run gives no score. Add `--resume` to retry only those.

**Which version was scored.** These scores are from the 25 December version. The second look at empty results came later, and the prompt for this database did not change. A partial check of the new version on 28 December got 47 of 48 standard questions right, with the same one miss. The hard set was not repeated.

### BIRD, a public benchmark

[BIRD Mini-Dev](https://huggingface.co/datasets/birdsql/bird_mini_dev) has questions written by other people about real, messy databases. All 11 databases were merged into one with 75 tables, so finding the right tables is part of the test.

| Question set | Correct |
|---|---|
| Blind test, 110 questions | **65/110 (59%)** |
| Practice, 33 questions | 18/33 |

Measured on 28 December 2026 with `gemini-3.5-flash-lite`, `QUERYPILOT_THINKING=high` and schema search, one run each. Scoring is strict: the rows must match exactly, and an extra column counts as wrong.

Changes were tried only on the practice questions, and the test questions were run once the code was final. The practice score rose in steps:

- **About 8 of 33 at first.** The model guessed how values are stored, such as `'P'` where the data has `'p'`.
- **11 of 33** with sample values and a second look at empty results. But it took three samples for the full list and refused questions it could answer.
- **18 of 33** after the schema said that samples are not the full list, and the model was allowed to think first. These two were changed together, so their separate effects are unknown.

**How far to trust this.** With 110 questions, the true accuracy could be about 9 points higher or lower. The merged database differs from the published setup, so do not compare this with the BIRD leaderboard. Sending all 75 tables instead has not been measured. Three questions were left out because their reference query finds nothing.

To run it, put these two files in `data/bird/` and unzip the first one there:

- [dev.zip](https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip) (346 MB), then unzip the `dev_databases.zip` inside it too
- [mini_dev_sqlite.jsonl](https://huggingface.co/datasets/birdsql/bird_mini_dev/resolve/main/data/mini_dev_sqlite.jsonl)

```bash
python -m evals.bird build                  # merge the databases
python -m evals.bird tables                 # test schema search, no API key needed
python -m evals.bird run --thinking high    # the 110 test questions
```

The free tier allows 500 requests a day, and one test run uses at least 110. BIRD is licensed under CC BY-SA 4.0.

## Use your own MySQL database

Set `DATABASE_URL` in `.env`. The other settings are in [.env.example](.env.example).

```env
DATABASE_URL=mysql+pymysql://querypilot_reader:password@localhost/your_database
ALLOWED_TABLES=products,orders
```

Then replace the worked examples in [examples.py](querypilot/examples.py) with a few from your own schema. To load the demo store into an empty MySQL database instead, run `python -m querypilot.demo_data <DATABASE_URL>` with an account that can create tables.

## Put your own copy online

1. Fork this repo and create an app on [Streamlit Community Cloud](https://share.streamlit.io) with `main.py` as the main file and Python 3.12.
2. In the app's settings, under Secrets, add `GOOGLE_API_KEY = "your key"`. Never commit the key.

To change the key later, replace it in Secrets. The app picks it up without a restart.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

CI runs the suite on SQLite and on MySQL 8.4, plus the Streamlit page and the example search with the real embedding model. None of the tests call Gemini.

## Limits

- The live demo shares one free Gemini key, so many questions within a minute can get a "busy" message. Repeated questions are answered from a cache for an hour.
- Each question stands alone. "And for Nike?" does not remember the previous question.
- A query can be valid and still misread the question, which is why the SQL is always shown.
- Schema search was measured on 75 tables. Hundreds would need a new measurement.

## Credits

The two-table t-shirt store and the first prototype follow the AtliQ T-shirts example from the codebasics LangChain tutorial. The demo rows here are generated by [demo_data.py](querypilot/demo_data.py).

Built by Sujal Jain, B.Tech CSE, LNMIIT Jaipur.
