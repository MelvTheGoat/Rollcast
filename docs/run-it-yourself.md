# Run it yourself

The website needs no setup. This page is for people who want Rollcast in their own scripts, on their own server, or as a tool for an AI assistant. In all these cases your loan files stay on your machines.

You need [uv](https://docs.astral.sh/uv/) for the first, second and fourth part, and Docker for the third.

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast
uv sync --no-default-groups
```

## 1. Commands

| Command | What it does |
|---|---|
| `rollcast check book.csv` | Says what was found in the file and what is wrong |
| `rollcast forecast book.csv` | Cash, defaults and losses for each month |
| `rollcast provision book.csv` | The money to set aside |
| `rollcast backtest book.csv` | Hides the last three months, forecasts them and compares |
| `rollcast explain book.csv` | Says why the forecast changed since the last month |
| `rollcast report book.csv --out report.html` | A page to print |

Put `uv run` in front, for example `uv run rollcast check book.csv`. Add `--json` to get the numbers in a form for other programs, and `--help` to see all options.

`explain` compares the last two months in one file. If each month is its own file, give the older one with `--before old.csv`.

### Train a model of your own

If you have a year of monthly snapshots or more, Rollcast can train a model on your loans. It needs one more library, about 140 MB with what it brings:

```bash
uv sync --no-default-groups --extra fit
uv run rollcast fit book.csv --out own.json
uv run rollcast forecast book.csv --model own.json
```

Training starts from the built-in model and learns what is different about your loans. Then the last months are hidden, and both models forecast them. Your own model is saved only if it was better by more than luck. If it was not, nothing is lost: the usual forecast already learns from your loans.

It takes about a minute and a half for 50,000 loans with 24 months on a computer with four cores. Small books rarely gain from it. `--model` works with all commands above, but not on the website. [Decision 21](decisions/0021-own-model.md) says more.

### Exit codes

The exit code tells a script what happened:

| Code | Meaning |
|---|---|
| 0 | Done |
| 2 | The command, the settings or the column choices are wrong |
| 3 | The file cannot be read |
| 4 | The file has a problem that must be fixed first |
| 5 | There is not enough history |

To run it each month on your own server, add a line to its scheduler. This one is for cron and runs at 6:00 on the second day of each month:

```
0 6 2 * * cd /opt/Rollcast && uv run rollcast report /data/book.csv --out /data/report.html
```

## 2. The local API

This starts a small web API that only this computer can reach:

```bash
uv run rollcast serve
```

Send the loan file as the body:

```bash
curl --data-binary @book.csv "http://127.0.0.1:8765/forecast?name=book.csv"
```

The paths are `/check`, `/forecast`, `/provision`, `/backtest` and `/report`. Open `http://127.0.0.1:8765/` to see the options. An error has a short code, such as `must_fix`, and a sentence that says what to do.

- It keeps no file and writes no loan data in its log.
- A web page in a browser cannot use it.
- Files can be up to 500 MB.

To let other computers in, you must set a password. Without one it refuses to start:

```bash
ROLLCAST_TOKEN="a long random text" uv run rollcast serve --host 0.0.0.0
curl -H "Authorization: Bearer a long random text" --data-binary @book.csv "http://server:8765/forecast?name=book.csv"
```

The API does not encrypt what is sent. On a company network, put it behind a web server that does.

## 3. Docker

```bash
docker build -t rollcast .
docker run --rm -p 8765:8765 -e ROLLCAST_TOKEN="a long random text" rollcast
```

Any other command works too. This one can read one folder, change nothing and use no network:

```bash
docker run --rm --network none --read-only -v /path/to/loans:/data:ro rollcast forecast book.csv
```

We do not run a public copy of the API. [Decision 16](decisions/0016-local-api-without-packages.md) says why.

## 4. A tool for an AI assistant

Rollcast can be a local [MCP server](glossary.md#mcp-server). Any MCP client that starts local servers can use it. Add this to the settings of the client, with your own paths:

```json
{
  "mcpServers": {
    "rollcast": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/Rollcast", "rollcast", "mcp", "--folder", "/path/to/loans"]
    }
  }
}
```

The assistant gets four tools: list the files, check a file, make a forecast, and explain a change.

**What the assistant sees.** Rollcast itself sends nothing over the internet. But what a tool answers goes to the assistant, and many assistants run on the servers of a company. So:

- The tools read only loan files in the folder you name. Links that lead out of the folder are refused.
- They give totals, column names and warnings. They do not give single loans.
- With `--show-loans` there is one more tool that lists late loans with their IDs. Leave it out if the IDs or balances must not leave your company.
- The assistant may have other tools that can read files. Rollcast cannot control those.
