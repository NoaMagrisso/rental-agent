# Data generation rules

The rules that came out of a manual review of generated listings. Each rule is a defect we found and turned into a permanent rule, so the same defect does not come back in the next corpus.

Read this file before you change the generator (`generator.py`, `data/generator_assumptions.md`), the writer prompt (`text_stage.py`, `data/text_plan.md`) or `check_text`. Every new defect found in a review goes here (see the last section).

Where a rule can be enforced, it is enforced in this order of preference:

1. **generator**: the defect cannot be produced at all.
2. **check_text**: a fixed pattern catches it, and the existing retry flow sends the text back to the writer with feedback.
3. **writer prompt**: an instruction only. The model may still break it, so a review has to look for it.
4. **documented only**: a known limit, not fixed yet.

## Source of the current rules

- Corpus: `corpus/seed-2126-text-v1/` (run 2i, writer prompt 4, generator 5). It is frozen for measurement and was not regenerated after these rules.
- Review: the 20-text sample in `docs/samples/text-v1-sample-20.md`, read by hand on 2026-12-10. Counts over all 200 texts were made afterwards with a read-only script (no model).
- Rules added in writer prompt 6 and generator 6. Neither has been run yet, so whether the prompt rules work has not been seen.

## The rules

| ID | Defect | Example (corpus v1) | Rule | Enforced in | Status |
|---|---|---|---|---|---|
| a1 | One room written as a number | gen-0187: "מדובר בדירת 1 חדרים" | One room is "חדר אחד". | writer facts ("חדר אחד", prompt 5) and `check_text` (`GRAMMAR_PATTERNS`: "1 חדרים") | Done. In v1: 19 of 200 texts |
| a2 | The building's floors called "buildings" | gen-0097: "בקומה 7 מתוך 7 בניינים" | The floors of the building are "קומות". | writer facts (one floor line, prompt 5) and `check_text` (`GRAMMAR_PATTERNS`: "N בניינים") | Done. In v1: 2 of 200 (gen-0001, gen-0097) |
| b1 | An elevator in a 2-floor building | gen-0075: "בקומה 2 מתוך 2 קומות בבניין ... וכוללת מעלית" | No elevator when the building has fewer than 3 floors. | generator (`data/generator_assumptions.md`, section 5, row "elevator, total_floors 2"; generator 6). The elevator is drawn for every building, so the rule does not move the other draws. | Done. In v1: 6 listings with an elevator in a 2-floor building (gen-0007, 0010, 0057, 0075, 0088, 0163), 3 of them say it in the text (0007, 0010, 0075) |
| c1 | The owner's voice in a listing of a broker office | gen-0081: "אני משכיר את הדירה שלי ... ודמי תיווך הם חודש שכירות אחד" | A broker office listing is written in the agency's voice ("אנחנו מציעים", "נשמח להראות", "לתיאום צפייה"), not in the owner's name ("הדירה שלי", "אני משכיר"); the voice adds no fact and no price claim. Every tone keeps its rate, warm included (Noa's decision, 2026-12-10). A private owner never charges a broker fee (`generator_assumptions.md`, section 11), so the rule follows the advertiser type, not the fee. | writer prompt (`BROKER_VOICE_RULE`, only for `broker_office`, prompt 6). Not checked in code. | Prompt only, not run yet. In v1: 17 of 200 listings are warm and of a broker office (gen-0001 says "אני משכיר" with no fee in its text). Effect measured in step 3a run 1: 10 broker fee answers "none" against a true fee, all in agency listings written in an owner's voice, read with the owner rule of extractor prompt 1 |
| d1 | A claim about the price | gen-0026: "מציאה מדהימה שלא תחזור על עצמה" | No claim about the price. Banned words: מציאה, זול, זולה, משתלם, משתלמת (whole words, after prefix letters). | writer prompt (general rule 6, prompt 6) and `check_text` (`PRICE_CLAIM_WORDS`) | Done. In v1: 3 of 200 (gen-0013, 0020, 0026) |
| d2 | A sentence that says nothing | gen-0188: "פרטים נוספים יינתנו לפי הצורך" | No filler sentence. "פרטים נוספים יינתנו" is banned; an invitation such as "לפרטים נוספים פנו אליי" is allowed, because real listings say it. | `check_text` (`FILLER_PHRASES`) | Done. In v1: 5 of 200 (gen-0005, 0017, 0033, 0140, 0188) |
| d3 | The same place written twice | gen-0188: "ממוקמת בשכונת ארלוזורוב. הכתובת היא רחוב ארלוזורוב" | A neighborhood or street name given to the writer appears at most once. When a neighborhood has the name of its street (six such neighborhoods in `data/locations.json`), the writer gets the street only. | writer facts (prompt 6) and `check_text` (`review_failures`, `mention_count`) | Done. In v1: 10 of 200 (7 of them with a neighborhood named like its street) |
| e1 | Vaad high for a small apartment | gen-0056: 950 for 31 m²; gen-0191: 540 for 46 m² | The vaad depends on the building's features (elevator, number of floors, a tower), not on the apartment's area (Noa's decision, 2026-12-10). Today it is already placed within the lower half of the neighborhood's range by floors and elevator (build log, 1.2c-3). Planned: more building features, such as a tower using the upper part of the range. Every range or weight for this is "our decision, no source". | documented only (planned, not implemented now) | A documented limitation, tied to the open item on `data/price_source.md` (model-generated, not verified). Not tied to area. gen-0108 (1260 for 85 m²) is not this defect: it is the conflict amount (×1.4) of a field of 900, as planned (build log, 2j) |
| g1 | The warm tone is only the first person | gen-0137: "אני מציע להשכרה את הדירה שלי בתל אביב. מדובר בדירת 5.5 חדרים..." (also gen-0081, 0097, 0108) | Warm is the first person plus one personal or friendly touch (why they rent, a welcoming line), with no price claim and no fact that can be checked. | writer prompt (`data/text_plan.md`, section 9, prompt 6) | Prompt only, not run yet |
| i1 | A silent broker fee written with a word that is not a keyword | gen-0124 (broker fee field_only): "ללא תיווך" | When the text must be silent about a cost, no word that names it may appear. The broker fee keywords are "דמי תיווך" and "עמלה"; "תיווך" alone is not one, so `check_text` passed it. Found by the step 3a run: the model answered none, and the text-only expectation said unknown. | planned: `data/text_plan.md` keywords (add "תיווך") and `check_text`; a keyword change is a writer-instruction change | Not fixed. In v1: 1 of the 200 texts (read-only count of field_only and not_mentioned broker fees whose text mentions "תיווך") |
| i2 | A written status not stated in the text | gen-0120 (parking text_only, told "included"): "כמו כן יש חניה" | When the text must state a cost's status, the words must say it ("כלולה", "בתוספת תשלום"), not only that the item exists. `check_text` checks numbers and keywords, not the status. Found by the step 3a run: the model answered unknown, which is a fair reading. | planned: `check_text` (a closed list of status wordings per status), or documented only | Not fixed. In v1: 1 of 10 (read-only count, 2026-12-10). Only a status written without a number can miss: the 10 parking costs that are included and written in the text (text_only or both_match); the other 9 say "כלולה במחיר השכירות". Where an amount is written, the amount states the status |
| h1 | A forbidden planted word written in another form | Not seen: the search in run 2i found no other form ("מואר", "שקט", "משופצ") in the 200 texts of v1. The verb forms "שופצה" and "שופץ", listed since 2026-12-10, were not searched for | When a planted word must not be in the text, none of its listed forms may be either. The evaluation counts every form listed in the design doc, section 9.1, including the verb forms "שופצה" and "שופץ" ("רחוב שקט" counts as quiet; the noun "שיפוץ" is not a form). If the writer wrote such a form, the answer sheet would say "absent" while a correct extraction says "present". A required planted word must appear without a condition (Noa's decision, 2026-12-10): "שקטה בדרך כלל" passes the check today, but the evaluation counts it as conditional, not present, so a correct extraction would look like a miss. Not seen in v1: no planted form in the 200 texts carries a condition (read-only search, 2026-12-10). | `check_text` (planned: check the forbidden planted words by the listed forms, not only the exact form; and a required planted word without a condition word next to it, once the condition list is approved) | Planned, not implemented. Needed before the evaluation of level c |
| g2 | A phrase given as an example in the tone line is copied word for word | gen-0026: "הדירה מוארת ומשופצת בצורה מדהימה ביותר לא כדאי לפספס!!" | The writer does not repeat an example phrase of the tone line as it is. `data/text_plan.md`, section 9, gives the enthusiastic tone the example "לא כדאי לפספס!!". Found by the retrieval error analysis of 2026-12-11: as a sentence of its own it is encoded 31 times among the 183 active listings, and after the neutral-query subtraction it carried listings into 25 of 75 top-5 places. | documented only. Where to enforce it is Noa's decision, open: a tone line without an example phrase is a writer-instruction change | Not fixed. In v1: 34 of 200 texts hold the sentence "לא כדאי לפספס!!" (read-only count, 2026-12-11) |
| h2 | A required planted word forced into a sentence its form does not fit | gen-0052: "הנכס משופצת."; gen-0101: "המקום שקטה ומשופצת בצורה מושלמת."; gen-0178: "קיימת בה מוארת מדהימה!" | A required planted word is written in a sentence where its exact form is correct Hebrew: it describes a feminine noun ("הדירה"), and it is not used as a noun. The writer must use the exact form (the evaluation matches the whole word), so it may not change the word; it has to choose the sentence. | documented only. Where to enforce it is Noa's decision, open: a fixed pattern in `check_text` would catch only the forms listed | Not fixed. In v1: 3 of 200 texts by one fixed pattern (the word right after "הנכס", "המקום", "הבית", "הבניין" or "הרחוב", or after "בה", "יש" or "עם"; read-only count, 2026-12-11). Other wrong forms were not counted |

## Verified, not a defect

Labels checked against the answer sheet. All three match, so nothing was changed:

- gen-0089: vaad "ועד הבית משולם בנפרד" (negation, extra); broker fee "בכפוף לעמלת תיווך" (negation, extra).
- gen-0108: parking "חניה בעלות נוספת" (negation, extra).

## Decisions (Noa, 2026-12-10)

- **The warm tone for a broker office stays.** The tone rates do not change: warm is drawn for broker office listings too (17 of 200 in v1). Such a listing is written in the voice of the broker office, not the owner's (c1). Rejected: drawing warm for private owners only, which would change the tone rates and so what the corpus measures.
- **No phone numbers are generated (2026-12-10).** Listings have no phone field today, and none is to be added with generated numbers.
- **e1: the vaad is not tied to the apartment's area.** It stays a documented limitation, tied to the open item on `data/price_source.md`. The direction is building features (see e1).

## Limits

- A second layer for what `check_text` cannot see (claims in words) is an optional judge model: a different model from the writer, free tier only, validated first on the 20 texts in `docs/samples/text-v1-sample-20.md` (design doc, section 9.1, level d(i)). Not in the first version.
- `check_text` reads fixed patterns only. "דירה בחדר 1", a price claim in other words ("במחיר הכי טוב באזור") or a filler sentence in other words passes.
- c1 and g1 are instructions only. Owner voice is not checked in code: first person in Hebrew has many forms, and a word list would catch only some of them.
- d3 checks the names given to the writer only. A name that was not given is not counted.
- The counts above are of corpus v1, written with prompt 4. Prompt 5 already fixed a1 and a2 in the facts, so the next run should show fewer.

## How to add a new defect

1. Write down the listing ID and quote the text exactly. Read it against its answer record first: a mismatch is not always the model's error.
2. Count the defect over the whole corpus with a read-only script (no model). Report the number, not "sometimes".
3. Pick the first place that can enforce it, in the order at the top: generator, `check_text`, writer prompt, documented only. Prefer a fixed pattern in `check_text` over a prompt rule whenever one exists.
4. Write the test first, and see it fail.
5. Make the change. Bump `GENERATOR_VERSION` for any change that can change a listing for the same seed. Bump `WRITER_PROMPT_VERSION` for any change to the writer instruction, `data/text_plan.md` tone or length lines included.
6. No example from `data/hebrew_test_listings.json` in a prompt rule (a unit test checks the word lists).
7. Add a row to the table above, with the next free ID in its letter group (a new group gets a new letter), and record the step in `docs/build-log.md`.
8. Do not regenerate a committed corpus to fix a defect. The fix applies to the next corpus.
