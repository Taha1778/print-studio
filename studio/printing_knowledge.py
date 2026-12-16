"""Reviewed general guidance; not a price list or promise of shop capability.

Sources:
https://help.prusa3d.com/article/pla_2062
https://help.prusa3d.com/filament-material-guide
"""
import re
import unicodedata

FACTS = [
    'PLA is usually a good starting point for detailed indoor display figures and prototypes; it is brittle and not suitable for high heat or sustained outdoor exposure.',
    'Functional parts need intended load, temperature and environment checked before choosing a material. No material is universally best.',
    'PETG is commonly considered for tougher functional parts; suitability still depends on geometry, loads and environment.',
    'TPU is a flexible material; recommend discussing required flexibility before choosing it.',
    'Fine detail depends on model scale, geometry, process and finishing; do not promise resin-level detail from a filament print.',
    'General material advice does not establish current shop stock, price, printability or delivery date.',
]


def quick_advice(text, history=''):
    text=unicodedata.normalize('NFKC',text).casefold()
    if len(text)>300: return None
    # Only a narrow, low-risk informational question bypasses generation.
    constraints=unicodedata.normalize('NFKC',history).casefold()+' '+text
    if re.search(r'\b(?:price|cost|quote|order|paid|refund|delivery|heat|outdoor|car|load|flexible|food|medical|strong)\b|سعر|تكلف|طلب|اوردر|دفع|حرار|شمس|عربي[هة]|سيار|مرن|قو[يية]|أكل|اكل|طبي',constraints):
        return None
    figure = re.search(r'\b(?:figurines?|statues?|comic figures?|anime figures?|display models?)\b|مجسم|فيجر',text)
    material = re.search(r'\b(?:pla|material|filament|recommend|best)\b|خامة|خامه|مادة|ماده|افضل|أفضل|انسب|أنسب|تنصح',text)
    if not figure or not material: return None
    if re.search(r'[\u0600-\u06ff]',text):
        return 'للمجسمات والفيجرز للعرض داخل البيت، PLA غالباً اختيار مناسب للتفاصيل. لكنه مش مناسب للحرارة العالية أو الأجزاء اللي عليها حمل. التفاصيل الدقيقة جداً بتحتاج مراجعة حجم وتصميم الموديل.'
    return 'For indoor display figurines, PLA is usually a good starting point for detail. It is not ideal for high heat or heavily loaded parts. Very fine details still need a review of the model and scale.'
