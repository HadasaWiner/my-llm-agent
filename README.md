# סוכן ניטור חדשות מניות

סוכן שורת פקודה שמחפש חדשות על מניות, מסנן כפילויות ורעש, מדרג כל ידיעה לפי מהותיות וכותב דוח קצר עם מקור לכל טענה. סוכן בודק עובר על הדוח לפני שהוא מוצג, ושום קובץ לא נשמר בלי אישור `[Y/N]`.

הסוכן **אינו** נותן המלצות קנייה או מכירה, אינו חוזה מחירים ואינו מבצע עסקאות.

## הרצה מהירה (Windows)

1. להוריד את `agent.exe` מ-**Releases**.
2. להעתיק את `.env.example` לקובץ בשם `.env` באותה תיקייה, ולמלא את `OPENROUTER_API_KEY` (חובה) ואת `LANGSMITH_API_KEY` (לניטור הריצות).
3. לפתוח טרמינל בתיקייה ולהריץ `agent.exe --check` לבדיקת החיבורים.
4. להריץ `agent.exe` ולשאול, למשל: `מה חדש ב-NVDA וב-MSFT?`

הקובץ אינו חתום דיגיטלית, ולכן Windows עשוי להציג אזהרת SmartScreen.

### הרצה מהקוד

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -m agent.cli
```

נדרש Python 3.11 ומעלה.

## שימוש

| קלט | מה קורה |
| --- | --- |
| `מה חדש ב-NVDA?` | דוח על מניה אחת. אפשר גם באנגלית, והתשובה בשפת השאלה |
| `תסכם חדשות לפי watchlist.txt` | קריאת רשימת מניות מקובץ `.txt` או `.csv`, עד 10 מניות |
| `help` או `?` | מדריך קצר |
| `check` | בדיקת OpenRouter, מקור החדשות ו-LangSmith |
| `recheck` | הרצה חוזרת של השאלה האחרונה |
| `export talk.txt` | ייצוא תקציר השיחה לקובץ טקסט |
| `rtl on` | תיקון כיוון, אם העברית מוצגת הפוך בחלון |
| `exit` | יציאה |

בזמן הריצה מודפסים הנוד הנוכחי וההחלטה שלו. בסוף כל משימה מוצגים הטוקנים, העלות בפועל והעלות התיאורטית.

## ארכיטקטורה

הסוכן בנוי ב-LangGraph.

```mermaid
flowchart TD
    START([START]) --> IG[Input_Guard]
    IG -- נחסם --> E([END])
    IG --> SG[Scope_Gate]
    SG -- מחוץ לתחום --> E
    SG --> R[Resolve]
    R -- לא ברור --> C[/Clarify: שאלה למשתמש/]
    C --> IG
    C -- אין תשובה --> E
    R --> W[Web_Search]
    W -- המקור לא זמין --> E
    W --> RR[Relevance_Router]
    RR -- אין חדשות --> E
    RR --> SW[Severity_Worker]
    SW --> RW[Report_Writer]
    RW --> EV[Evaluator]
    EV -- נפסל: משוב --> RW
    EV --> OG[Output_Guard]
    OG -- הפרה --> E
    OG --> H[/Human_Approval: Y/N/]
    H -- N --> E
    H -- Y --> S[Save_Report]
    S --> E
