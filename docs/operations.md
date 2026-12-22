# Operations

How the project is run, what it costs and which keys it needs.

## Monthly cost

| Item | Plan | Cost each month |
|---|---|---|
| Code, checks and scheduled jobs | GitHub, public repo, standard machines | 0 |
| Large files | GitHub releases | 0 |
| Website | Cloudflare Pages, free plan | 0 |
| Data | SEC, SBA, BLS, Federal Reserve | 0 |
| **Total** | | **0** |

None of these plans needs a payment card.

## Keys

Keys live in GitHub under Settings, Secrets and variables, Actions. They are never written in the repo.

| Secret name | What it is for | Needed from |
|---|---|---|
| `SEC_CONTACT_EMAIL` | The SEC asks for a contact email in each request | Car loan data |
| `BLS_API_KEY` | Unemployment and used car prices. Renew it once a year | Economic data |
| `CLOUDFLARE_ACCOUNT_ID` | Tells Cloudflare which account to use | First release of the site |
| `CLOUDFLARE_API_TOKEN` | Lets GitHub publish the site. Give it only the "Cloudflare Pages: Edit" right | First release of the site |

## Limits to watch

- GitHub [stops scheduled jobs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) in a public repo after 60 days with no activity. The monthly forecast commit keeps them running.
- A GitHub release holds at most 1,000 files, each under 2 GiB.
- Cloudflare Pages allows 500 builds a month and 25 MiB for each file.
