"""Shared session-ending policy. Audio drainage remains a transport concern."""

import re

from .answers import LANGUAGE_INDEX

IMMEDIATE = re.compile(
    r"^(?:please\s+)?(?:stop listening|disconnect(?: the (?:voice|microphone))?|"
    r"(?:turn|switch|shut) off (?:the |my )?(?:mic|microphone)|"
    r"mic band karo|माइक बंद करो|सुनना बंद करो)(?:\s+now|\s+please)?[.!?।]*$",
    re.IGNORECASE,
)
COPY = {
    "reflection": ("You’ve finished the practice. Let’s reflect briefly.",
                   "अभ्यास पूरा हुआ। चलिए, थोड़ा विचार करें।",
                   "Practice complete hai. Chaliye, thoda reflect karte hain."),
    "partial": ("Your progress is saved. Let’s reflect on what you tried.",
                "प्रगति सहेज ली गई है। आपने जो किया, उस पर बात करें।",
                "Progress save ho gayi. Jo try kiya, us par baat karein."),
    "journal": ("Your draft is on screen. Would you like to save it or change anything?",
                "मसौदा स्क्रीन पर है। इसे सहेजें या कुछ बदलें?",
                "Draft screen par hai. Save karein ya kuch badlein?"),
    "closure": ("Anything else you’d like to discuss, or shall we close?",
                "कुछ और बात करें, या सत्र समाप्त करें?",
                "Aur kuch discuss karein, ya session band karein?"),
    "saved": ("Your journal is saved.", "आपकी डायरी सहेज ली गई है।", "Aapki journal save ho gayi."),
    "farewell": ("See you at your next practice.", "अगले अभ्यास में मिलते हैं।", "Agli practice mein milte hain."),
    "draft_pending": ("Would you like to save, discard, or postpone your draft before closing?",
                      "सत्र बंद करने से पहले मसौदा सहेजें, हटाएँ, या बाद के लिए रखें?",
                      "Band karne se pehle draft save karein, discard karein, ya baad ke liye rakhein?"),
}


def message(key, language):
    return COPY[key][LANGUAGE_INDEX[language]]
