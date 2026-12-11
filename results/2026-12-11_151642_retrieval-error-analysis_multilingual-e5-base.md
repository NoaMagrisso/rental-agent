# Retrieval error analysis: the default similarity (top-two mean)

Run at 2026-12-11T15:16:42. No model requests, no network. One run.

- Embedding model: intfloat/multilingual-e5-base, on this machine, from the local cache. A sentence is encoded as "passage: " plus the sentence, a query as "query: " plus the query.
- Listings: `ingested/seed-2126-text-v1/` (sha256 caf7428e68b0...), 183 active listings, 791 sentences of theirs in the index (857 sentences with the archived listings).
- Queries: `data/retrieval_eval_queries.json` (sha256 ce982d983f2d...), 15 queries.
- Relevant, by the answer sheet: the planted word of the query's feature is written in the listing text (`text_plan.planted.in_text`). A text that says the same thing in another form is counted as not relevant.
- Only the similarity is looked at: no hard requirement, no rules score. The score of a listing is the mean of its two best sentences (`embeddings.DEFAULT_VARIANT` = top_two_mean).
- A failure here: precision at 5 of 0.4 or lower.
- Produced by a one-off script that is not in the repo; no code was changed. Every per-listing score was checked against `embeddings.similarity`.

## Findings

Written by hand after reading the data below. Every number here is from the tables of this report. Where a sentence is a reading and not a measurement, it says so.

