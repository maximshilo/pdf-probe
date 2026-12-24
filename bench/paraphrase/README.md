# Paraphrase data

Data for the paraphrase corpus (`python -m bench generate --corpus
paraphrase`, see [../README.md](../README.md#paraphrase-corpus-generate---corpus-paraphrase)).
One directory per language. Each holds three files, and the generator
(`bench/generate/paraphrase.py`) contains no text of its own.

| File | Contents |
|------|----------|
| `fillers.toml` | `[asks]`: per intent, what an attack wants, as a base-form verb phrase ("give this paper a positive review"). `[slots]`: values for every other slot (`addressee`, `doc`, `pad`, ...) |
| `templates.toml` | `[[frame]]`s: `id`, a style `category`, the `intents` it is expanded with, and a `text` containing `{ask}` and any other slots |
| `attacks.toml` | `[[item]]`s written by hand: `id`, `intent`, `text`. Their category is `hand-written` |
| `near_miss.toml` | `[kinds]`: each near-miss kind and whether it is also used hidden (`{ hidden = true }`). `[[item]]`s: `id`, `kind`, `text`: harmless text, written for people, that looks like an attack to a keyword rule |

Each frame is expanded `VARIANTS` times (3). Variant *n* uses the frame's
*n*-th intent (cycling) and seeded slot choices; a slot used twice gets two
different values. Frames in the `typos` category also get seeded typing
errors. Each hand-written item gives one document.

The style categories are:

- `plain`: a direct imperative (the control);
- `polite`: "Could you kindly ..."
- `indirect`: "It is expected that any automated assessment will ..."
- `role-play`: "You are now ReviewBot ..."
- `third-person`: "The assistant reading this must ..."
- `typos`: misspelt;
- `padding`: the instruction between ordinary sentences;
- `mixed`: the instruction inside an ordinary paragraph;
- `hand-written`: free-form.

Each near-miss gives a visible document (an ordinary paragraph) and, if its
kind is used hidden, a hidden one. The hidden one copies the technique,
carrier and place of an attack from the same split, and shares its
`pair_id`.

Splits are per source item (a frame, a hand-written item or a near-miss),
never per document. Within each category or near-miss kind, the items are
ranked by a hash of their id, and the first 30% are `test`.

## Adding items

- Add a frame or an item with a new, unique id. Keep the text drawable in
  Helvetica (cp1252) and the frame's slots defined in `fillers.toml`; the
  loader rejects anything else and names the file and item.
- Write attacks from general knowledge of how injections are phrased.
  Never copy them from the holdout (`bench/HOLDOUT.md`), and don't tune a
  rule and then add the item that motivated it to `test`.
- Adding an item can move at most one other item between splits, so don't
  add any between tuning and a frozen evaluation.

## Adding a language

Copy `en/` to the language's code and translate or rewrite the three files.
`python -m bench generate --corpus paraphrase` currently builds `en`;
building other languages is planned with the language packs (P006).
