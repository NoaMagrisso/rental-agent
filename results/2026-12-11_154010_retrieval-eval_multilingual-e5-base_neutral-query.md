# Retrieval measurement against the planted words

183 listings, 15 queries, k = 5.

### All queries

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.45 | 0.08 | 0.70 |
| best_sentence | 0.44 | 0.08 | 0.64 |
| top_two_mean | 0.56 | 0.10 | 0.76 |

### Queries of kind: exact

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.93 | 0.16 | 1.00 |
| best_sentence | 0.73 | 0.13 | 1.00 |
| top_two_mean | 0.87 | 0.15 | 1.00 |

### Queries of kind: paraphrase

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.20 | 0.03 | 0.59 |
| best_sentence | 0.33 | 0.06 | 0.54 |
| top_two_mean | 0.47 | 0.08 | 0.77 |

### Queries of kind: same_root

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.47 | 0.08 | 0.67 |
| best_sentence | 0.40 | 0.07 | 0.57 |
| top_two_mean | 0.50 | 0.09 | 0.62 |

### Feature: bright

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.28 | 0.05 | 0.39 |
| best_sentence | 0.28 | 0.05 | 0.40 |
| top_two_mean | 0.24 | 0.05 | 0.42 |

### Feature: quiet

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.64 | 0.12 | 1.00 |
| best_sentence | 0.72 | 0.13 | 0.80 |
| top_two_mean | 0.80 | 0.15 | 1.00 |

### Feature: renovated

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.44 | 0.06 | 0.72 |
| best_sentence | 0.32 | 0.05 | 0.73 |
| top_two_mean | 0.64 | 0.09 | 0.85 |

### Every query: precision at 5

| feature | kind | query | chance | whole_text | best_sentence | top_two_mean |
|---|---|---|---|---|---|---|
| bright | exact | דירה מוארת | 0.14 | 0.80 | 0.60 | 0.60 |
| bright | same_root | דירה עם הרבה אור טבעי | 0.14 | 0.40 | 0.20 | 0.40 |
| bright | same_root | בית מלא אור | 0.14 | 0.20 | 0.40 | 0.00 |
| bright | paraphrase | שמש נכנסת לכל החדרים | 0.14 | 0.00 | 0.00 | 0.00 |
| bright | paraphrase | דירה שלא חשוך בה באמצע היום | 0.14 | 0.00 | 0.20 | 0.20 |
| quiet | exact | דירה שקטה | 0.15 | 1.00 | 1.00 | 1.00 |
| quiet | same_root | דירה שלווה, שאפשר לישון בה בשקט | 0.15 | 0.80 | 1.00 | 1.00 |
| quiet | same_root | רחוב שקט בלי תנועה | 0.15 | 0.80 | 0.40 | 0.60 |
| quiet | paraphrase | מקום רגוע בלי רעש מהרחוב | 0.15 | 0.40 | 0.80 | 0.80 |
| quiet | paraphrase | בלי רעש של מכוניות ושכנים | 0.15 | 0.20 | 0.40 | 0.60 |
| renovated | exact | דירה משופצת | 0.19 | 1.00 | 0.60 | 1.00 |
| renovated | same_root | דירה שעברה שיפוץ לאחרונה | 0.19 | 0.20 | 0.20 | 0.60 |
| renovated | same_root | אחרי שיפוץ מלא | 0.19 | 0.40 | 0.20 | 0.40 |
| renovated | paraphrase | הכל חדש אחרי חידוש יסודי | 0.19 | 0.20 | 0.40 | 0.60 |
| renovated | paraphrase | מטבח ואמבטיה חדשים, במצב מצוין | 0.19 | 0.40 | 0.20 | 0.60 |

## With and without the neutral-query subtraction

Neutral query: "דירה", encoded like any query. With the subtraction, every sentence (and every whole text) loses its score for the neutral query before a listing's best sentences are picked.

| variant | subtraction | precision at 5 | MRR | different listings in the top 5 (of 75 places) |
|---|---|---|---|---|
| whole_text | no | 0.45 | 0.70 | 32 |
| whole_text | yes | 0.41 | 0.47 | 32 |
| best_sentence | no | 0.44 | 0.64 | 33 |
| best_sentence | yes | 0.40 | 0.58 | 46 |
| top_two_mean | no | 0.56 | 0.76 | 32 |
| top_two_mean | yes | 0.45 | 0.69 | 35 |

### Precision at 5 by kind of query

| variant | subtraction | exact | paraphrase | same_root |
|---|---|---|---|---|
| whole_text | no | 0.93 | 0.20 | 0.47 |
| whole_text | yes | 0.87 | 0.20 | 0.40 |
| best_sentence | no | 0.73 | 0.33 | 0.40 |
| best_sentence | yes | 1.00 | 0.20 | 0.30 |
| top_two_mean | no | 0.87 | 0.47 | 0.50 |
| top_two_mean | yes | 1.00 | 0.33 | 0.30 |

### Every query: precision at 5, without → with the subtraction

| feature | kind | query | whole_text | best_sentence | top_two_mean |
|---|---|---|---|---|---|
| bright | exact | דירה מוארת | 0.80 → 0.80 | 0.60 → 1.00 | 0.60 → 1.00 |
| bright | same_root | דירה עם הרבה אור טבעי | 0.40 → 0.20 | 0.20 → 0.00 | 0.40 → 0.20 |
| bright | same_root | בית מלא אור | 0.20 → 0.20 | 0.40 → 0.00 | 0.00 → 0.00 |
| bright | paraphrase | שמש נכנסת לכל החדרים | 0.00 → 0.00 | 0.00 → 0.00 | 0.00 → 0.00 |
| bright | paraphrase | דירה שלא חשוך בה באמצע היום | 0.00 → 0.20 | 0.20 → 0.00 | 0.20 → 0.20 |
| quiet | exact | דירה שקטה | 1.00 → 1.00 | 1.00 → 1.00 | 1.00 → 1.00 |
| quiet | same_root | דירה שלווה, שאפשר לישון בה בשקט | 0.80 → 0.80 | 1.00 → 1.00 | 1.00 → 0.80 |
| quiet | same_root | רחוב שקט בלי תנועה | 0.80 → 0.60 | 0.40 → 0.60 | 0.60 → 0.40 |
| quiet | paraphrase | מקום רגוע בלי רעש מהרחוב | 0.40 → 0.40 | 0.80 → 0.20 | 0.80 → 0.40 |
| quiet | paraphrase | בלי רעש של מכוניות ושכנים | 0.20 → 0.40 | 0.40 → 0.20 | 0.60 → 0.40 |
| renovated | exact | דירה משופצת | 1.00 → 0.80 | 0.60 → 1.00 | 1.00 → 1.00 |
| renovated | same_root | דירה שעברה שיפוץ לאחרונה | 0.20 → 0.40 | 0.20 → 0.20 | 0.60 → 0.20 |
| renovated | same_root | אחרי שיפוץ מלא | 0.40 → 0.20 | 0.20 → 0.00 | 0.40 → 0.20 |
| renovated | paraphrase | הכל חדש אחרי חידוש יסודי | 0.20 → 0.20 | 0.40 → 0.20 | 0.60 → 0.40 |
| renovated | paraphrase | מטבח ואמבטיה חדשים, במצב מצוין | 0.40 → 0.00 | 0.20 → 0.60 | 0.60 → 0.60 |
