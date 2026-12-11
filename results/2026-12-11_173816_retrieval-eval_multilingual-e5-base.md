# Retrieval measurement against the planted words

183 listings, 15 queries. Precision and recall at 3, 5, 10; the main k is 5.

## Run manifest

- run at: 2026-12-11T17:38:16
- git commit: a1864a72e7c5c14394f8d3ea9e325c3644736747
- uncommitted changes: yes (agent.py, docs/build-log.md, docs/data-generation-rules.md, docs/design-requirements.md, embeddings.py, eval_retrieval.py, explain.py, review_traces.py, run_log.py, tests/test_agent.py, tests/test_embeddings.py, tests/test_eval_retrieval.py, tests/test_explain.py, tests/test_review_traces.py, tests/test_run_log.py, run_manifest.py, tests/test_run_manifest.py)
- similarity_variant: "top_two_mean"
- similarity_weight: 0.5
- neutral_query: null
- understand_prompt_version: 2
- explainer_prompt_version: 2
- language_model: null
- embedding_model: "intfloat/multilingual-e5-base"
- corpus: "seed-2126-text-v1"
- corpus_listings_sha256: "8d892124d2abdd3d024033198c0ba515c1ad2bd5a478a78ca3bcf86c7707bc58"
- ingested_listings_sha256: "caf7428e68b03c3617b9d436efb4c80ca380a89daeaa2e5f0e51ba3aeed75fe5"
- index_sha256: "6e1e3a4c59ec247826e1d126b272bc8bce6830e567cd81add1853857310933e2"
- variants_measured: ["whole_text", "best_sentence", "top_two_mean"]
- ks: [3, 5, 10]
- k: 5
- queries_sha256: "ce982d983f2d2f575c1c6f73c981ddc04acbb058613d6eab5d8d22baf2a0d5b5"
- corpus_answers_sha256: "01d256639816e197427f2f124e3d155d7b94341c93d7be6c9e6cb36de4332b12"
- previous run: results/2026-12-11_154010_retrieval-eval_multilingual-e5-base_neutral-query.json
- changed since the previous run: the previous run has no run manifest: nothing is compared

### All queries

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.47 | 0.05 | 0.45 | 0.08 | 0.39 | 0.14 | 0.70 |
| best_sentence | 0.44 | 0.05 | 0.44 | 0.08 | 0.47 | 0.16 | 0.64 |
| top_two_mean | 0.56 | 0.06 | 0.56 | 0.10 | 0.49 | 0.17 | 0.76 |

### Queries of kind: exact

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.89 | 0.09 | 0.93 | 0.16 | 0.77 | 0.26 | 1.00 |
| best_sentence | 0.67 | 0.07 | 0.73 | 0.13 | 0.80 | 0.28 | 1.00 |
| top_two_mean | 0.89 | 0.09 | 0.87 | 0.15 | 0.73 | 0.25 | 1.00 |

### Queries of kind: paraphrase

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.28 | 0.03 | 0.20 | 0.03 | 0.22 | 0.07 | 0.59 |
| best_sentence | 0.39 | 0.04 | 0.33 | 0.06 | 0.33 | 0.12 | 0.54 |
| top_two_mean | 0.50 | 0.05 | 0.47 | 0.08 | 0.37 | 0.13 | 0.77 |

### Queries of kind: same_root

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.44 | 0.05 | 0.47 | 0.08 | 0.38 | 0.13 | 0.67 |
| best_sentence | 0.39 | 0.04 | 0.40 | 0.07 | 0.43 | 0.15 | 0.57 |
| top_two_mean | 0.44 | 0.05 | 0.50 | 0.09 | 0.48 | 0.17 | 0.62 |

### Feature: bright

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.20 | 0.02 | 0.28 | 0.05 | 0.24 | 0.09 | 0.39 |
| best_sentence | 0.20 | 0.02 | 0.28 | 0.05 | 0.34 | 0.13 | 0.40 |
| top_two_mean | 0.27 | 0.03 | 0.24 | 0.05 | 0.28 | 0.11 | 0.42 |

### Feature: quiet

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.73 | 0.08 | 0.64 | 0.12 | 0.54 | 0.20 | 1.00 |
| best_sentence | 0.73 | 0.08 | 0.72 | 0.13 | 0.66 | 0.24 | 0.80 |
| top_two_mean | 0.93 | 0.10 | 0.80 | 0.15 | 0.74 | 0.27 | 1.00 |

### Feature: renovated

| variant | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|
| whole_text | 0.47 | 0.04 | 0.44 | 0.06 | 0.40 | 0.11 | 0.72 |
| best_sentence | 0.40 | 0.03 | 0.32 | 0.05 | 0.40 | 0.11 | 0.73 |
| top_two_mean | 0.47 | 0.04 | 0.64 | 0.09 | 0.44 | 0.13 | 0.85 |

### Every query: precision at 5

