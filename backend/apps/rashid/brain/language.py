"""
Rashid's reply language (owner rule: Arabic and English at equal quality).

- The reply follows the language of the user's message: more Arabic letters than Latin letters is Arabic.
- Egyptian, Gulf or other colloquial Arabic is answered in clear Modern Standard Arabic.
- A message with no letters (a number, an emoji, "?") follows the UI language setting, then English.

Every fixed text Rashid can show (greetings, fallbacks, limits, errors) lives here in both languages. The
Arabic is written for Arabic readers, not translated word by word.
"""
from __future__ import annotations

import re

_AR = re.compile(r"[\u0621-\u064A\u0671-\u06D3]")
_LATIN = re.compile(r"[A-Za-z]")


def detect(text: str, ui_language: str = "") -> str:
    ar, latin = len(_AR.findall(text or "")), len(_LATIN.findall(text or ""))
    if ar == 0 and latin == 0:
        return "ar" if (ui_language or "")[:2] == "ar" else "en"
    return "ar" if ar >= latin else "en"


def reply_directive(language: str) -> str:
    """Added to the model prompt each turn, after any stored dialect setting, so it wins."""
    if language == "ar":
        return ("\n\nLANGUAGE: The user wrote in Arabic. Reply only in clear Modern Standard Arabic (فصحى مبسطة), "
                "even if the user wrote in Egyptian, Gulf or another dialect. Keep job titles, company names and "
                "tool names as they are. Do not mix English sentences into the reply.")
    return "\n\nLANGUAGE: The user wrote in English. Reply only in English."


TEXTS = {
    "daily_limit": {
        "en": "You have used today's message limit. Please try again tomorrow.",
        "ar": "لقد استنفدت حد الرسائل لهذا اليوم. يُرجى المحاولة غدًا.",
    },
    "server_busy": {
        "en": "The service is busy right now. Please try again in a few minutes.",
        "ar": "الخدمة مشغولة الآن. يُرجى المحاولة بعد دقائق.",
    },
    "technical_error": {
        "en": "Something went wrong on our side. Please try again in a few minutes.",
        "ar": "حدث خطأ تقني من جهتنا. يُرجى المحاولة بعد دقائق.",
    },
    "fallback_greeting": {
        "en": "Hello! I'm Rashid, your career advisor. How can I help you today?",
        "ar": "مرحبًا! أنا رشيد، مستشارك المهني. كيف أستطيع مساعدتك اليوم؟",
    },
    "fallback_cv": {
        "en": "I can help you improve your CV. Upload it and I will review it in detail.",
        "ar": "أستطيع مساعدتك في تحسين سيرتك الذاتية. ارفعها وسأراجعها لك بالتفصيل.",
    },
    "fallback_interview": {
        "en": "Preparing for the interview matters. Tell me the role and the company and I will give you tailored tips.",
        "ar": "الاستعداد للمقابلة مهم. أخبرني بالوظيفة والشركة وسأقدّم لك نصائح تناسبك.",
    },
    "fallback_job": {
        "en": "I can help you find a suitable job. Tell me your field and your experience.",
        "ar": "أستطيع مساعدتك في العثور على وظيفة مناسبة. أخبرني بمجالك وخبراتك.",
    },
    "fallback_general": {
        "en": "I'm here to help with any career question. What are you working on?",
        "ar": "أنا هنا لمساعدتك في أي سؤال مهني. ما الذي تعمل عليه الآن؟",
    },
    "greeting_returning": {
        "en": "Welcome back! How can I help you today?",
        "ar": "أهلًا بعودتك! كيف أستطيع مساعدتك اليوم؟",
    },
    "greeting_new": {
        "en": "Hello! I'm Rashid, your career advisor. Let me get to know you so I can help you better. "
              "What is your current role or field?",
        "ar": "مرحبًا! أنا رشيد، مستشارك المهني. دعني أتعرّف إليك لأساعدك بشكل أفضل. ما وظيفتك الحالية أو مجالك؟",
    },
    "no_user_context": {
        "en": "No details about the user yet.",
        "ar": "لا توجد معلومات مفصلة عن المستخدم بعد.",
    },
}


def text(key: str, language: str) -> str:
    entry = TEXTS[key]
    return entry["ar" if language == "ar" else "en"]
