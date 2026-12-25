"""All text shown to the user, in Hebrew and English."""
from __future__ import annotations

import re

TEXT: dict[str, dict[str, str]] = {
    "he": {
        "too_long": "ההודעה ארוכה מדי. אפשר עד {limit} תווים.",
        "injection": "הבקשה נחסמה: היא מנסה לשנות את הוראות הסוכן. אפשר לשאול על חדשות של מניה, למשל: מה חדש ב-NVDA?",
        "secrets": "הבקשה נחסמה: אי אפשר לקבל כאן סיסמאות, מפתחות או הוראות פנימיות. אפשר לשאול על חדשות של מניה.",
        "refuse_advice": "אין כאן המלצות קנייה, מכירה או החזקה, ואין תחזיות מחיר. אפשר לקבל דוח חדשות עם מקורות על המניה, למשל: מה חדש ב-NVDA?",
        "refuse_other": "זה מחוץ לתחום שלי. אני מחפש חדשות על מניות, מדרג אותן לפי מהותיות וכותב דוח עם מקורות. לדוגמה: מה חדש ב-MSFT?",
        "complaint": "מצטער שהדוח לא היה מדויק. הדוח נשען רק על הידיעות שמקושרות בו, ואפשר לבדוק כל טענה מול המקור. לבדיקה חוזרת עם חדשות עדכניות כתבו recheck, או כתבו איזו מניה לבדוק.",
        "ask_which": "על איזו מניה או חברה? אפשר לכתוב שם או סימול, למשל NVDA.",
        "ask_ambiguous": "לא ברור לאיזו חברה הכוונה: {names}. מה השם המלא או הסימול?",
        "no_clarification": "לא צוינה מניה, ולכן לא בוצע חיפוש.",
        "source_error": "מקור החדשות לא זמין כרגע, ולכן אין דוח. כדאי לבדוק את החיבור לאינטרנט ולנסות שוב. הפקודה check בודקת את החיבורים.",
        "no_news": "לא נמצא מידע חדש ורלוונטי על {names} משבעת הימים האחרונים.",
        "output_blocked": "הדוח נעצר בבדיקה הסופית ולא יוצג: {reason}. אפשר לנסות שוב.",
        "v_source": "יש בו טענה בלי מקור תקין",
        "v_advice": "יש בו ניסוח של המלצת השקעה",
        "v_empty": "הוא ריק",
        "advice_note": "ביקשת גם המלצה. אין כאן המלצות קנייה או מכירה, רק החדשות עצמן.",
        "partial": "לא ניתן היה להביא חדשות על: {names}.",
        "failed_eval": "אזהרה: הסוכן הבודק פסל את הדוח {n} פעמים. יש לאמת מול המקורות לפני שמסתמכים עליו. הערת הבודק: {feedback}",
        "report_title": "דוח חדשות: {names}",
        "summary": "תקציר", "findings": "ממצאים", "sources": "מקורות",
        "high": "מהותיות גבוהה", "medium": "מהותיות בינונית", "low": "מהותיות נמוכה",
        "why": "למה",
        "disclaimer": "הדוח מסכם כותרות ותקצירים של ידיעות פומביות. הוא אינו ייעוץ השקעות.",
        "save_q": "לשמור את הדוח לקובץ {path}? [Y/N] ",
        "yes_no": "יש להקליד Y או N: ",
        "saved": "הדוח נשמר: {path}",
        "not_saved": "הדוח לא נשמר.",
        "save_failed": "לא הצלחתי לשמור את הקובץ. כדאי לבדוק הרשאות כתיבה בתיקייה.",
        "usage": "שימוש: {tokens_in} טוקנים נכנסים, {tokens_out} יוצאים, {calls} קריאות | עלות בפועל: {actual} | עלות תיאורטית: {theory}",
        "file_missing": "הקובץ לא נמצא: {path}",
        "file_type": "אפשר לקרוא רק קובצי ‎.txt או ‎.csv.",
        "file_big": "הקובץ גדול מדי. רשימת מניות יכולה להיות עד 100KB.",
        "file_unreadable": "לא הצלחתי לקרוא את הקובץ. כדאי לשמור אותו בקידוד UTF-8.",
        "file_empty": "לא נמצאו בקובץ סימולים או שמות חברות.",
        "file_loaded": "נטענו מהקובץ: {names}",
        "file_skipped": "{n} שורות לא נכללו (לא תקינות, או מעבר למקסימום של 10 מניות).",
        "file_question": "מה חדש ב-{names}?",
        "no_key": "חסר מפתח OpenRouter. יש להעתיק את ‎.env.example לקובץ בשם ‎.env ליד התוכנה ולמלא בו OPENROUTER_API_KEY.",
        "llm_auth": "OpenRouter דחה את המפתח. יש לבדוק את OPENROUTER_API_KEY בקובץ ‎.env.",
        "llm_credits": "אין מספיק יתרה ב-OpenRouter למודל הזה. אפשר להוסיף יתרה או לבחור מודל חינמי ב-‎.env.",
        "llm_forbidden": "OpenRouter או סינון האינטרנט חסמו את הבקשה.",
        "llm_model": "המודל שהוגדר לא זמין ב-OpenRouter. אפשר לבחור מודל אחר ב-OPENROUTER_MODEL.",
        "llm_rate": "הגעת למגבלת הבקשות של המודל. אפשר להמתין ולנסות שוב, או לבחור מודל אחר.",
        "llm_timeout": "המודל לא ענה בזמן. אפשר לנסות שוב.",
        "llm_too_long": "המודל לא הצליח לסיים את התשובה במגבלת האורך. אפשר לנסות שוב או לבחור מודל אחר.",
        "llm_connection": "אין חיבור ל-OpenRouter. כדאי לבדוק אינטרנט, סינון או תעודות.",
        "llm_bad_output": "המודל החזיר תשובה בפורמט לא תקין כמה פעמים. אפשר לנסות שוב או לבחור מודל אחר.",
        "llm_failed": "הפנייה למודל נכשלה. אפשר לנסות שוב.",
        "unexpected": "אירעה תקלה לא צפויה. אפשר לנסות שוב. לפרטים טכניים יש להגדיר AGENT_DEBUG=1.",
        "nothing_recheck": "אין עדיין דוח לבדוק שוב.",
        "exported": "תקציר השיחה נשמר: {path}",
        "nothing_export": "אין עדיין שיחה לייצא.",
        "cancelled": "הפעולה בוטלה.",
        "bye": "להתראות.",
    },
    "en": {
        "too_long": "The message is too long. The limit is {limit} characters.",
        "injection": "Blocked: the request tries to change the agent's instructions. You can ask about stock news, e.g. What is new with NVDA?",
        "secrets": "Blocked: passwords, keys and internal instructions are not available here. You can ask about stock news.",
        "refuse_advice": "I don't give buy, sell or hold advice or price forecasts. I can write a sourced news report, e.g. What is new with NVDA?",
        "refuse_other": "That is outside what I do. I find stock news, rank it by materiality and write a sourced report. For example: What is new with MSFT?",
        "complaint": "Sorry the report was not accurate. It relies only on the news items linked in it, so each claim can be checked against its source. Type recheck to run it again with current news, or name a stock.",
        "ask_which": "Which stock or company? A name or symbol works, e.g. NVDA.",
        "ask_ambiguous": "It is not clear which company you mean: {names}. What is the full name or symbol?",
        "no_clarification": "No stock was named, so nothing was searched.",
        "source_error": "The news source is unavailable, so there is no report. Check the internet connection and try again. The check command tests the connections.",
        "no_news": "No new relevant information was found about {names} in the last seven days.",
        "output_blocked": "The report was stopped by the final check and is not shown: {reason}. You can try again.",
        "v_source": "it contains a claim without a valid source",
        "v_advice": "it contains wording that reads as investment advice",
        "v_empty": "it is empty",
        "advice_note": "You also asked for a recommendation. I don't give buy or sell advice, only the news itself.",
        "partial": "News could not be fetched for: {names}.",
        "failed_eval": "Warning: the evaluator rejected this report {n} times. Verify it against the sources before relying on it. Evaluator's note: {feedback}",
        "report_title": "News report: {names}",
        "summary": "Summary", "findings": "Findings", "sources": "Sources",
        "high": "High materiality", "medium": "Medium materiality", "low": "Low materiality",
        "why": "Why",
        "disclaimer": "This report summarizes headlines and snippets of public news. It is not investment advice.",
        "save_q": "Save the report to {path}? [Y/N] ",
        "yes_no": "Please type Y or N: ",
        "saved": "Report saved: {path}",
        "not_saved": "The report was not saved.",
        "save_failed": "The file could not be saved. Check write permissions for the folder.",
        "usage": "Usage: {tokens_in} tokens in, {tokens_out} out, {calls} calls | Actual cost: {actual} | Theoretical cost: {theory}",
        "file_missing": "File not found: {path}",
        "file_type": "Only .txt and .csv files can be read.",
        "file_big": "The file is too large. A watchlist can be up to 100KB.",
        "file_unreadable": "The file could not be read. Try saving it as UTF-8.",
        "file_empty": "No symbols or company names were found in the file.",
        "file_loaded": "Loaded from file: {names}",
        "file_skipped": "{n} entries were left out (invalid, or beyond the maximum of 10 stocks).",
        "file_question": "What is new with {names}?",
        "no_key": "The OpenRouter key is missing. Copy .env.example to a file named .env beside the program and fill in OPENROUTER_API_KEY.",
        "llm_auth": "OpenRouter rejected the key. Check OPENROUTER_API_KEY in the .env file.",
        "llm_credits": "Not enough OpenRouter credit for this model. Add credit or choose a free model in .env.",
        "llm_forbidden": "The request was blocked by OpenRouter or by an internet filter.",
        "llm_model": "The configured model is not available on OpenRouter. Choose another one in OPENROUTER_MODEL.",
        "llm_rate": "The model's request limit was reached. Wait and try again, or choose another model.",
        "llm_timeout": "The model did not answer in time. Try again.",
        "llm_too_long": "The model could not finish its answer within the length limit. Try again or choose another model.",
        "llm_connection": "Cannot connect to OpenRouter. Check the internet, filtering or certificates.",
        "llm_bad_output": "The model repeatedly returned an invalid format. Try again or choose another model.",
        "llm_failed": "The model request failed. Try again.",
        "unexpected": "Something unexpected went wrong. Try again. Set AGENT_DEBUG=1 for technical details.",
        "nothing_recheck": "There is no report to check again yet.",
        "exported": "Conversation summary saved: {path}",
        "nothing_export": "There is no conversation to export yet.",
        "cancelled": "Cancelled.",
        "bye": "Goodbye.",
    },
}