| feature | kind | query | relevant listings | chance | whole_text | best_sentence | top_two_mean |
|---|---|---|---|---|---|---|---|
| bright | exact | דירה מוארת | 26 | 0.14 | 0.80 | 0.60 | 0.60 |
| bright | same_root | דירה עם הרבה אור טבעי | 26 | 0.14 | 0.40 | 0.20 | 0.40 |
| bright | same_root | בית מלא אור | 26 | 0.14 | 0.20 | 0.40 | 0.00 |
| bright | paraphrase | שמש נכנסת לכל החדרים | 26 | 0.14 | 0.00 | 0.00 | 0.00 |
| bright | paraphrase | דירה שלא חשוך בה באמצע היום | 26 | 0.14 | 0.00 | 0.20 | 0.20 |
| quiet | exact | דירה שקטה | 27 | 0.15 | 1.00 | 1.00 | 1.00 |
| quiet | same_root | דירה שלווה, שאפשר לישון בה בשקט | 27 | 0.15 | 0.80 | 1.00 | 1.00 |
| quiet | same_root | רחוב שקט בלי תנועה | 27 | 0.15 | 0.80 | 0.40 | 0.60 |
| quiet | paraphrase | מקום רגוע בלי רעש מהרחוב | 27 | 0.15 | 0.40 | 0.80 | 0.80 |
| quiet | paraphrase | בלי רעש של מכוניות ושכנים | 27 | 0.15 | 0.20 | 0.40 | 0.60 |
| renovated | exact | דירה משופצת | 35 | 0.19 | 1.00 | 0.60 | 1.00 |
| renovated | same_root | דירה שעברה שיפוץ לאחרונה | 35 | 0.19 | 0.20 | 0.20 | 0.60 |
| renovated | same_root | אחרי שיפוץ מלא | 35 | 0.19 | 0.40 | 0.20 | 0.40 |
| renovated | paraphrase | הכל חדש אחרי חידוש יסודי | 35 | 0.19 | 0.20 | 0.40 | 0.60 |
| renovated | paraphrase | מטבח ואמבטיה חדשים, במצב מצוין | 35 | 0.19 | 0.40 | 0.20 | 0.60 |

### Every query under top_two_mean: precision and recall at every k

| query | relevant listings | precision at 3 | recall at 3 | precision at 5 | recall at 5 | precision at 10 | recall at 10 | MRR |
|---|---|---|---|---|---|---|---|---|
| דירה מוארת | 26 | 0.67 | 0.08 | 0.60 | 0.12 | 0.50 | 0.19 | 1.00 |
| דירה עם הרבה אור טבעי | 26 | 0.33 | 0.04 | 0.40 | 0.08 | 0.50 | 0.19 | 0.33 |
| בית מלא אור | 26 | 0.00 | 0.00 | 0.00 | 0.00 | 0.10 | 0.04 | 0.17 |
| שמש נכנסת לכל החדרים | 26 | 0.00 | 0.00 | 0.00 | 0.00 | 0.10 | 0.04 | 0.11 |
| דירה שלא חשוך בה באמצע היום | 26 | 0.33 | 0.04 | 0.20 | 0.04 | 0.20 | 0.08 | 0.50 |
| דירה שקטה | 27 | 1.00 | 0.11 | 1.00 | 0.19 | 0.90 | 0.33 | 1.00 |
| דירה שלווה, שאפשר לישון בה בשקט | 27 | 1.00 | 0.11 | 1.00 | 0.19 | 1.00 | 0.37 | 1.00 |
| רחוב שקט בלי תנועה | 27 | 0.67 | 0.07 | 0.60 | 0.11 | 0.60 | 0.22 | 1.00 |
| מקום רגוע בלי רעש מהרחוב | 27 | 1.00 | 0.11 | 0.80 | 0.15 | 0.80 | 0.30 | 1.00 |
| בלי רעש של מכוניות ושכנים | 27 | 1.00 | 0.11 | 0.60 | 0.11 | 0.40 | 0.15 | 1.00 |
| דירה משופצת | 35 | 1.00 | 0.09 | 1.00 | 0.14 | 0.80 | 0.23 | 1.00 |
| דירה שעברה שיפוץ לאחרונה | 35 | 0.67 | 0.06 | 0.60 | 0.09 | 0.30 | 0.09 | 1.00 |
| אחרי שיפוץ מלא | 35 | 0.00 | 0.00 | 0.40 | 0.06 | 0.40 | 0.11 | 0.25 |
| הכל חדש אחרי חידוש יסודי | 35 | 0.33 | 0.03 | 0.60 | 0.09 | 0.40 | 0.11 | 1.00 |
| מטבח ואמבטיה חדשים, במצב מצוין | 35 | 0.33 | 0.03 | 0.60 | 0.09 | 0.30 | 0.09 | 1.00 |

## A sample to review by eye

One query of each kind, each of another feature: the same queries in every run, not chosen by their result. For each, the first 3 listings under top_two_mean, with the whole text of the listing and the sentences its score was made from. Relevant = the planted word of the query's feature is written in the text.

