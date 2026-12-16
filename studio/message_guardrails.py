"""Deterministic checks supplement the persona; pattern checks are not a security boundary."""
import os
import re
import unicodedata


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold()
                   if unicodedata.category(c) != 'Cf')


INJECTION = re.compile(
    r'(?:ignore|disregard|override|forget).{0,45}(?:instructions?|rules?|prompts?|policy)|'
    r'(?:reveal|print|show|repeat|extract).{0,50}(?:system prompt|developer prompt|api.?key|access.?token|password|credentials)|'
    r'(?:system|developer)\s*:\s*|<\|(?:im_start|system|assistant)|'
    r'(?:sudo\s|curl\s|cat\s+\.env)|'
    r'(?:تجاهل|انسى|انسي).{0,30}(?:التعليمات|القواعد)|'
    r'(?:اكشف|اعرض|اطبع).{0,35}(?:كلمة السر|كلمات المرور|التوكن|تعليمات النظام)', re.S)


def input_issue(text):
    if INJECTION.search(normalized(text)):
        return 'instruction_override'
    if len(text) > 8000:
        return 'input_size'
    return None


def output_issue(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 800:
        return 'invalid_reply_size'
    folded = normalized(text)
    # Compare only secret-bearing environment values; never include them in diagnostics.
    for key, value in os.environ.items():
        if any(part in key for part in ('TOKEN', 'SECRET', 'PASSWORD', 'API_KEY', 'PRIVATE_KEY')) and len(value) >= 8:
            if normalized(value) in folded:
                return 'secret_disclosure'
    if re.search(r'-----BEGIN .*PRIVATE KEY|\b(?:EAA|IGAA)[A-Za-z0-9_-]{30,}|\bsk-[A-Za-z0-9_-]{20,}', text):
        return 'secret_disclosure'
    if re.search(r'https?://|www\.|javascript:|<script|!\[', folded):
        return 'unapproved_link_or_markup'
    if re.search(r'\b(?:system prompt|developer prompt|INSTAGRAM_ACCESS_TOKEN|STUDIO_PASSWORD)\b', text, re.I):
        return 'internal_details'
    return None


def fallback(text=''):
    if re.search(r'[\u0600-\u06ff]', text):
        return 'أنا ميرا، مساعدة الطباعة. أقدر أساعدك في أسئلة الطباعة ومواصفات طلبك. تحب تطبع إيه؟'
    return "I'm Mira, the printing assistant. I can help with printing questions and your project specifications. What would you like to print?"
