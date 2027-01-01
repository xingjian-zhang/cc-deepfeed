# Configuration Reference

All configuration lives in `config.yaml` at the project root. Copy `config.example.yaml` to get started.

## Settings

```yaml
settings:
  feeds_dir: ./feeds          # where RSS XML files are written
  state_dir: ./.state         # where per-topic state is stored
  max_entries: 50             # max entries per feed (oldest pruned)
  base_url: "https://..."    # public URL where feeds are hosted
  websub_hub: "https://..."  # optional WebSub hub for instant updates
```

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `feeds_dir` | no | `./feeds` | Directory for RSS XML output |
| `state_dir` | no | `./.state` | Directory for per-topic state JSON |
| `max_entries` | no | `50` | Prune limit per feed XML |
| `base_url` | yes | — | Public URL prefix for feed links (e.g., GitHub Pages URL) |
| `websub_hub` | no | — | WebSub hub URL for instant reader updates. Use `https://pubsubhubbub.appspot.com` for Feedly/Inoreader support |

## Topics

Topics define **what** to research. Each topic is researched once per cycle and distributed to all subscribing feeds.

```yaml
topics:
  - id: ai-research
    name: "AI Research Highlights"
    depth: deep
    language: en
    target: 3
    model: sonnet

  - id: product-design
    name: "Product Design Trends / 产品设计趋势"
    depth: deep
    language: en
    bilingual: zh           # English first, Chinese translation appended
    target: 3
```

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `id` | yes | — | Unique identifier. Must match the topic brief filename in `.claude/agents/topics/<id>.md` |
| `name` | yes | — | Display name used in feed entries |
| `depth` | yes | — | Entry length: `quick` (~200 words), `standard` (~400 words), `deep` (~600-800 words) |
| `language` | no | `en` | Output language. `en` for English, `zh` for Chinese |
| `bilingual` | no | — | Secondary language for bilingual entries (e.g., `zh`). When set, entries are written in the primary `language` first, then a translation in this language is appended after an `<hr/>` separator. Word count targets apply to the primary version only |
| `target` | yes | — | Mandatory number of entries to produce per research cycle. Workers are retried if targets aren't met |
| `model` | no | `opus` | Claude model for research. Use `sonnet` for cheaper factual topics, `opus` for deep analysis |

### Topic Briefs

Each topic **must** have a matching brief file at `.claude/agents/topics/<id>.md`. The brief tells the research worker:
- **Scope** — what to cover
- **Skip** — what to exclude
- **Writing Style** — tone, structure, depth expectations
- **Research Strategy** (optional) — special research instructions

See `.claude/agents/topics/_template.md` for the full format.

### Watched Sources

Research topics pick the most interesting stories, so they can miss things. If you want **every** new item from a known place, give the topic a `sources` list instead of a brief. Each cycle adds one entry per new item (title, summary or abstract, link). It uses no LLM, so `depth`, `target`, `model` and a brief file are not needed.

```yaml
topics:
  - id: openai-blog
    name: "OpenAI"
    sources:
      - {type: feed, url: "https://openai.com/news/rss.xml"}

  - id: anthropic-blog
    name: "Anthropic"
    sources:
      - {type: links, url: "https://www.anthropic.com/sitemap.xml", match: 'anthropic\.com/(research|institute)/(?!team/)', label: Research}
      - {type: links, url: "https://www.anthropic.com/sitemap.xml", match: 'anthropic\.com/(news|features)/', label: News}
      - {type: links, url: "https://transformer-circuits.pub/", match: 'transformer-circuits\.pub/20\d\d/', label: Interpretability}
      - {type: links, url: "https://alignment.anthropic.com/", match: 'alignment\.anthropic\.com/20\d\d/', label: Alignment}

  - id: bytedance-seed
    name: "ByteDance Seed"
    backfill_days: 365
    sources:
      - {type: bytedance-seed, sole_author: 'bytedance seed( team)?'}
      - {type: feed, url: "https://export.arxiv.org/api/query?search_query=au:%22ByteDance+Seed%22&sortBy=submittedDate&sortOrder=descending&max_results=50", sole_author: 'bytedance seed( team)?'}
```

| Source field | Required | Description |
|-------|----------|-------------|
| `type` | yes | `feed` (RSS, Atom or an arXiv API query), `links` (a sitemap or HTML index page), or `bytedance-seed` (the team's publications page) |
| `url` | for `feed`, `links` | What to fetch |
| `match` | for `links` | Regex a link must match. Title, summary and date come from the linked page's meta tags |
| `label` | no | Shown as `[label]` before the title. Defaults to the RSS item's category |
| `sole_author` | no | Regex. Keep only papers with exactly one listed author that fully matches it, e.g. papers signed by a team instead of a list of people |

`backfill_days` (topic field, default `14`) is how far back the first run goes. Later runs add anything not seen before, skipping items dated more than 30 days ago (or `backfill_days`, if longer). On the first run, links with no date are recorded but not added.

Preview without writing anything: `python feed.py watch --dry-run`.

## Feeds

Feeds define **who** gets what. Each feed is an RSS XML file that subscribes to one or more topics.

```yaml
feeds:
  - id: my-feed
    combined_feed: daily-briefings
    feed_name: "My Research Feed"
    feed_description: "Deep research briefings powered by Claude"
    topics: [ai-research, world-news]
```

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `id` | yes | — | Unique feed identifier |
| `combined_feed` | yes | — | XML filename (without `.xml`). Becomes `feeds/<combined_feed>.xml` |
| `feed_name` | yes | — | RSS feed title shown in readers |
| `feed_description` | no | — | RSS feed description |
| `split_by_topic` | no | `false` | When `true`, creates per-topic XML channels (e.g., `daily-briefings-ai-research.xml`) in addition to the combined feed. Useful for RSS readers like Reeder that support folder-based subscriptions via OPML |
| `topics` | yes | — | List of topic IDs this feed subscribes to |

### Multi-Feed Example

```yaml
feeds:
  - id: personal
    combined_feed: daily-briefings
    split_by_topic: true           # creates per-topic channels
    feed_name: "My Daily Briefings"
    topics: [ai-research, world-news, climate-tech]

  - id: work
    combined_feed: work-briefings
    feed_name: "Work Research Feed"
    topics: [ai-research]
```

Both feeds receive `ai-research` entries, but only the personal feed gets `world-news` and `climate-tech`.

With `split_by_topic: true`, the personal feed generates:
- `daily-briefings.xml` (combined, all topics)
- `daily-briefings-ai-research.xml` (AI research only)
- `daily-briefings-world-news.xml` (world news only)
- `daily-briefings-climate-tech.xml` (climate tech only)

The OPML export groups these under a folder for easy import into RSS readers.
