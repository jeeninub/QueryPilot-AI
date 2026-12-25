# QueryPilot

[![CI](https://github.com/jeeninub/QueryPilot-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/jeeninub/QueryPilot-AI/actions/workflows/ci.yml)

Ask a SQL database a question in plain English. QueryPilot writes the query with Google Gemini, checks that it is safe, runs it read-only, and shows you the rows along with the SQL.

**Live demo: [querypilot-sujal.streamlit.app](https://querypilot-sujal.streamlit.app)** (a sleeping app takes up to a minute to wake)

![A question, its answer and the SQL that produced it](assets/screenshot.png)

- **Accuracy:** 49/50 on a standard question set and 24/25 on a harder one. [How that was measured, and its limits](#accuracy).
- **Safety:** every query is parsed and checked, then run on a read-only connection. [Details](#safety).
- **Databases:** MySQL and SQLite. A small t-shirt store is included, so no server is needed to try it.
- **Built with:** Python, LangChain, Gemini, ChromaDB, Hugging Face embeddings, sqlglot, SQLAlchemy, Streamlit.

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
    Q[Question] --> P[Prompt]
    S[Schema and stored values] --> P
    E[2 closest examples<br/>MiniLM + ChromaDB] --> P
    P --> G[Gemini]
    G --> C{SQL check}
    C -- safe --> D[(Read-only database)]
    C -- refused --> G
    D -- error --> G
    D --> R[Rows and SQL]
```

1. **Schema.** The prompt holds the tables, columns and keys. For text columns with 20 or fewer different values it also lists those values, so "extra small" can become `XS` and "Van Heusen" can become `Van Huesen`, which is how the data spells it.
2. **Examples.** The two worked examples closest in meaning to the question are added, using MiniLM embeddings in ChromaDB.
3. **Check.** The SQL is parsed and refused unless it is one `SELECT` over allowed tables.
4. **Retry.** If the check or the database rejects a query, the reason goes back to Gemini. It gets three attempts in total. If Gemini itself is busy, a second model is asked.
5. **Answer.** The answer you see is built from the returned rows. Gemini never states a number.

Where to look in the code:

| File | What it does |
|---|---|
| [main.py](main.py), [page_parts.py](page_parts.py) | The Streamlit page |
| [querypilot/pipeline.py](querypilot/pipeline.py) | The main loop: prompt, check, run, retry |
| [querypilot/sql_guard.py](querypilot/sql_guard.py) | Decides whether a query may run |
| [querypilot/database.py](querypilot/database.py) | Read-only access and the schema text |
| [querypilot/retrieval.py](querypilot/retrieval.py), [examples.py](querypilot/examples.py) | Finds the closest worked examples |
| [evals/](evals) | The 75 benchmark questions, scoring and results |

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

Your questions, the schema, and the listed column values are sent to the Gemini API. Query results are not. On Gemini's free tier, Google may use what you send to improve its products, so set `ALLOWED_TABLES` to keep sensitive tables out of the prompt.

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
- The whole schema goes into the prompt. That suits a few dozen tables, not hundreds.

## Credits

The two-table t-shirt store and the first prototype follow the AtliQ T-shirts example from the codebasics LangChain tutorial. The demo rows here are generated by [demo_data.py](querypilot/demo_data.py).

Built by Sujal Jain, B.Tech CSE, LNMIIT Jaipur.