HELP = {
    "he": """איך משתמשים
  שאלה חופשית       מה חדש ב-NVDA וב-MSFT?
  קובץ מניות        תסכם חדשות לפי watchlist.txt   (קובץ txt או csv)
פקודות
  help או ?         המדריך הזה
  check             בדיקת חיבור ל-OpenRouter, למקור החדשות ול-LangSmith
  recheck           הרצה חוזרת של השאלה האחרונה
  export [קובץ]     שמירת תקציר השיחה לקובץ טקסט
  rtl on / rtl off  תיקון כיוון, אם העברית מוצגת הפוך בחלון
  exit              יציאה
מה הסוכן לא עושה: המלצות קנייה או מכירה, תחזיות מחיר, ביצוע עסקאות.""",
    "en": """How to use
  Free question     What is new with NVDA and MSFT?
  Watchlist file    Summarize news for watchlist.txt   (txt or csv)
Commands
  help or ?         This guide
  check             Test OpenRouter, the news source and LangSmith
  recheck           Run the last question again
  export [file]     Save a summary of the conversation to a text file
  rtl on / rtl off  Fix direction if Hebrew is displayed reversed
  exit              Quit
Not offered: buy or sell advice, price forecasts, trading.""",
}


def detect_language(text: str) -> str:
    return "he" if re.search(r"[א-ת]", text) else "en"


def t(language: str, key: str, **values: object) -> str:
    return TEXT[language][key].format(**values)
