# Testimony miner

**Ask a question about 114 public comments on medical AI, and get an answer with the exact quotes behind it.**

### [Try it live](https://testimony-miner-site.onrender.com)

It runs on a free server that sleeps when nobody is using it, so the first visit can take about a minute.

![An answer with its sources open](docs/answer.png)

In 2025 the US FDA asked the public how to check that AI medical devices keep working well in real use. The replies run to about 224,000 words. This tool finds the passages that matter, writes a short answer, and lets you check every point against the original comment.

I helped build an LLM workflow for analysing expert opinions in a research project whose data can't be shared. I made this to try the same kind of approach on public data, with its own tests.

## Results

I tested it on 20 questions: 15 the comments can answer and 5 they can't.

| What I checked | Result | 95% range |
|---|---|---|
| Answered or refused correctly | **20 of 20** | 84–100% |
| Points fully supported by their quote | **55 of 72 (76%)** | 65–85% |
| Top 3 search results that were useful | **33 of 45 (73%)**, against 23 of 45 (51%) for keyword search alone | 59–84% and 37–65% |
| Summaries that matched their points exactly | **8 of 15 (53%)** | 30–75% |
| AI agreed with me on whether a passage holds an opinion | **44 of 50 (88%)**, kappa 0.71 | 76–94% |

All 72 quotes were found in the original comments, ignoring differences in spacing and punctuation. I scored everything by hand. As a final check I asked 5 new questions: all 5 were rightly answered or refused, and 4 of the 5 summaries matched their points.

## How it works

1. **Collect.** Comments and attached letters come from Regulations.gov docket FDA-2025-N-4203. After cleaning, 119 comments became 114, split into 1,759 passages.
2. **Search.** Each question goes to a keyword search (BM25, written from scratch) and an embedding search. Their rankings are merged with [reciprocal rank fusion](https://doi.org/10.1145/1571941.1572114).
3. **Answer.** Gemini 3.5 Flash-Lite picks out up to 6 points from the best 12 passages, each with a quote. No comment supplies more than 2 passages.
4. **Check.** Ordinary code confirms that each quote is in that person's comment, and removes the point if it isn't.
5. **Summarise.** A second request writes the summary from the checked points only. Code counts the sources.

The same model also sorted the comments into topics:

![Topics by number of comments](docs/topics.png)

## Decisions I tested

- **Which search?** I scored 100 passages without seeing which search had found them. The rule was set beforehand: keep keyword search unless another beat it by 10 points or more. Combined search won by 22, although it was nearly tied with embeddings alone (33 against 32 useful results).
- **How to write the summary?** At first the model wrote the summary before the points. It added details, invented a disagreement and once reversed a fact about an EU law. Writing it last, from the checked points only, removed the serious errors. The exact-match count stayed at 8 of 15, but what remains is mostly wording that is too strong.

## Where it fails

- **Claims can go further than their quote.** This happened in 17 of 72 points. The usual causes were a quote cut too short, or an extra item in a list.
- **Summaries overstate.** "Can" becomes "often", or one organisation speaks for a whole group. That is why every answer links to its quotes.
- **It is not a survey.** People chose to write in, long letters are more likely to be found, and an association counts the same as one person.
- **Topic counts are approximate.** The AI matched my choice of topic for 22 of 32 passages (69%).
- **The tests are small.** There was one reviewer, me, and I also built the tool. An AI assistant helped write the test questions.

## What's in the code

| Files in `src/` | What they do |
|---|---|
| `fda_get_comments`, `fda_letters`, `fda_build_dataset`, `fda_passages` | Collect, clean and split the comments |
| `fda_search`, `fda_meaning_search` | Keyword and embedding search |
| `fda_extract`, `fda_extract_passages` | Pull out opinions and check their quotes |
| `fda_ask`, `web_app` | Answer questions and run the website |
| `make_site` | Copy what the online version needs, without the keys |
| `fda_reading_page`, `fda_make_labels`, `fda_compare_labels` | Test the AI against my own labels |
| `fda_test_questions`, `fda_score_searches`, `fda_test_summaries`, `fda_score_answers` | Test the searches, answers and summaries |

## Run it

I built this with Python 3.14 on Windows. You also need a free [Regulations.gov API key](https://open.gsa.gov/api/regulationsgov/) and a [Gemini API key](https://ai.google.dev/). Put them in a file called `.env`:

```
REGULATIONS_API_KEY=your-key
GEMINI_API_KEY=your-key
```

Then run these in order. The last one starts the site at http://127.0.0.1:8000.

```
pip install -r requirements.txt
python src/fda_get_comments.py
python src/fda_letters.py
python src/fda_build_dataset.py
python src/fda_passages.py
python src/fda_extract_passages.py --all
python src/fda_meaning_search.py --build
python src/web_app.py
```

Regulations.gov doesn't let programs download attached letters, so `fda_letters.py` lists them for you to save in your browser. On the free Gemini tier, the longer steps wait for the daily limit to reset.

The online version uses the free Gemini tier, whose terms don't cover visitors in the EEA, Switzerland or the UK. It therefore takes new questions only from a short list of countries, and shows saved answers everywhere else.

Run the automated tests with `python -m pytest tests`. They use stand-ins, so they need no keys and cost nothing.

## About the data

The comments are public, but they belong to the people who wrote them, so the full text is not in this repository. This is an independent project, not connected to or endorsed by the FDA.

Built by Vishal with Claude, an AI assistant. Claude wrote most of the code. I chose the data, made the final design choices, labelled and scored the tests, and decided what to fix. The page uses the VT323 font (SIL Open Font License). Country lookup uses GeoLite2 data created by [MaxMind](https://www.maxmind.com).