1. **All the scores sit in a narrow band, and the top 5 is decided by thousandths.** For every query, all 791 sentences score within 0.06 to 0.13 of each other (for example 0.791 to 0.891 in query 2). In the five failures the listing in place 5 is 0.016 to 0.020 above the median listing, and 0.008 to 0.013 below place 1. In query 3 the first relevant listing missed the top 5 by 0.001.
2. **The sentences about the topic do score higher, but by less than the form of a sentence does.** In the five failures a sentence with the planted word sits 0.007 to 0.014 above the median sentence (topic lift). A short sentence shaped "הדירה" plus one or two words, about anything else, sits 0.018 to 0.036 above it (form lift). So "הדירה מרוהטת." outranks most sentences with "מוארת" for a query about light. In the three queries with precision at 5 of 1.00 (queries 6, 7 and 11) the topic lift is 0.030 to 0.040 and larger than the form lift.
3. **The signal is in the sentences and is partly lost on the way to a listing.** The chance that a sentence with the planted word outscores one without it is 0.73 to 0.80 for the four bright failures and 0.66 for query 13; for a relevant listing against one that is not, it drops to 0.55 to 0.64. Every relevant listing has exactly one sentence with the planted word (26 for 26, 27 for 27, 35 for 35), so the second sentence in the mean is always about something else. In the bright failures that one sentence is among the listing's best two in 19 to 23 of the 26 relevant listings (25 of 35 in query 13), and is its best sentence in about half of them.
4. **A few listings come up for everything.** 32 listings fill the 75 top-5 places of the 15 queries. gen-0168 is in six top-5 lists and is relevant to none; its best sentences are "הדירה מרוהטת." and "יש מעלית בבניין.". "הדירה מרוהטת." is among the 12 closest sentences for 7 of the 15 queries.
5. **Length works in two ways, and the plain correlation hides both.** Over all sentences the correlation between the number of words and the score is weak (+0.16 to +0.25 in the bright failures, -0.29 in query 13). But (a) the sentences at the very top are short and shaped like the query, and (b) a planted word inside a long sentence of several facts is diluted: relevant listings whose sentence with the word has 11 words or more land at a median place of 101 to 145, against 11 to 86 for those whose sentence has up to 6 words. A one-word sentence is weak too, where the tables show it: "מוארת." scores 0.841, 0.813 and 0.836 in queries 2, 3 and 5, and "משופצת." 0.842 in query 13, each under the score of place 5.
6. **How the texts were generated shapes the result, in four ways.**
   - Each feature is said in one word form only, once per listing. No listing counted as not relevant says a planted topic in other words: for quiet, none; for renovated, the four matches are the neighborhood name "הצפון החדש"; for bright, 63 listings, all of them through "דוד שמש". So a reworded query has no sentence in the corpus that is worded like it, and must reach the single adjective.
   - "דוד שמש" is written in 74 of the 183 listings and is the only place the word "שמש" appears. It is what the query "שמש נכנסת לכל החדרים" finds.
   - The writer was made to use the exact form of the planted word, so some sentences are not natural Hebrew ("קיימת בה מוארת מדהימה!", "המקום שקטה ומשופצת", "הנכס משופצת.") and some are one word ("מוארת." 3 times, "משופצת." 4 times).
   - 19% of the encoded sentences have one to three words ("בבלי.", "3 חדרים.", "67 מ"ר."), from the terse tone, and 144 sentences are word-for-word repeats ("לא כדאי לפספס!!" 31 times). They are all encoded and all compete.
7. **Precision at 5 can pass for the wrong reason.** In queries 10, 14 and 15 one of the three relevant listings in the top 5 got there on sentences that do not hold the planted word (parking, air conditioning, a kosher kitchen). In queries 14 and 15 the sentences barely separate (0.57 and 0.64), yet precision at 5 is 0.60: with 35 relevant listings of 183, chance alone gives 0.19, and three hits is not strong evidence.
8. **"Renovated" has a structured field.** The planted word is true exactly when `details.condition` is "renovated": 35 listings say it in the text and 24 more have the field and no word. A query about renovation is answered better by the field than by any similarity. (The retrieval measurement counts those 24 as not relevant, by its definition.)

**The cause of the five failures, in short** (the detail is under each failure below):

| # | query | precision at 5 | main cause | also |
|---|---|---|---|---|
| 2 | דירה עם הרבה אור טבעי | 0.40 | sentence wording: short "הדירה X." sentences outrank the topic | length: the word inside long sentences; generation: "דוד שמש" |
| 3 | בית מלא אור | 0.00 | sentence wording: "מלא" brings "כולה" and "לחלוטין" (a reading) | the mean of two: the best relevant listing missed place 5 by 0.001 |
| 4 | שמש נכנסת לכל החדרים | 0.00 | generation: "דוד שמש" is the only "שמש" in the corpus | sentence wording: no word shared with "מוארת" |
| 5 | דירה שלא חשוך בה באמצע היום | 0.20 | sentence wording: the negation finds other negations ("הדירה בלי חניה.") | the one hit is there for its parking sentence |
| 13 | אחרי שיפוץ מלא | 0.40 | length: 20 of 35 sentences with the word have 7 words or more | sentence wording: short generic sentences |

**What this report does not show.** One run, 15 queries, three planted words, one embedding model. No fix was tried, so nothing here says how much any fix would help. The readings marked as readings (why "מלא" matches "לחלוטין", why a negation matches a negation) are explanations that fit the lists, not tests.

## Possible fixes (none tried here)

Each is a separate change, to be measured on the same queries, one at a time.

1. **Canonical feature words on both sides, matched in code.** The request-understanding step already makes one model request per turn; it could also name the feature the renter means ("אור טבעי" as bright), and the planned `features_from_text` extraction names it on the listing side. The match is then a whole-word match in code (`text_plan.mentions`), not a similarity. A schema change on both sides: each is measured like a prompt change.
2. **A lexical match for exact words.** When a word of the request is written in a listing text, count it directly. On this corpus it helps only the exact-word queries, which already work; it does nothing for queries 2 to 5, whose words are not in the texts.
3. **Fields before similarity.** "משופצת" belongs to `details.condition`; a query about it should become a rule, like the other hard requirements.
4. **Change what is encoded.** Merge a fragment of one to three words into its neighbor, and split a long sentence of several facts into clauses, so that a planted word is neither alone nor diluted. Drop word-for-word repeats that say nothing about the apartment ("לא כדאי לפספס!!").
5. **Correct for sentences that are close to everything.** Subtract from each sentence's score its score for a neutral query (for example the word "דירה" alone), or score a sentence against the query after the shared opening word is removed. No model request; it changes `embeddings.similarity`.
6. **On the measurement side.** Report the separation of sentences and listings next to precision at 5; add queries that do not open with "דירה", to tell form from content; and write texts that say a feature in more than one way, so a reworded query has something worded like it to find.

## Every query, in one table

| # | feature | kind | query | relevant listings | precision at 5 | relevant in the top 5 | of them, with the planted-word sentence among their best two | place of the first relevant | median place of the relevant | relevant in the top 20 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | bright | exact | דירה מוארת | 26 | 0.60 | 3 | 3 | 1 | 33.5 | 9 |
| 2 | bright | same_root | דירה עם הרבה אור טבעי | 26 | 0.40 | 2 | 2 | 3 | 65.5 | 6 |
| 3 | bright | same_root | בית מלא אור | 26 | 0.00 | 0 | 0 | 6 | 53.5 | 3 |
| 4 | bright | paraphrase | שמש נכנסת לכל החדרים | 26 | 0.00 | 0 | 0 | 9 | 84.5 | 4 |
| 5 | bright | paraphrase | דירה שלא חשוך בה באמצע היום | 26 | 0.20 | 1 | 1 | 2 | 72 | 4 |
| 6 | quiet | exact | דירה שקטה | 27 | 1.00 | 5 | 5 | 1 | 18 | 14 |
| 7 | quiet | same_root | דירה שלווה, שאפשר לישון בה בשקט | 27 | 1.00 | 5 | 5 | 1 | 30 | 12 |
| 8 | quiet | same_root | רחוב שקט בלי תנועה | 27 | 0.60 | 3 | 3 | 1 | 25 | 10 |
| 9 | quiet | paraphrase | מקום רגוע בלי רעש מהרחוב | 27 | 0.80 | 4 | 4 | 1 | 30 | 11 |
| 10 | quiet | paraphrase | בלי רעש של מכוניות ושכנים | 27 | 0.60 | 3 | 2 | 1 | 40 | 9 |
| 11 | renovated | exact | דירה משופצת | 35 | 1.00 | 5 | 5 | 1 | 37 | 13 |
| 12 | renovated | same_root | דירה שעברה שיפוץ לאחרונה | 35 | 0.60 | 3 | 3 | 1 | 69 | 5 |
| 13 | renovated | same_root | אחרי שיפוץ מלא | 35 | 0.40 | 2 | 2 | 4 | 77 | 6 |
| 14 | renovated | paraphrase | הכל חדש אחרי חידוש יסודי | 35 | 0.60 | 3 | 2 | 1 | 82 | 8 |
| 15 | renovated | paraphrase | מטבח ואמבטיה חדשים, במצב מצוין | 35 | 0.60 | 3 | 2 | 1 | 73 | 7 |

With 183 listings and about 30 relevant ones, a random order puts the median relevant listing near place 91.

### How far apart the scores are

Separation = the chance that a random sentence with the planted word scores above a random sentence without it (0.50 = no signal, 1.00 = always above). The same for listings: a relevant listing against one that is not, by the top-two mean.

Lift = how far a group of sentences sits above the median of all sentences. The topic lift is of the sentences with the planted word; the form lift is of the short sentences shaped "הדירה/דירה" plus one or two words that do not hold the planted word.

| # | query | all sentences: lowest | median | highest | sentences with the planted word: median | topic lift | form lift | separation of sentences | separation of listings |
|---|---|---|---|---|---|---|---|---|---|
| 1 | דירה מוארת | 0.786 | 0.833 | 0.912 | 0.866 | +0.033 | +0.034 | 0.95 | 0.80 |
| 2 | דירה עם הרבה אור טבעי | 0.791 | 0.841 | 0.891 | 0.856 | +0.014 | +0.025 | 0.77 | 0.61 |
| 3 | בית מלא אור | 0.765 | 0.805 | 0.852 | 0.818 | +0.013 | +0.019 | 0.80 | 0.64 |
| 4 | שמש נכנסת לכל החדרים | 0.775 | 0.824 | 0.873 | 0.834 | +0.011 | +0.018 | 0.73 | 0.55 |
| 5 | דירה שלא חשוך בה באמצע היום | 0.792 | 0.837 | 0.886 | 0.846 | +0.009 | +0.036 | 0.74 | 0.57 |
| 6 | דירה שקטה | 0.794 | 0.837 | 0.920 | 0.877 | +0.040 | +0.033 | 0.98 | 0.85 |
| 7 | דירה שלווה, שאפשר לישון בה בשקט | 0.792 | 0.837 | 0.902 | 0.867 | +0.030 | +0.023 | 0.94 | 0.81 |
| 8 | רחוב שקט בלי תנועה | 0.778 | 0.816 | 0.875 | 0.838 | +0.023 | +0.026 | 0.94 | 0.83 |
| 9 | מקום רגוע בלי רעש מהרחוב | 0.778 | 0.830 | 0.886 | 0.845 | +0.015 | +0.023 | 0.88 | 0.80 |
| 10 | בלי רעש של מכוניות ושכנים | 0.785 | 0.820 | 0.864 | 0.836 | +0.016 | +0.021 | 0.85 | 0.76 |
| 11 | דירה משופצת | 0.780 | 0.826 | 0.914 | 0.865 | +0.039 | +0.037 | 0.93 | 0.80 |
| 12 | דירה שעברה שיפוץ לאחרונה | 0.797 | 0.836 | 0.885 | 0.846 | +0.010 | +0.027 | 0.79 | 0.61 |
| 13 | אחרי שיפוץ מלא | 0.790 | 0.819 | 0.866 | 0.826 | +0.007 | +0.025 | 0.66 | 0.57 |
| 14 | הכל חדש אחרי חידוש יסודי | 0.770 | 0.797 | 0.830 | 0.800 | +0.003 | +0.007 | 0.57 | 0.59 |
| 15 | מטבח ואמבטיה חדשים, במצב מצוין | 0.791 | 0.836 | 0.881 | 0.841 | +0.005 | +0.019 | 0.64 | 0.58 |

### The same listings and the same sentences keep coming up

The 15 queries have 75 places in a top 5. 32 different listings fill them. The listings that appear in three top-5 lists or more:

| listing | times in a top 5 | of them relevant | sentences in its text | its three shortest sentences |
|---|---|---|---|---|
| gen-0059 | 9 | 6 | 8 | הדירה בלי חניה. / אין דמי תיווך. / הדירה משופצת והיא שקטה. |
| gen-0060 | 7 | 3 | 9 | הדירה שקטה. / בבניין יש מעלית. / בדירה יש מחסן. |
| gen-0168 | 6 | 0 | 8 | הדירה מרוהטת. / יש מעלית בבניין. / השטח הוא 38 מ"ר. |
| gen-0140 | 4 | 3 | 7 | הדירה משופצת. / הנכס כולל 3.5 חדרים. / פרטים נוספים יינתנו למתאימים. |
| gen-0086 | 4 | 2 | 6 | הדירה משופצת כולה. / הנכס כולל 5 חדרים. / תשלום הארנונה הוא 360 ש"ח לחודש. |
| gen-0023 | 4 | 1 | 7 | משופצת. / רמת גן. / 4.5 חדרים. |
| gen-0091 | 4 | 4 | 8 | דירה שקטה. / דירה להשכרה בתל אביב. / קומה 4 מתוך 4. |
| gen-0184 | 3 | 2 | 6 | יש לי דירה מוארת ושקטה בגבעתיים. / חשוב לי לציין שהדירה בלי חניה. / הדירה לא מרוהטת וארנונה 660 ש"ח לחודש. |
| gen-0101 | 3 | 3 | 8 | לא כדאי לפספס!! / ועד הבית משולם בנפרד. / החניה כלולה במחיר השכירות. |
| gen-0070 | 3 | 3 | 7 | הדירה ממוזגת ונגישה. / הנכס כולל מעלית וממ"ק. / בבניין יש גם מקלט. |

Sentences that are among the 12 closest sentences for five queries or more (of 15):

- 8 queries: "מדובר בדירה שקטה ומשופצת." (4 words)
- 7 queries: "הדירה מוארת." (2 words)
- 7 queries: "הדירה מרוהטת." (2 words)
- 6 queries: "הדירה ממוזגת ונגישה." (3 words)
- 6 queries: "הדירה משופצת כולה." (3 words)
- 5 queries: "הדירה מוארת ושקטה." (3 words)
- 5 queries: "הדירה משופצת." (2 words)
- 5 queries: "מדובר בדירה שקטה." (3 words)
- 5 queries: "הדירה משופצת והיא שקטה." (4 words)

## What is actually embedded

- 791 sentences of 183 active listings: 1 to 11 sentences per listing, median 4. Listings with one sentence: 3; with two: 33.
- Words per sentence: 1 to 31, median 6.
  - 1 to 3 words: 149 sentences (19%)
  - 4 to 6 words: 251 sentences (32%)
  - 7 to 10 words: 252 sentences (32%)
  - 11 words or more: 139 sentences (18%)
- Sentences that appear word for word in more than one listing: 43 different sentences, 144 occurrences. The most common:
  - 31 times: "לא כדאי לפספס!!"
  - 7 times: "הארנונה על חשבון השוכר."
  - 6 times: "השכירות לא כוללת את הוועד."
  - 6 times: "אין דמי תיווך."
  - 5 times: "תל אביב."
  - 4 times: "רמת גן."
  - 4 times: "משופצת."
  - 4 times: "הדירה בלי חניה."
  - 4 times: "אין חניה צמודה."
  - 3 times: "החניה כלולה במחיר השכירות."

- **bright ("מוארת")**: 26 relevant listings, 26 sentences with the word; relevant listings with no sentence that holds the word: 0. Words in a sentence with the word: 1 to 18, median 8; 1 to 3 words: 7, 4 to 6 words: 2, 7 to 10 words: 12, 11 words or more: 5.
  - 23 different sentences. The most common: "מוארת." (3); "הדירה מוארת." (2); "הדירה מוארת ושקטה." (1); "הדירה מוארת ומשופצת בצורה מדהימה ביותר לא כדאי לפספס!!" (1)
  - Of the 157 listings counted as not relevant: 63 have a sentence with another word of the topic (מואר, מוארים, מוארות, אור, האור, שמש, בהיר, בהירה, מאירה); for 42 the answer sheet says the feature is true and the word was kept out of the text.
- **quiet ("שקטה")**: 27 relevant listings, 27 sentences with the word; relevant listings with no sentence that holds the word: 0. Words in a sentence with the word: 1 to 19, median 7; 1 to 3 words: 9, 4 to 6 words: 4, 7 to 10 words: 8, 11 words or more: 6.
  - 25 different sentences. The most common: "שקטה." (2); "הדירה שקטה." (2); "יש בה 6 חדרים והיא שקטה לגמרי." (1); "הדירה מוארת ושקטה." (1)
  - Of the 156 listings counted as not relevant: 0 have a sentence with another word of the topic (שקט, השקט, שקטים, שלווה, שלו, רגוע, רגועה, רעש); for 29 the answer sheet says the feature is true and the word was kept out of the text.
- **renovated ("משופצת")**: 35 relevant listings, 35 sentences with the word; relevant listings with no sentence that holds the word: 0. Words in a sentence with the word: 1 to 20, median 8; 1 to 3 words: 9, 4 to 6 words: 6, 7 to 10 words: 8, 11 words or more: 12.
  - 32 different sentences. The most common: "משופצת." (4); "הנכס משופצת." (1); "דירה משופצת בגבעתיים." (1); "הדירה בגודל 123 מ"ר ויש בה 5.5 חדרים והיא משופצת." (1)
  - Of the 148 listings counted as not relevant: 4 have a sentence with another word of the topic (משופץ, שיפוץ, שופצה, שופץ, מחודשת, מחודש, חדשה, חדש, חדשים); for 24 the answer sheet says the feature is true and the word was kept out of the text.
- "דוד שמש" (a sun boiler, one of the structured features the writer is given) is written in 74 of the 183 active listings; 11 of them are relevant to bright. It is the only place where the word "שמש" appears in the corpus texts.

### 20 random encoded sentences (seed 2126)

| # | listing | words | the sentence, as it was encoded (after the prefix) |
|---|---|---|---|
| 1 | gen-0060 | 8 | הדירה נמצאת בקומה 7 מתוך 8 קומות בבניין. |
| 2 | gen-0027 | 11 | יש אצלי בבית מעלית, ממ"ק, מקלט בבניין, מיזוג אוויר ומטבח כשר. |
| 3 | gen-0133 | 6 | תשלום ארנונה הוא 810 ש"ח לחודש. |
| 4 | gen-0174 | 8 | יש בדירה 5 חדרים בדיוק כמו שאתם מחפשים. |
| 5 | gen-0066 | 6 | תשלום הארנונה הוא 720 ש"ח לחודש. |
| 6 | gen-0092 | 7 | ועד הבית הוא 260 ש"ח לחודש בלבד! |
| 7 | gen-0132 | 5 | מהרו לפנות אליי בהקדם האפשרי! |
| 8 | gen-0154 | 1 | בבלי. |
| 9 | gen-0029 | 1 | גבעתיים. |
| 10 | gen-0067 | 7 | יש בה 6 חדרים והיא שקטה לגמרי. |
| 11 | gen-0124 | 4 | שטח הדירה 120 מ"ר. |
| 12 | gen-0038 | 2 | מיזוג אוויר. |
| 13 | gen-0151 | 2 | 3 חדרים. |
| 14 | gen-0133 | 7 | בדירה יש 4 חדרים שאני מאוד אוהב. |
| 15 | gen-0157 | 12 | דירת 2.5 חדרים ברמת אביב ברחוב חיים לבנון בתל אביב, לא מרוהטת. |
| 16 | gen-0101 | 5 | המקום שקטה ומשופצת בצורה מושלמת. |
| 17 | gen-0164 | 6 | תשלום הארנונה הנו 730 ש"ח לחודש! |
| 18 | gen-0130 | 10 | דירה שקטה, ועד הבית לפי החלטת הדיירים, יש אפשרות לחניה. |
| 19 | gen-0038 | 2 | 67 מ"ר. |
| 20 | gen-0147 | 17 | הדירה בלי חניה ויש ועד בית נמוך יחסית, כמו כן תשלום ארנונה עומד על 580 ש"ח לחודש. |

## Every query: the top 5

Relevant = the planted word is in the text (the answer sheet). Truth = what the answer sheet says about the feature itself: "yes, not written" means the feature is true and the word was kept out of the text.

### 1. "דירה מוארת" (bright, exact): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0041 | 0.878 | yes | written | 0.912: הדירה מוארת. **[the planted word]** | 0.844: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 2 | gen-0168 | 0.876 | no | unknown | 0.888: הדירה מרוהטת. | 0.864: יש מעלית בבניין. |
| 3 | gen-0032 | 0.876 | yes | written | 0.883: מוארת. **[the planted word]** | 0.869: דירה להשכרה. |
| 4 | gen-0140 | 0.873 | no | unknown | 0.884: הדירה משופצת. | 0.862: מוצעת להשכרה דירה בתל אביב. |
| 5 | gen-0051 | 0.872 | yes | written | 0.912: הדירה מוארת. **[the planted word]** | 0.833: לשכירות דירה בגבעתיים ברחוב רמב"ם. |

### 2. "דירה עם הרבה אור טבעי" (bright, same_root): precision at 5 = 0.40

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0168 | 0.880 | no | unknown | 0.891: הדירה מרוהטת. | 0.868: יש מעלית בבניין. |
| 2 | gen-0060 | 0.870 | no | yes, not written | 0.872: הדירה כוללת מיזוג אוויר ודוד שמש. [topic word: שמש] | 0.869: בבניין יש מעלית. |
| 3 | gen-0178 | 0.869 | yes | written | 0.871: הדירה אינה מרוהטת בכלל וקיימת בה מוארת מדהימה! **[the planted word]** | 0.866: יש בה מחסן, ממ"ד, מקלט בבניין, מיזוג אוויר ודוד שמש מדהימים! [topic word: שמש] |
| 4 | gen-0041 | 0.868 | yes | written | 0.880: הדירה מוארת. **[the planted word]** | 0.857: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 5 | gen-0059 | 0.868 | no | yes, not written | 0.873: בדירה יש מיזוג אוויר ודוד שמש. [topic word: שמש] | 0.864: הדירה משופצת והיא שקטה. |

### 3. "בית מלא אור" (bright, same_root): precision at 5 = 0.00

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0168 | 0.840 | no | unknown | 0.844: הדירה מרוהטת. | 0.837: יש מעלית בבניין. |
| 2 | gen-0195 | 0.838 | no | unknown | 0.850: הדירה מרוהטת לחלוטין. | 0.827: ועד בית צנוע. |
| 3 | gen-0086 | 0.834 | no | unknown | 0.852: הדירה משופצת כולה. | 0.815: השטח של הדירה עומד על 116 מ"ר. |
| 4 | gen-0060 | 0.833 | no | yes, not written | 0.836: בבניין יש מעלית. | 0.830: הדירה כוללת מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 5 | gen-0058 | 0.832 | no | unknown | 0.846: הדירה מרוהטת חלקית וכוללת מעלית, מקלט בבניין, מיזוג אוויר, דוד שמש ומטבח כשר. [topic word: שמש] | 0.818: דירת 3 חדרים ברמת גן בשטח 80 מ"ר. |

### 4. "שמש נכנסת לכל החדרים" (bright, paraphrase): precision at 5 = 0.00

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0168 | 0.863 | no | unknown | 0.865: הדירה מרוהטת. | 0.861: הדירה כוללת מיזוג אוויר. |
| 2 | gen-0060 | 0.862 | no | yes, not written | 0.872: הדירה כוללת מיזוג אוויר ודוד שמש. [topic word: שמש] | 0.853: בבניין יש מעלית. |
| 3 | gen-0059 | 0.858 | no | yes, not written | 0.873: בדירה יש מיזוג אוויר ודוד שמש. [topic word: שמש] | 0.843: הדירה משופצת והיא שקטה. |
| 4 | gen-0086 | 0.857 | no | unknown | 0.870: הדירה משופצת כולה. | 0.845: הנכס כולל 5 חדרים. |
| 5 | gen-0187 | 0.855 | no | yes, not written | 0.856: הבניין כולל מעלית. | 0.853: מדובר בדירת 1 חדרים. |

### 5. "דירה שלא חשוך בה באמצע היום" (bright, paraphrase): precision at 5 = 0.20

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0059 | 0.880 | no | yes, not written | 0.886: הדירה בלי חניה. | 0.875: הדירה משופצת והיא שקטה. |
| 2 | gen-0184 | 0.869 | yes | written | 0.877: חשוב לי לציין שהדירה בלי חניה. | 0.860: יש לי דירה מוארת ושקטה בגבעתיים. **[the planted word]** |
| 3 | gen-0196 | 0.868 | no | unknown | 0.878: הדירה אינה מרוהטת. | 0.857: מוצעת להשכרה דירה בתל אביב. |
| 4 | gen-0023 | 0.867 | no | unknown | 0.886: הדירה בלי חניה. | 0.849: מעלית, מחסן, ממ"ד, דוד שמש. [topic word: שמש] |
| 5 | gen-0060 | 0.867 | no | yes, not written | 0.873: הדירה שקטה. | 0.860: בדירה יש מחסן. |

### 6. "דירה שקטה" (quiet, exact): precision at 5 = 1.00

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0060 | 0.895 | yes | written | 0.918: הדירה שקטה. **[the planted word]** | 0.872: בדירה יש מחסן. |
| 2 | gen-0091 | 0.891 | yes | written | 0.920: דירה שקטה. **[the planted word]** | 0.862: דירה להשכרה בתל אביב. |
| 3 | gen-0059 | 0.884 | yes | written | 0.902: הדירה משופצת והיא שקטה. **[the planted word]** | 0.867: בדירה יש מיזוג אוויר ודוד שמש. |
| 4 | gen-0188 | 0.883 | yes | written | 0.915: מדובר בדירה שקטה. **[the planted word]** | 0.851: הדירה ממוקמת בשכונת ארלוזורוב. |
| 5 | gen-0136 | 0.880 | yes | written | 0.918: הדירה שקטה. **[the planted word]** | 0.842: דירת 2.5 חדרים להשכרה בתל אביב ברחוב הברזל. |

### 7. "דירה שלווה, שאפשר לישון בה בשקט" (quiet, same_root): precision at 5 = 1.00

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0091 | 0.880 | yes | written | 0.900: דירה שקטה. **[the planted word]** | 0.860: דירה להשכרה בתל אביב. |
| 2 | gen-0060 | 0.880 | yes | written | 0.895: הדירה שקטה. **[the planted word]** | 0.864: בדירה יש מחסן. |
| 3 | gen-0059 | 0.875 | yes | written | 0.890: הדירה משופצת והיא שקטה. **[the planted word]** | 0.860: בדירה יש מיזוג אוויר ודוד שמש. |
| 4 | gen-0033 | 0.874 | yes | written | 0.902: מדובר בדירה שקטה ומשופצת. **[the planted word]** | 0.846: דירה להשכרה בתל אביב בשכונת רמת אביב ברחוב איינשטיין. |
| 5 | gen-0188 | 0.874 | yes | written | 0.902: מדובר בדירה שקטה. **[the planted word]** | 0.845: להשכרה דירת 2 חדרים בגבעתיים. |

### 8. "רחוב שקט בלי תנועה" (quiet, same_root): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0059 | 0.869 | yes | written | 0.875: הדירה בלי חניה. | 0.864: הדירה משופצת והיא שקטה. **[the planted word]** |
| 2 | gen-0036 | 0.857 | yes | written | 0.861: שקטה. **[the planted word]** | 0.853: לא מרוהטת. |
| 3 | gen-0124 | 0.854 | no | yes, not written | 0.855: ללא תיווך. | 0.853: רחוב חזון איש. |
| 4 | gen-0091 | 0.851 | yes | written | 0.867: דירה שקטה. **[the planted word]** | 0.835: ועד בית נמוך יחסית. |
| 5 | gen-0023 | 0.851 | no | yes, not written | 0.875: הדירה בלי חניה. | 0.827: משופצת. |

### 9. "מקום רגוע בלי רעש מהרחוב" (quiet, paraphrase): precision at 5 = 0.80

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0059 | 0.870 | yes | written | 0.872: הדירה משופצת והיא שקטה. **[the planted word]** | 0.869: הדירה בלי חניה. |
| 2 | gen-0101 | 0.864 | yes | written | 0.886: המקום שקטה ומשופצת בצורה מושלמת. **[the planted word]** | 0.842: מדובר בדירה מדהימה ברמת גן בשכונת נגבה שחייבים לראות! |
| 3 | gen-0091 | 0.862 | yes | written | 0.875: דירה שקטה. **[the planted word]** | 0.848: דירה להשכרה בתל אביב. |
| 4 | gen-0060 | 0.859 | yes | written | 0.875: הדירה שקטה. **[the planted word]** | 0.843: בבניין יש מעלית. |
| 5 | gen-0023 | 0.855 | no | yes, not written | 0.869: הדירה בלי חניה. | 0.842: מעלית, מחסן, ממ"ד, דוד שמש. |

### 10. "בלי רעש של מכוניות ושכנים" (quiet, paraphrase): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0059 | 0.859 | yes | written | 0.864: הדירה בלי חניה. | 0.855: הדירה משופצת והיא שקטה. **[the planted word]** |
| 2 | gen-0184 | 0.850 | yes | written | 0.859: חשוב לי לציין שהדירה בלי חניה. | 0.841: אני מציע דירה עם מעלית, מיזוג אוויר, סורגים ודוד שמש. |
| 3 | gen-0101 | 0.850 | yes | written | 0.862: המקום שקטה ומשופצת בצורה מושלמת. **[the planted word]** | 0.837: החניה כלולה במחיר השכירות. |
| 4 | gen-0189 | 0.848 | no | unknown | 0.858: כדאי לציין כי הדירה בלי חניה. | 0.839: הנכס ממוקם עם מיזוג אוויר ודוד שמש. |
| 5 | gen-0190 | 0.847 | no | unknown | 0.852: חניה כלולה במחיר השכירות. | 0.842: הנכס כולל מיזוג אוויר ומטבח כשר. |

### 11. "דירה משופצת" (renovated, exact): precision at 5 = 1.00

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0140 | 0.889 | yes | written | 0.914: הדירה משופצת. **[the planted word]** | 0.865: מוצעת להשכרה דירה בתל אביב. |
| 2 | gen-0070 | 0.877 | yes | written | 0.883: הדירה שלי גם משופצת. **[the planted word]** | 0.871: הדירה ממוזגת ונגישה. |
| 3 | gen-0023 | 0.870 | yes | written | 0.884: משופצת. **[the planted word]** | 0.856: הדירה בלי חניה. |
| 4 | gen-0052 | 0.869 | yes | written | 0.887: הנכס משופצת. **[the planted word]** | 0.851: בדירה יש מעלית, מיזוג אוויר וסורגים. |
| 5 | gen-0064 | 0.869 | yes | written | 0.884: משופצת. **[the planted word]** | 0.853: דירה להשכרה בתל אביב, רחוב ברודצקי. |

### 12. "דירה שעברה שיפוץ לאחרונה" (renovated, same_root): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0140 | 0.870 | yes | written | 0.884: הדירה משופצת. **[the planted word]** | 0.855: מוצעת להשכרה דירה בתל אביב. |
| 2 | gen-0027 | 0.869 | yes | written | 0.869: הבית שלי לא מרוהט. | 0.868: יש בדירה 4 חדרים והיא משופצת. **[the planted word]** |
| 3 | gen-0168 | 0.869 | no | unknown | 0.873: הדירה מרוהטת. | 0.864: יש מעלית בבניין. |
| 4 | gen-0070 | 0.868 | yes | written | 0.869: הדירה שלי גם משופצת. **[the planted word]** | 0.868: הדירה ממוזגת ונגישה. |
| 5 | gen-0184 | 0.867 | no | unknown | 0.871: יש לי דירה מוארת ושקטה בגבעתיים. | 0.863: חשוב לי לציין שהדירה בלי חניה. |

### 13. "אחרי שיפוץ מלא" (renovated, same_root): precision at 5 = 0.40

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0195 | 0.854 | no | unknown | 0.859: הדירה מרוהטת לחלוטין. | 0.850: ועד בית צנוע. |
| 2 | gen-0168 | 0.851 | no | unknown | 0.857: הדירה מרוהטת. | 0.845: יש מעלית בבניין. |
| 3 | gen-0032 | 0.846 | no | unknown | 0.850: דירה להשכרה. | 0.843: מוארת. |
| 4 | gen-0086 | 0.846 | yes | written | 0.866: הדירה משופצת כולה. **[the planted word]** | 0.826: הנכס כולל 5 חדרים. |
| 5 | gen-0140 | 0.845 | yes | written | 0.855: הדירה משופצת. **[the planted word]** | 0.836: מוצעת להשכרה דירה בתל אביב. |

### 14. "הכל חדש אחרי חידוש יסודי" (renovated, paraphrase): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0101 | 0.820 | yes | written | 0.821: החניה כלולה במחיר השכירות. | 0.819: המקום שקטה ומשופצת בצורה מושלמת. **[the planted word]** |
| 2 | gen-0135 | 0.820 | no | unknown | 0.824: ממ"ד. | 0.816: מוארת. |
| 3 | gen-0154 | 0.819 | no | unknown | 0.822: בבלי. | 0.816: מוארת. |
| 4 | gen-0086 | 0.818 | yes | written | 0.827: הדירה משופצת כולה. **[the planted word]** | 0.810: אני מזמין אתכם ליצור איתי קשר לפרטים נוספים. |
| 5 | gen-0099 | 0.818 | yes | written | 0.821: חניה כלולה במחיר השכירות. | 0.814: הנכס כולל מעלית, מיזוג אוויר, סורגים, דוד שמש ומטבח כשר. |

### 15. "מטבח ואמבטיה חדשים, במצב מצוין" (renovated, paraphrase): precision at 5 = 0.60

| place | listing | score | relevant | truth | best sentence | second sentence |
|---|---|---|---|---|---|---|
| 1 | gen-0070 | 0.872 | yes | written | 0.879: הדירה ממוזגת ונגישה. | 0.866: בנוסף, יש בה מטבח כשר. |
| 2 | gen-0025 | 0.868 | no | unknown | 0.874: בנוסף, יש בבניין מקלט ויש בדירה מטבח כשר. | 0.863: יש בדירה מעלית, ממ"ד, מיזוג אוויר ודוד שמש. |
| 3 | gen-0187 | 0.868 | no | unknown | 0.881: הדירה כוללת מטבח כשר. | 0.855: מדובר בדירת 1 חדרים. |
| 4 | gen-0059 | 0.866 | yes | written | 0.868: בדירה יש מיזוג אוויר ודוד שמש. | 0.864: הדירה משופצת והיא שקטה. **[the planted word]** |
| 5 | gen-0027 | 0.866 | yes | written | 0.873: יש אצלי בבית מעלית, ממ"ק, מקלט בבניין, מיזוג אוויר ומטבח כשר. | 0.859: יש בדירה 4 חדרים והיא משופצת. **[the planted word]** |

## The failures: 5 of 15 queries with precision at 5 of 0.4 or lower

### 2. "דירה עם הרבה אור טבעי" (bright, same_root)

- Precision at 5 under the three variants: whole_text 0.40, best_sentence 0.20, top_two_mean 0.40.
- The score of place 5 (what a listing needs to enter the top 5): 0.868. The score of place 1: 0.880. The median score of all 183 listings: 0.852.
- **Does a relevant listing hold a sentence about the topic?** 26 of 26 relevant listings have a sentence with "מוארת". That sentence is the listing's best sentence for this query in 15 of them, and one of its best two in 21.
- The score of the sentence with "מוארת": 0.838 to 0.883, median 0.856. Of these sentences, 4 score at least 0.868 alone.
- The second sentence that enters the mean, in the relevant listings: median score 0.850 (the mean of two pulls a listing with one sentence on the topic down to the middle between them).

The relevant listings that came highest, and the three that came lowest:

| place | listing | score | the sentence with the planted word (score, words) | the other sentence in the mean (score) |
|---|---|---|---|---|
| 3 | gen-0178 | 0.869 | 0.871, 8 words: הדירה אינה מרוהטת בכלל וקיימת בה מוארת מדהימה! | 0.866: יש בה מחסן, ממ"ד, מקלט בבניין, מיזוג אוויר ודוד שמש מדהימים! |
| 4 | gen-0041 | 0.868 | 0.880, 2 words: הדירה מוארת. | 0.857: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 6 | gen-0049 | 0.867 | 0.883, 5 words: הדירה מרוהטת חלקית ומוארת מאוד. | 0.851: דירת 2 חדרים מדהימה בשדרות בן-גוריון בתל אביב בקומה 8 מתוך 8! |
| 9 | gen-0026 | 0.867 | 0.867, 9 words: הדירה מוארת ומשופצת בצורה מדהימה ביותר לא כדאי לפספס!! | 0.866: הדירה לא מרוהטת לחלוטין ולכן היא מדהימה ביופיה לבחירתכם האישית!! |
| 10 | gen-0142 | 0.866 | 0.868, 7 words: הדירה מוארת מאוד ואני בטוח שתאהבו אותה. | 0.864: זו דירת 1 חדרים נהדרת. |
| 150 | gen-0154 | 0.843 | 0.841, 1 words: מוארת. | 0.844: 5.5 חדרים. |
| 153 | gen-0074 | 0.841 | 0.845, 10 words: הדירה ממוקמת בקומה 2 מתוך 7 קומות בבניין והיא מוארת. | 0.837: להשכרה דירת 2.5 חדרים ברחוב איינשטיין בשכונת רמת אביב בתל אביב. |
| 161 | gen-0159 | 0.837 | 0.852, 18 words: דירת 1.5 חדרים מוארת בלב תל אביב, בשטח 42 מ"ר, מרוהטת חלקית וכוללת מעלית, מקלט בבניין ומיזוג אוויר. | 0.822: ארנונה: 970 ש"ח לחודש. |

The 12 sentences closest to the query, of any listing:

| # | score | words | listing | relevant listing | sentence |
|---|---|---|---|---|---|
| 1 | 0.891 | 2 | gen-0168 | no | הדירה מרוהטת. |
| 2 | 0.885 | 3 | gen-0195 | no | הדירה מרוהטת לחלוטין. |
| 3 | 0.883 | 5 | gen-0049 | yes | הדירה מרוהטת חלקית ומוארת מאוד. **[the planted word]** |
| 4 | 0.881 | 8 | gen-0115 | no | הדירה מגיעה עם מעלית, מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 5 | 0.880 | 3 | gen-0070 | no | הדירה ממוזגת ונגישה. |
| 6 | 0.880 | 2 | gen-0041 | yes | הדירה מוארת. **[the planted word]** |
| 7 | 0.880 | 2 | gen-0051 | yes | הדירה מוארת. **[the planted word]** |
| 8 | 0.876 | 4 | gen-0033 | no | מדובר בדירה שקטה ומשופצת. |
| 9 | 0.876 | 4 | gen-0005 | no | הדירה ממוקמת במיקום נגיש. |
| 10 | 0.875 | 13 | gen-0058 | no | הדירה מרוהטת חלקית וכוללת מעלית, מקלט בבניין, מיזוג אוויר, דוד שמש ומטבח כשר. [topic word: שמש] |
| 11 | 0.874 | 9 | gen-0101 | no | מדובר בדירה מדהימה ברמת גן בשכונת נגבה שחייבים לראות! |
| 12 | 0.873 | 6 | gen-0052 | no | בדירה יש מעלית, מיזוג אוויר וסורגים. |

- **Which sentences without the planted word scored higher?** 2 of 765 sentences without "מוארת" score above the best sentence with it (0.883), and 108 score above the median sentence with it (0.856). Of those 108, 38 hold another word of the topic.
- The most common of them: "הדירה אינה מרוהטת." (2); "הדירה שקטה." (2); "יש מעלית בבניין." (2); "הדירה בגודל 77 מ"ר ויש בה 3 חדרים." (1); "יש בה מעלית, מחסן, מיזוג אוויר, דוד שמש, מטבח כשר ויחידת הורים." (1); "שטח הדירה 89 מ"ר." (1).
- **Length.** Over all 791 sentences, the correlation between the number of words and the score is +0.25. The query has 5 words. Mean score by length:
  - 1 to 3 words: 149 sentences, mean 0.831; sentences with "מוארת" in this group: 7, mean 0.857
  - 4 to 6 words: 251 sentences, mean 0.835; sentences with "מוארת" in this group: 2, mean 0.870
  - 7 to 10 words: 252 sentences, mean 0.842; sentences with "מוארת" in this group: 12, mean 0.857
  - 11 words or more: 139 sentences, mean 0.846; sentences with "מוארת" in this group: 5, mean 0.849
- **Form.** Sentences of the form "הדירה/דירה" plus one or two words: 21, mean score 0.867, against 0.838 for all sentences. Without the planted word: 18, mean 0.865; 13 of them score above the median sentence with "מוארת".
- **Where a relevant listing lands, by the length of its sentence with "מוארת":** 1 to 3 words: 7 listings, median place 60; 4 to 6 words: 2 listings, median place 11; 7 to 10 words: 12 listings, median place 65.5; 11 words or more: 5 listings, median place 118.
- **The listings that are not relevant in the top 5:**
  - place 1, gen-0168: 8 sentences in the text (length long, tone matter_of_fact); its best two have 2 and 3 words; the feature by the answer sheet: unknown; another word of the topic in its text: שמש.
  - place 2, gen-0060: 9 sentences in the text (length long, tone terse); its best two have 6 and 3 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.
  - place 5, gen-0059: 8 sentences in the text (length long, tone matter_of_fact); its best two have 6 and 4 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.

**Why (written by hand).** The relevant listings do hold a sentence about the topic, and it does score above the median sentence, but only by 0.014. Two sentences without the planted word score above every sentence with it: "הדירה מרוהטת." (0.891) and "הדירה מרוהטת לחלוטין." (0.885). They share the shape of the query, a short statement about the apartment, and nothing of its topic.
- **Sentence wording: the main cause.** The 18 short "הדירה X." sentences without the word average 0.865, and 13 of them score above the median sentence with "מוארת" (0.856).
- **Length: a second cause.** A listing whose sentence with the word has 4 to 6 words lands at a median place of 11; with 11 words or more, at 118. The word is one fact among many in a long sentence.
- **Generation: a third.** 38 of the 108 sentences that beat the median topic sentence hold "דוד שמש", and two of the three listings that took a place in the top 5 got there with such a sentence. The feature list the writer was given puts the word "שמש" in 74 listings.

### 3. "בית מלא אור" (bright, same_root)

- Precision at 5 under the three variants: whole_text 0.20, best_sentence 0.40, top_two_mean 0.00.
- The score of place 5 (what a listing needs to enter the top 5): 0.832. The score of place 1: 0.840. The median score of all 183 listings: 0.815.
- **Does a relevant listing hold a sentence about the topic?** 26 of 26 relevant listings have a sentence with "מוארת". That sentence is the listing's best sentence for this query in 13 of them, and one of its best two in 21.
- The score of the sentence with "מוארת": 0.802 to 0.846, median 0.818. Of these sentences, 5 score at least 0.832 alone.
- The second sentence that enters the mean, in the relevant listings: median score 0.812 (the mean of two pulls a listing with one sentence on the topic down to the middle between them).

The relevant listings that came highest, and the three that came lowest:

| place | listing | score | the sentence with the planted word (score, words) | the other sentence in the mean (score) |
|---|---|---|---|---|
| 6 | gen-0041 | 0.831 | 0.846, 2 words: הדירה מוארת. | 0.816: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 16 | gen-0054 | 0.826 | 0.832, 3 words: הדירה מוארת ושקטה. | 0.819: יש בה מעלית, מיזוג אוויר, סורגים ודוד שמש. |
| 17 | gen-0112 | 0.825 | 0.815, 10 words: להשכרה דירת 1 חדרים מוארת בתל אביב בשכונת יד אליהו. (not in the best two) | 0.830: הדירה בשטח 37 מ"ר וכוללת מעלית, מחסן, ממ"ק, מיזוג אוויר, סורגים ודוד שמש.; 0.821: הדירה בלי חניה. |
| 22 | gen-0051 | 0.824 | 0.846, 2 words: הדירה מוארת. | 0.803: גודל הנכס הוא 79 מ"ר עם 3.5 חדרים. |
| 25 | gen-0032 | 0.823 | 0.813, 1 words: מוארת. (not in the best two) | 0.827: דירה להשכרה.; 0.819: ועד בית נמוך יחסית. |
| 143 | gen-0155 | 0.807 | 0.820, 9 words: דירה בתל אביב, 5 חדרים, שטח 169 מ"ר, מוארת. | 0.795: ארנונה 910 ש"ח לחודש, חניה כלולה במחיר השכירות, אין דמי תיווך. |
| 160 | gen-0159 | 0.803 | 0.819, 18 words: דירת 1.5 חדרים מוארת בלב תל אביב, בשטח 42 מ"ר, מרוהטת חלקית וכוללת מעלית, מקלט בבניין ומיזוג אוויר. | 0.788: ארנונה: 970 ש"ח לחודש. |
| 166 | gen-0074 | 0.800 | 0.804, 10 words: הדירה ממוקמת בקומה 2 מתוך 7 קומות בבניין והיא מוארת. | 0.796: להשכרה דירת 2.5 חדרים ברחוב איינשטיין בשכונת רמת אביב בתל אביב. |

The 12 sentences closest to the query, of any listing:

| # | score | words | listing | relevant listing | sentence |
|---|---|---|---|---|---|
| 1 | 0.852 | 3 | gen-0086 | no | הדירה משופצת כולה. |
| 2 | 0.850 | 3 | gen-0195 | no | הדירה מרוהטת לחלוטין. |
| 3 | 0.848 | 16 | gen-0127 | no | הדירה משופצת לחלוטין ויש בה מעלית, מחסן, מקלט בבניין, מיזוג אוויר, דוד שמש ויחידת הורים מעולה! [topic word: שמש] |
| 4 | 0.846 | 2 | gen-0041 | yes | הדירה מוארת. **[the planted word]** |
| 5 | 0.846 | 2 | gen-0051 | yes | הדירה מוארת. **[the planted word]** |
| 6 | 0.846 | 13 | gen-0058 | no | הדירה מרוהטת חלקית וכוללת מעלית, מקלט בבניין, מיזוג אוויר, דוד שמש ומטבח כשר. [topic word: שמש] |
| 7 | 0.844 | 2 | gen-0168 | no | הדירה מרוהטת. |
| 8 | 0.842 | 11 | gen-0117 | no | הדירה מרוהטת חלקית וכוללת מעלית, ממ"ד, מקלט בבניין, נגישה ודוד שמש. [topic word: שמש] |
| 9 | 0.841 | 12 | gen-0147 | no | הדירה מרוהטת חלקית וכוללת מעלית, ממ"ד, מיזוג אוויר, סורגים, נגישה ודוד שמש. [topic word: שמש] |
| 10 | 0.841 | 11 | gen-0075 | yes | הדירה מוארת וכוללת מעלית, ממ"ד, מקלט בבניין, מיזוג אוויר ודוד שמש. **[the planted word]** |
| 11 | 0.837 | 11 | gen-0090 | no | הבית כולל מעלית, ממ"ד, מקלט בבניין, מיזוג אוויר, סורגים ודוד שמש. [topic word: שמש] |
| 12 | 0.837 | 5 | gen-0049 | yes | הדירה מרוהטת חלקית ומוארת מאוד. **[the planted word]** |

- **Which sentences without the planted word scored higher?** 3 of 765 sentences without "מוארת" score above the best sentence with it (0.846), and 122 score above the median sentence with it (0.818). Of those 122, 56 hold another word of the topic.
- The most common of them: "הדירה בלי חניה." (4); "ועד בית נמוך יחסית." (2); "הדירה אינה מרוהטת." (2); "הדירה שקטה." (2); "ועד הבית משולם בנפרד." (2); "יש מעלית בבניין." (2).
- **Length.** Over all 791 sentences, the correlation between the number of words and the score is +0.17. The query has 3 words. Mean score by length:
  - 1 to 3 words: 149 sentences, mean 0.803; sentences with "מוארת" in this group: 7, mean 0.824
  - 4 to 6 words: 251 sentences, mean 0.803; sentences with "מוארת" in this group: 2, mean 0.826
  - 7 to 10 words: 252 sentences, mean 0.806; sentences with "מוארת" in this group: 12, mean 0.817
  - 11 words or more: 139 sentences, mean 0.810; sentences with "מוארת" in this group: 5, mean 0.816
- **Form.** Sentences of the form "הדירה/דירה" plus one or two words: 21, mean score 0.830, against 0.805 for all sentences. Without the planted word: 18, mean 0.828; 16 of them score above the median sentence with "מוארת".
- **Where a relevant listing lands, by the length of its sentence with "מוארת":** 1 to 3 words: 7 listings, median place 25; 4 to 6 words: 2 listings, median place 40; 7 to 10 words: 12 listings, median place 68.5; 11 words or more: 5 listings, median place 113.
- **The listings that are not relevant in the top 5:**
  - place 1, gen-0168: 8 sentences in the text (length long, tone matter_of_fact); its best two have 2 and 3 words; the feature by the answer sheet: unknown; another word of the topic in its text: שמש.
  - place 2, gen-0195: 4 sentences in the text (length medium, tone matter_of_fact); its best two have 3 and 3 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 3, gen-0086: 6 sentences in the text (length long, tone warm); its best two have 3 and 7 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 4, gen-0060: 9 sentences in the text (length long, tone terse); its best two have 3 and 6 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.
  - place 5, gen-0058: 4 sentences in the text (length medium, tone matter_of_fact); its best two have 13 and 8 words; the feature by the answer sheet: unknown; another word of the topic in its text: שמש.

**Why (written by hand).** The best sentence with the planted word, "הדירה מוארת." (0.846), is the fourth closest sentence of all. Three sentences beat it, and all three speak of something done "fully": "הדירה משופצת כולה." (0.852), "הדירה מרוהטת לחלוטין." (0.850) and a long sentence that opens "הדירה משופצת לחלוטין" (0.848).
- **Sentence wording: the main cause.** A reading, not a test: the word "מלא" in the query pulls sentences with "כולה" and "לחלוטין", and the word "אור" pulls less than that. The query also opens with "בית", not "דירה", and the scores are lower than in most of the other queries (the median sentence is 0.805).
- **The mean of two: the second cause, and here it decided the result.** gen-0041 holds "הדירה מוארת." (0.846), but its second sentence is about rooms and area (0.816), so the listing scores 0.831 and lands in place 6, 0.001 under place 5. gen-0051 holds the same sentence and lands in place 22 for the same reason. Under the best-sentence variant this query scores 0.40, not 0.00.
- **Length:** the same pattern as in query 2: 113 is the median place when the sentence with the word has 11 words or more.

### 4. "שמש נכנסת לכל החדרים" (bright, paraphrase)

- Precision at 5 under the three variants: whole_text 0.00, best_sentence 0.00, top_two_mean 0.00.
- The score of place 5 (what a listing needs to enter the top 5): 0.855. The score of place 1: 0.863. The median score of all 183 listings: 0.836.
- **Does a relevant listing hold a sentence about the topic?** 26 of 26 relevant listings have a sentence with "מוארת". That sentence is the listing's best sentence for this query in 12 of them, and one of its best two in 19.
- The score of the sentence with "מוארת": 0.818 to 0.866, median 0.834. Of these sentences, 6 score at least 0.855 alone.
- The second sentence that enters the mean, in the relevant listings: median score 0.829 (the mean of two pulls a listing with one sentence on the topic down to the middle between them).

The relevant listings that came highest, and the three that came lowest:

| place | listing | score | the sentence with the planted word (score, words) | the other sentence in the mean (score) |
|---|---|---|---|---|
| 9 | gen-0041 | 0.850 | 0.866, 2 words: הדירה מוארת. | 0.835: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 13 | gen-0178 | 0.849 | 0.844, 8 words: הדירה אינה מרוהטת בכלל וקיימת בה מוארת מדהימה! | 0.854: יש בה מחסן, ממ"ד, מקלט בבניין, מיזוג אוויר ודוד שמש מדהימים! |
| 14 | gen-0054 | 0.849 | 0.857, 3 words: הדירה מוארת ושקטה. | 0.841: יש בה מעלית, מיזוג אוויר, סורגים ודוד שמש. |
| 17 | gen-0142 | 0.848 | 0.845, 7 words: הדירה מוארת מאוד ואני בטוח שתאהבו אותה. | 0.852: זו דירת 1 חדרים נהדרת. |
| 27 | gen-0026 | 0.846 | 0.840, 9 words: הדירה מוארת ומשופצת בצורה מדהימה ביותר לא כדאי לפספס!! | 0.852: יש בה מעלית, מחסן, מיזוג אוויר, סורגים ודוד שמש!! |
| 155 | gen-0074 | 0.821 | 0.831, 10 words: הדירה ממוקמת בקומה 2 מתוך 7 קומות בבניין והיא מוארת. | 0.812: להשכרה דירת 2.5 חדרים ברחוב איינשטיין בשכונת רמת אביב בתל אביב. |
| 157 | gen-0155 | 0.820 | 0.832, 9 words: דירה בתל אביב, 5 חדרים, שטח 169 מ"ר, מוארת. | 0.809: ארנונה 910 ש"ח לחודש, חניה כלולה במחיר השכירות, אין דמי תיווך. |
| 175 | gen-0159 | 0.813 | 0.825, 18 words: דירת 1.5 חדרים מוארת בלב תל אביב, בשטח 42 מ"ר, מרוהטת חלקית וכוללת מעלית, מקלט בבניין ומיזוג אוויר. | 0.800: ארנונה: 970 ש"ח לחודש. |

The 12 sentences closest to the query, of any listing:

| # | score | words | listing | relevant listing | sentence |
|---|---|---|---|---|---|
| 1 | 0.873 | 6 | gen-0059 | no | בדירה יש מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 2 | 0.872 | 6 | gen-0060 | no | הדירה כוללת מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 3 | 0.870 | 3 | gen-0086 | no | הדירה משופצת כולה. |
| 4 | 0.868 | 8 | gen-0115 | no | הדירה מגיעה עם מעלית, מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 5 | 0.866 | 7 | gen-0186 | no | הדירה כוללת מיזוג אוויר וסורגים בכל החלונות. |
| 6 | 0.866 | 3 | gen-0195 | no | הדירה מרוהטת לחלוטין. |
| 7 | 0.866 | 2 | gen-0041 | yes | הדירה מוארת. **[the planted word]** |
| 8 | 0.866 | 2 | gen-0051 | yes | הדירה מוארת. **[the planted word]** |
| 9 | 0.865 | 2 | gen-0168 | no | הדירה מרוהטת. |
| 10 | 0.864 | 2 | gen-0140 | no | הדירה משופצת. |
| 11 | 0.862 | 8 | gen-0019 | no | הדירה כוללת מעלית, מחסן, מיזוג אוויר ודוד שמש. [topic word: שמש] |
| 12 | 0.862 | 3 | gen-0070 | no | הדירה ממוזגת ונגישה. |

- **Which sentences without the planted word scored higher?** 6 of 765 sentences without "מוארת" score above the best sentence with it (0.866), and 214 score above the median sentence with it (0.834). Of those 214, 62 hold another word of the topic.
- The most common of them: "הדירה בלי חניה." (4); "החניה כלולה במחיר השכירות." (3); "4 חדרים." (2); "קומה 1 מתוך 2." (2); "3 חדרים." (2); "דירת 1 חדרים בתל אביב." (2).
- **Length.** Over all 791 sentences, the correlation between the number of words and the score is +0.16. The query has 4 words. Mean score by length:
  - 1 to 3 words: 149 sentences, mean 0.819; sentences with "מוארת" in this group: 7, mean 0.841
  - 4 to 6 words: 251 sentences, mean 0.822; sentences with "מוארת" in this group: 2, mean 0.848
  - 7 to 10 words: 252 sentences, mean 0.826; sentences with "מוארת" in this group: 12, mean 0.836
  - 11 words or more: 139 sentences, mean 0.828; sentences with "מוארת" in this group: 5, mean 0.830
- **Form.** Sentences of the form "הדירה/דירה" plus one or two words: 21, mean score 0.849, against 0.824 for all sentences. Without the planted word: 18, mean 0.846; 15 of them score above the median sentence with "מוארת".
- **Where a relevant listing lands, by the length of its sentence with "מוארת":** 1 to 3 words: 7 listings, median place 86; 4 to 6 words: 2 listings, median place 40; 7 to 10 words: 12 listings, median place 93; 11 words or more: 5 listings, median place 101.
- **The listings that are not relevant in the top 5:**
  - place 1, gen-0168: 8 sentences in the text (length long, tone matter_of_fact); its best two have 2 and 4 words; the feature by the answer sheet: unknown; another word of the topic in its text: שמש.
  - place 2, gen-0060: 9 sentences in the text (length long, tone terse); its best two have 6 and 3 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.
  - place 3, gen-0059: 8 sentences in the text (length long, tone matter_of_fact); its best two have 6 and 4 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.
  - place 4, gen-0086: 6 sentences in the text (length long, tone warm); its best two have 3 and 4 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 5, gen-0187: 8 sentences in the text (length long, tone broker); its best two have 3 and 4 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: none.

**Why (written by hand).** This is the only query that fails under all three variants. The two closest sentences of all are "בדירה יש מיזוג אוויר ודוד שמש." (0.873) and "הדירה כוללת מיזוג אוויר ודוד שמש." (0.872): the query says "שמש", and the only "שמש" in the corpus is the sun boiler.
- **Generation: the main cause.** "דוד שמש" is in 74 of 183 listings, and 62 of the 214 sentences that beat the median sentence with "מוארת" hold it. Two of the five listings in the top 5 got there with such a sentence.
- **Sentence wording: the second cause.** The query shares no word and no root with "מוארת". The topic lift is 0.011, the sentences separate at 0.73 and the listings at 0.55, close to no signal. "הדירה כוללת מיזוג אוויר וסורגים בכל החלונות." (0.866) scores like the best sentence with the planted word: a reading, "בכל החלונות" answers "לכל החדרים".
- **Not the cause:** a missing sentence. All 26 relevant listings hold a sentence with the word, and 6 of those sentences alone score at least as much as place 5.

### 5. "דירה שלא חשוך בה באמצע היום" (bright, paraphrase)

- Precision at 5 under the three variants: whole_text 0.00, best_sentence 0.20, top_two_mean 0.20.
- The score of place 5 (what a listing needs to enter the top 5): 0.867. The score of place 1: 0.880. The median score of all 183 listings: 0.847.
- **Does a relevant listing hold a sentence about the topic?** 26 of 26 relevant listings have a sentence with "מוארת". That sentence is the listing's best sentence for this query in 12 of them, and one of its best two in 23.
- The score of the sentence with "מוארת": 0.835 to 0.875, median 0.846. Of these sentences, 3 score at least 0.867 alone.
- The second sentence that enters the mean, in the relevant listings: median score 0.843 (the mean of two pulls a listing with one sentence on the topic down to the middle between them).

The relevant listings that came highest, and the three that came lowest:

| place | listing | score | the sentence with the planted word (score, words) | the other sentence in the mean (score) |
|---|---|---|---|---|
| 2 | gen-0184 | 0.869 | 0.860, 6 words: יש לי דירה מוארת ושקטה בגבעתיים. | 0.877: חשוב לי לציין שהדירה בלי חניה. |
| 7 | gen-0112 | 0.865 | 0.845, 10 words: להשכרה דירת 1 חדרים מוארת בתל אביב בשכונת יד אליהו. | 0.886: הדירה בלי חניה. |
| 17 | gen-0041 | 0.861 | 0.875, 2 words: הדירה מוארת. | 0.848: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. |
| 18 | gen-0178 | 0.861 | 0.864, 8 words: הדירה אינה מרוהטת בכלל וקיימת בה מוארת מדהימה! | 0.857: יש בה מחסן, ממ"ד, מקלט בבניין, מיזוג אוויר ודוד שמש מדהימים! |
| 25 | gen-0054 | 0.859 | 0.872, 3 words: הדירה מוארת ושקטה. | 0.847: דירה מדהימה להשכרה בגבעתיים בשכונת שינקין ברחוב ויצמן! |
| 160 | gen-0074 | 0.837 | 0.835, 10 words: הדירה ממוקמת בקומה 2 מתוך 7 קומות בבניין והיא מוארת. | 0.839: להשכרה דירת 2.5 חדרים ברחוב איינשטיין בשכונת רמת אביב בתל אביב. |
| 166 | gen-0154 | 0.834 | 0.836, 1 words: מוארת. | 0.832: דמי תיווך: חודש שכירות אחד. |
| 174 | gen-0159 | 0.831 | 0.850, 18 words: דירת 1.5 חדרים מוארת בלב תל אביב, בשטח 42 מ"ר, מרוהטת חלקית וכוללת מעלית, מקלט בבניין ומיזוג אוויר. | 0.812: ארנונה: 970 ש"ח לחודש. |

The 12 sentences closest to the query, of any listing:

| # | score | words | listing | relevant listing | sentence |
|---|---|---|---|---|---|
| 1 | 0.886 | 3 | gen-0023 | no | הדירה בלי חניה. |
| 2 | 0.886 | 3 | gen-0059 | no | הדירה בלי חניה. |
| 3 | 0.886 | 3 | gen-0112 | yes | הדירה בלי חניה. |
| 4 | 0.886 | 3 | gen-0104 | no | הדירה בלי חניה. |
| 5 | 0.882 | 6 | gen-0134 | no | הדירה בלי חניה ואין דמי תיווך. |
| 6 | 0.881 | 4 | gen-0033 | no | מדובר בדירה שקטה ומשופצת. |
| 7 | 0.880 | 3 | gen-0053 | no | הדירה לא מרוהטת. |
| 8 | 0.880 | 4 | gen-0008 | no | הדירה אינה מרוהטת ומשופצת. |
| 9 | 0.878 | 3 | gen-0188 | no | מדובר בדירה שקטה. |
| 10 | 0.878 | 3 | gen-0050 | no | הדירה אינה מרוהטת. |
| 11 | 0.878 | 3 | gen-0196 | no | הדירה אינה מרוהטת. |
| 12 | 0.877 | 6 | gen-0184 | yes | חשוב לי לציין שהדירה בלי חניה. |

- **Which sentences without the planted word scored higher?** 14 of 765 sentences without "מוארת" score above the best sentence with it (0.875), and 190 score above the median sentence with it (0.846). Of those 190, 44 hold another word of the topic.
- The most common of them: "הדירה בלי חניה." (4); "דירת 1 חדרים בתל אביב." (2); "הדירה אינה מרוהטת." (2); "הדירה שקטה." (2); "יש מעלית בבניין." (2); "מוצעת להשכרה דירה בתל אביב." (2).
- **Length.** Over all 791 sentences, the correlation between the number of words and the score is +0.19. The query has 6 words. Mean score by length:
  - 1 to 3 words: 149 sentences, mean 0.833; sentences with "מוארת" in this group: 7, mean 0.852
  - 4 to 6 words: 251 sentences, mean 0.832; sentences with "מוארת" in this group: 2, mean 0.861
  - 7 to 10 words: 252 sentences, mean 0.837; sentences with "מוארת" in this group: 12, mean 0.848
  - 11 words or more: 139 sentences, mean 0.842; sentences with "מוארת" in this group: 5, mean 0.845
- **Form.** Sentences of the form "הדירה/דירה" plus one or two words: 21, mean score 0.873, against 0.835 for all sentences. Without the planted word: 18, mean 0.873; 18 of them score above the median sentence with "מוארת".
- **Where a relevant listing lands, by the length of its sentence with "מוארת":** 1 to 3 words: 7 listings, median place 70; 4 to 6 words: 2 listings, median place 25.5; 7 to 10 words: 12 listings, median place 69; 11 words or more: 5 listings, median place 145.
- **The listings that are not relevant in the top 5:**
  - place 1, gen-0059: 8 sentences in the text (length long, tone matter_of_fact); its best two have 3 and 4 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.
  - place 3, gen-0196: 4 sentences in the text (length medium, tone matter_of_fact); its best two have 3 and 5 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 4, gen-0023: 7 sentences in the text (length medium, tone terse); its best two have 3 and 5 words; the feature by the answer sheet: unknown; another word of the topic in its text: שמש.
  - place 5, gen-0060: 9 sentences in the text (length long, tone terse); its best two have 2 and 3 words; the feature by the answer sheet: true, the word kept out of the text; another word of the topic in its text: שמש.

**Why (written by hand).** The four closest sentences are the same sentence in four listings: "הדירה בלי חניה." (0.886). After them come "הדירה בלי חניה ואין דמי תיווך." (0.882), "הדירה לא מרוהטת." (0.880) and "הדירה אינה מרוהטת ומשופצת." (0.880). 14 sentences without the planted word score above the best sentence with it (0.875).
- **Sentence wording: the cause.** The query says what the apartment is not ("שלא חשוך"), and what comes back is other things an apartment is without. The form lift is among the highest of the 15 queries (+0.036), four times the topic lift (+0.009). A reading: the model matches the negation and the word "דירה", not the darkness. That embeddings handle negation badly is known; this corpus has no negated planted word, so this is the first place the measurement shows it, from the side of the query.
- **The one hit is partly for the wrong reason.** gen-0184 is in place 2 with "חשוב לי לציין שהדירה בלי חניה." (0.877) as its best sentence; its sentence with "מוארת" is second (0.860). The relevant gen-0112 came seventh, lifted by "הדירה בלי חניה." (0.886).
- **Generation:** the plan gives the writer a few fixed wordings for a cost that is not charged, so the same short negative sentences repeat across listings ("הדירה בלי חניה." 4 times, "אין חניה צמודה." 4 times, "אין דמי תיווך." 6 times).

### 13. "אחרי שיפוץ מלא" (renovated, same_root)

- Precision at 5 under the three variants: whole_text 0.40, best_sentence 0.20, top_two_mean 0.40.
- The score of place 5 (what a listing needs to enter the top 5): 0.845. The score of place 1: 0.854. The median score of all 183 listings: 0.825.
- **Does a relevant listing hold a sentence about the topic?** 35 of 35 relevant listings have a sentence with "משופצת". That sentence is the listing's best sentence for this query in 17 of them, and one of its best two in 25.
- The score of the sentence with "משופצת": 0.797 to 0.866, median 0.826. Of these sentences, 3 score at least 0.845 alone.
- The second sentence that enters the mean, in the relevant listings: median score 0.825 (the mean of two pulls a listing with one sentence on the topic down to the middle between them).

The relevant listings that came highest, and the three that came lowest:

| place | listing | score | the sentence with the planted word (score, words) | the other sentence in the mean (score) |
|---|---|---|---|---|
| 4 | gen-0086 | 0.846 | 0.866, 3 words: הדירה משופצת כולה. | 0.826: הנכס כולל 5 חדרים. |
| 5 | gen-0140 | 0.845 | 0.855, 2 words: הדירה משופצת. | 0.836: מוצעת להשכרה דירה בתל אביב. |
| 7 | gen-0070 | 0.844 | 0.838, 4 words: הדירה שלי גם משופצת. | 0.849: הדירה ממוזגת ונגישה. |
| 9 | gen-0023 | 0.843 | 0.842, 1 words: משופצת. | 0.843: הדירה בלי חניה. |
| 12 | gen-0101 | 0.841 | 0.829, 5 words: המקום שקטה ומשופצת בצורה מושלמת. (not in the best two) | 0.843: החניה כלולה במחיר השכירות.; 0.838: ועד הבית משולם בנפרד. |
| 171 | gen-0121 | 0.812 | 0.808, 11 words: הדירה ממוקמת בקומה 4 מתוך 8 קומות בבניין והיא מרוהטת ומשופצת. (not in the best two) | 0.815: דירת 3 חדרים להשכרה ברמת גן ברחוב תרצה.; 0.808: השכירות לא כוללת את הוועד. |
| 176 | gen-0200 | 0.807 | 0.804, 15 words: להשכרה דירת 4 חדרים משופצת בשכונת לב תל אביב ברחוב אלנבי, בשטח של 98 מ"ר. | 0.810: הדירה נמצאת בקומה 5 מתוך 8 קומות בבניין. |
| 180 | gen-0111 | 0.805 | 0.816, 20 words: הדירה שלי ברמת גן במתחם הבורסה היא בן 2 חדרים, משופצת ובשטח של 46 מ"ר בקומת קרקע מתוך 3 קומות. | 0.793: הוועד עולה 820 ש"ח לחודש והארנונה 690 ש"ח לחודש. |

The 12 sentences closest to the query, of any listing:

| # | score | words | listing | relevant listing | sentence |
|---|---|---|---|---|---|
| 1 | 0.866 | 3 | gen-0086 | yes | הדירה משופצת כולה. **[the planted word]** |
| 2 | 0.860 | 2 | gen-0051 | no | הדירה מוארת. |
| 3 | 0.860 | 2 | gen-0041 | no | הדירה מוארת. |
| 4 | 0.859 | 3 | gen-0195 | no | הדירה מרוהטת לחלוטין. |
| 5 | 0.857 | 2 | gen-0168 | no | הדירה מרוהטת. |
| 6 | 0.855 | 2 | gen-0140 | yes | הדירה משופצת. **[the planted word]** |
| 7 | 0.851 | 16 | gen-0127 | yes | הדירה משופצת לחלוטין ויש בה מעלית, מחסן, מקלט בבניין, מיזוג אוויר, דוד שמש ויחידת הורים מעולה! **[the planted word]** |
| 8 | 0.850 | 2 | gen-0032 | no | דירה להשכרה. |
| 9 | 0.850 | 3 | gen-0195 | no | ועד בית צנוע. |
| 10 | 0.849 | 3 | gen-0070 | yes | הדירה ממוזגת ונגישה. |
| 11 | 0.849 | 3 | gen-0054 | no | הדירה מוארת ושקטה. |
| 12 | 0.848 | 13 | gen-0058 | no | הדירה מרוהטת חלקית וכוללת מעלית, מקלט בבניין, מיזוג אוויר, דוד שמש ומטבח כשר. |

- **Which sentences without the planted word scored higher?** 0 of 756 sentences without "משופצת" score above the best sentence with it (0.866), and 224 score above the median sentence with it (0.826). Of those 224, 0 hold another word of the topic.
- The most common of them: "אין דמי תיווך." (6); "רמת גן." (4); "הדירה בלי חניה." (4); "אין חניה צמודה." (4); "החניה כלולה במחיר השכירות." (3); "דוד שמש." (3).
- **Length.** Over all 791 sentences, the correlation between the number of words and the score is -0.29. The query has 3 words. Mean score by length:
  - 1 to 3 words: 149 sentences, mean 0.829; sentences with "משופצת" in this group: 9, mean 0.844
  - 4 to 6 words: 251 sentences, mean 0.820; sentences with "משופצת" in this group: 6, mean 0.835
  - 7 to 10 words: 252 sentences, mean 0.816; sentences with "משופצת" in this group: 8, mean 0.815
  - 11 words or more: 139 sentences, mean 0.817; sentences with "משופצת" in this group: 12, mean 0.820
- **Form.** Sentences of the form "הדירה/דירה" plus one or two words: 21, mean score 0.847, against 0.820 for all sentences. Without the planted word: 18, mean 0.847; 18 of them score above the median sentence with "משופצת".
- **Where a relevant listing lands, by the length of its sentence with "משופצת":** 1 to 3 words: 9 listings, median place 22; 4 to 6 words: 6 listings, median place 27.5; 7 to 10 words: 8 listings, median place 124.5; 11 words or more: 12 listings, median place 124.
- **The listings that are not relevant in the top 5:**
  - place 1, gen-0195: 4 sentences in the text (length medium, tone matter_of_fact); its best two have 3 and 3 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 2, gen-0168: 8 sentences in the text (length long, tone matter_of_fact); its best two have 2 and 3 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.
  - place 3, gen-0032: 9 sentences in the text (length long, tone terse); its best two have 2 and 1 words; the feature by the answer sheet: unknown; another word of the topic in its text: none.

**Why (written by hand).** Here the closest sentence of all is a sentence with the planted word, "הדירה משופצת כולה." (0.866), and no sentence without the word beats it. The failure is in the rest of the relevant listings: the median sentence with "משופצת" scores 0.826, only 0.007 above the median of all sentences, and only 3 of the 35 score as much as place 5.
- **Length: the main cause.** 20 of the 35 sentences with the word have 7 words or more, and their listings land at a median place of 124. The 15 listings with a shorter sentence land at a median place of 22 to 28. The query has 3 words, and it is the only failure where shorter sentences score higher in general (correlation -0.29).
- **Sentence wording: the second cause.** The places in the top 5 that went to listings that are not relevant went to pairs of short generic sentences: "הדירה מרוהטת לחלוטין." with "ועד בית צנוע.", "הדירה מרוהטת." with "יש מעלית בבניין.", and "דירה להשכרה." with "מוארת.". None holds a word about renovation. A reading: "מלא" again brings "לחלוטין".
- **Generation:** in 12 of the 35 texts "משופצת" is one fact inside a sentence of 11 words or more (for example "להשכרה דירת 4 חדרים משופצת בשכונת לב תל אביב ברחוב אלנבי, בשטח של 98 מ"ר."). That is how a real listing reads, and it is the case one vector per sentence handles worst.
- **A field would answer this query:** `details.condition` (finding 8).