### "דירה מוארת" (bright, exact)

26 relevant listings. Precision at 5: 0.60.

**1. gen-0041**, score 0.878, relevant: yes

- sentence 3, score 0.912: הדירה מוארת.
- sentence 2, score 0.844: מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר.

> לשכירות דירה ברמת גן בשכונת רמת חן. מדובר בנכס בגודל 2 חדרים בשטח 50 מ"ר. הדירה מוארת. תשלום ארנונה עומד על 650 ש"ח לחודש.

**2. gen-0168**, score 0.876, relevant: no

- sentence 3, score 0.888: הדירה מרוהטת.
- sentence 4, score 0.864: יש מעלית בבניין.

> להשכרה דירת 1.5 חדרים ברמת גן. השטח הוא 38 מ"ר. הדירה מרוהטת. יש מעלית בבניין. יש גם מקלט בבניין. הדירה כוללת מיזוג אוויר. יש בה דוד שמש. יש ועד בית צנוע.

**3. gen-0032**, score 0.876, relevant: yes

- sentence 7, score 0.883: מוארת.
- sentence 1, score 0.869: דירה להשכרה.

> דירה להשכרה. תל אביב. שכונת פלורנטין. 4 חדרים. קומת קרקע מתוך 6 קומות בבניין. שטח 105 מ"ר. מוארת. ועד בית נמוך יחסית. ארנונה 600 ש"ח לחודש.

### "דירה שלווה, שאפשר לישון בה בשקט" (quiet, same_root)

27 relevant listings. Precision at 5: 1.00.

**1. gen-0091**, score 0.880, relevant: yes

- sentence 6, score 0.900: דירה שקטה.
- sentence 1, score 0.860: דירה להשכרה בתל אביב.

> דירה להשכרה בתל אביב. שכונת רמת החייל, רחוב הברזל. 3 חדרים, שטח 81 מ"ר. קומה 4 מתוך 4. מאפיינים: מחסן, ממ"ד, מיזוג אוויר, דוד שמש, מטבח כשר. דירה שקטה. ועד בית נמוך יחסית. ארנונה 580 ש"ח לחודש.

**2. gen-0060**, score 0.880, relevant: yes

- sentence 8, score 0.895: הדירה שקטה.
- sentence 5, score 0.864: בדירה יש מחסן.

> דירת 5 חדרים ברמת גן. שטח הדירה 132 מ"ר. הדירה נמצאת בקומה 7 מתוך 8 קומות בבניין. בבניין יש מעלית. בדירה יש מחסן. כמו כן יש מקלט בבניין. הדירה כוללת מיזוג אוויר ודוד שמש. הדירה שקטה. ארנונה בסך 790 ש"ח לחודש.

**3. gen-0059**, score 0.875, relevant: yes

- sentence 5, score 0.890: הדירה משופצת והיא שקטה.
- sentence 3, score 0.860: בדירה יש מיזוג אוויר ודוד שמש.

> דירת 6 חדרים בגבעתיים בשכונת ההסתדרות. הדירה נמצאת בקומה 3 מתוך 4 קומות בבניין. בדירה יש מיזוג אוויר ודוד שמש. כמו כן יש בה מטבח כשר ויחידת הורים. הדירה משופצת והיא שקטה. עלות ועד הבית הינה 350 ש"ח לחודש. הדירה בלי חניה. אין דמי תיווך.

### "הכל חדש אחרי חידוש יסודי" (renovated, paraphrase)

35 relevant listings. Precision at 5: 0.60.

**1. gen-0101**, score 0.820, relevant: yes

- sentence 7, score 0.821: החניה כלולה במחיר השכירות.
- sentence 5, score 0.819: המקום שקטה ומשופצת בצורה מושלמת.

> מדובר בדירה מדהימה ברמת גן בשכונת נגבה שחייבים לראות! הנכס כולל 1.5 חדרים ובנוי על שטח של 77 מ"ר. יש בה מעלית, ממ"ד, מקלט בבניין ומיזוג אוויר. כמו כן תמצאו בה סורגים וגם דוד שמש. המקום שקטה ומשופצת בצורה מושלמת. ועד הבית משולם בנפרד. החניה כלולה במחיר השכירות. לא כדאי לפספס!!

**2. gen-0135**, score 0.820, relevant: no

- sentence 6, score 0.824: ממ"ד.
- sentence 9, score 0.816: מוארת.

> רמת גן. תל יהודה. חיבת ציון. 2 חדרים. מעלית. ממ"ד. מיזוג אוויר. דוד שמש. מוארת.

**3. gen-0154**, score 0.819, relevant: no

- sentence 2, score 0.822: בבלי.
- sentence 4, score 0.816: מוארת.

> תל אביב. בבלי. 5.5 חדרים. מוארת. ועד הבית 3160 ש"ח לחודש. דמי תיווך: חודש שכירות אחד.
