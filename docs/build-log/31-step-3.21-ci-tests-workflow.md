# Build log: step 3.21, the tests run on GitHub Actions

Part of the build log. The top file is `docs/build-log.md` (status, planned work, open questions).

## ‏צעד 3.21: ‏CI: הטסטים רצים ב-GitHub Actions בכל push וב-pull request (2026-12-12)‏

‏**מה עשיתי.** הוספתי `.github/workflows/tests.yml`: ‏`ubuntu-latest`, ‏Python 3.14 (אותה גרסה כמו אצלי, 3.14.4), ‏cache של pip, התקנה של `requirements.txt` בלבד, והרצה של `python -m pytest` עם אפשרויות ברירת המחדל מ-`pytest.ini`. ‏`permissions: contents: read`, ‏`timeout-minutes: 10`, וכל action מוצמד לגרסה ראשית (`checkout@v4`, ‏`setup-python@v5`). אין secrets, אין משתני סביבה ואין קריאה למודל.‏

‏**למה.** כל כלל בפרויקט נבדק בטסט, ו-CI מוכיח שהם עוברים גם על מחשב נקי, בלי הקבצים שמחוץ ל-git (`cache/`, ‏`index/`, ‏`runs/`, ‏`visits/`, ‏`.env`).‏

‏**מה בדקתי.** (1) אף טסט לא צריך את `torch` או את `sentence-transformers`: ‏`embeddings.e5_encoder` מייבא אותם רק בתוך הפונקציה, ורק `eval_retrieval.py` (סקריפט, לא טסט) קורא לה; הטסטים משתמשים ב-`tests/fake_encoder.py`. ‏(2) ‏`pytest.importorskip` ב-`llm_client` וב-`mcp` לא ידלגו, כי `google-genai` ו-`mcp` ב-`requirements.txt`. (3) בשכפול נקי של המאגר (כמו ב-CI, בלי קבצים שמחוץ ל-git) עברו 1,846 טסטים, וטסט אחד (`subprocess`) לא נבחר. (4) אצלי בתיקייה הרגילה טסט אחד נכשל: ‏`test_the_default_run_touches_neither_the_run_log_nor_the_daily_count_of_the_agent` בודק שהקובץ `runs/e2e-eval-runs.jsonl` לא קיים, והוא קיים אצלי מההרצה האמיתית של סט ה-e2e (תיקיית `runs/` מחוץ ל-git). זה מצב מקומי, לא באג; ב-CI הקובץ לא קיים.‏

‏**מה דחיתי.** מטריצה של כמה גרסאות Python: צעד ש-CI לא צריך היום. התקנת `requirements-embeddings.txt`: כבדה, ואין טסט שצריך אותה.‏

‏**מה לא נראה.** ה-workflow לא רץ ב-GitHub עדיין, ולכן לא ראיתי שהגרסה 3.14 זמינה ב-runner ושהטסטים עוברים על Linux (הבדיקה שלי הייתה על Windows). אחרי ה-push אבדוק את הריצה הראשונה.‏