```

| נוד | סוג | תפקיד |
| --- | --- | --- |
| Input_Guard | קוד | אורך, ניסיונות injection ובקשת סודות. נחסם לפני קריאה למודל |
| Scope_Gate | LLM | האם השאלה בתחום, וחילוץ שמות המניות |
| Resolve | קוד ו-LLM | שם חברה לסימול: קודם טבלה, ורק אחר כך מודל |
| Clarify | HITL | שאלת הבהרה. התשובה עוברת שוב ב-Input_Guard |
| Web_Search | כלי | Google News RSS, ואם הוא לא זמין Yahoo Finance RSS |
| Relevance_Router | LLM | סינון כפילויות ורעש |
| Severity_Worker | LLM | דירוג high / medium / low עם נימוק |
| Report_Writer | LLM | כתיבה רק מתוך הידיעות שנמצאו |
| Evaluator | קוד ו-LLM | דיוק, שלמות ופורמט. שתי טיוטות לכל היותר, ואחריהן הדוח מוצג עם אזהרה |
| Output_Guard | קוד | לכל טענה יש מקור קיים, ואין המלצת השקעה |
| Human_Approval | HITL | `interrupt` ושאלת `[Y/N]` |
| Save_Report | קוד | כתיבת קובץ, בלי לדרוס דוח קיים |

החלטות עיקריות:

- לכל קריאת LLM יש prompt ומחלקת Pydantic משלה (`agent/schemas.py`). מודל שלא תומך ב-structured output מקבל את הסכמה ב-prompt, עם ניסיון חוזר.
- הקישורים, התאריכים ודרגות המהותיות בדוח מודפסים מהקוד ולא נכתבים על ידי המודל, ולכן אי אפשר להמציא קישור.
- טקסט של כתבות נשלח למודל כמידע בלבד, בתוך בלוק מסומן שאי אפשר לסגור מבפנים.
- מקור החדשות הוא רכיב שאפשר להחליף (`NewsSource` בתוך `agent/tools.py`).
- הסוכן משתמש בתעודות של מערכת ההפעלה, כדי לעבוד גם מאחורי סינון אינטרנט.

| קובץ | תוכן |
| --- | --- |
| `agent/graph.py` | הגרף, הקצוות והלוגים |
| `agent/nodes.py` | הנודים, ה-prompts וכללי ה-Guardrails |
| `agent/tools.py` | מקורות חדשות, קריאת קובץ מניות ושמירה |
| `agent/cli.py` | ממשק שורת הפקודה |
| `agent/llm.py`, `agent/pricing.py` | חיבור ל-OpenRouter, שימוש ועלויות |
| `agent/schemas.py`, `agent/messages.py`, `agent/config.py` | סכמות, טקסטים והגדרות |

## Evals

```
python -m evals.scope_eval
python -m evals.cost_eval
python -m evals.compare_models
```

| קובץ | מה נמדד |
| --- | --- |
| `scope_eval.py` | אחוז הסירובים הנכונים ב-8 שאלות מחוץ לתחום, ועוד 4 שאלות ביקורת שאסור לסרב להן |
| `cost_eval.py` | עלות לכל שלב ועלות כוללת בשלוש משימות, למודל חינמי ולמודל בתשלום |
| `compare_models.py` | זמן, עלות, וציון 1–5 לאיכות ולאמינות משופט LLM קבוע, לפי `evals/rubric.md` |

- התוצאות נשמרות כ-CSV תחת `evals/results/`. כישלון נרשם ככישלון ולא מוסתר.
- כל המודלים מקבלים את אותן ידיעות, שנשמרות בהרצה הראשונה ב-`evals/data/news_snapshot.json`. לרענון: `--refresh-news`.
- עלות בפועל היא מה ש-OpenRouter מדווח. עלות תיאורטית של מודל חינמי מחושבת לפי הגרסה המקבילה בתשלום, והעמודה `priced_by` מציינת לפי איזה מודל.
- הבדיקות מציגות כל נוד בזמן אמת. עצירה עם Ctrl+C שומרת את מה שהסתיים בקובץ שמסומן `PARTIAL`.
- אפשר להחליף מודלים עם `--models`. רשימת המודלים החינמיים ב-OpenRouter משתנה לעיתים קרובות.

## בדיקות ובנייה

```
pip install -r requirements-dev.txt
python -m pytest
pyinstaller --onefile --console --name agent run_agent.py
```

הבדיקות רצות בלי רשת ובלי מפתחות, מול מודל מדומה. הן בודקות את הקוד; את איכות המודלים בודקים ה-Evals.

`.github/workflows/build.yml` בונה את `agent.exe` על Windows ומריץ עליו בדיקת עשן. דחיפת תג כמו `v1.0.0` יוצרת גם Release.

## מגבלות

- הדוח נשען על כותרות ותקצירים מה-RSS, לא על הטקסט המלא של הכתבות.
- החיפוש מכסה את שבעת הימים האחרונים, ובעיקר מניות שנסחרות בארה"ב.
- כשהמעקב ב-LangSmith פעיל, השאלות והדוחות נשלחים לשם. לכיבוי: `LANGSMITH_TRACING=false`.
- המידע אינו ייעוץ השקעות.
