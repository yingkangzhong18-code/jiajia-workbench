# -*- coding: utf-8 -*-
"""无 AI 时的本地开发信模板（英/西/葡），按市场与产品自动切换卖点。"""

MARKET_ANGLE = {
    "south_america": {
        "en": "heavy-galvanized gabions, welded mesh and barbed wire for mining & infrastructure, with up to 10 SKUs mixed in one container",
        "es": "gaviones de galvanizado pesado, malla electrosoldada y alambre de púas para minería e infraestructura, con hasta 10 SKUs mezclados en un mismo contenedor",
        "pt": "gabiões com galvanização pesada, tela soldada e arame farpado para mineração e infraestrutura, com até 10 SKUs misturados no mesmo contêiner",
    },
    "middle_east": {
        "en": "complete perimeter security packages — 358 anti-climb panels, posts, anti-theft fixings and razor wire — engineered with CAD support",
        "es": "paquetes completos de seguridad perimetral — paneles 358 anti-escalada, postes y concertina — con soporte CAD",
        "pt": "pacotes completos de segurança perimetral — painéis 358 anti-escalada, postes e concertina — com suporte CAD",
    },
    "sea": {
        "en": "fast-moving hardware lines — welded mesh, hexagonal netting, galvanized wire and nails — at factory prices with mixed-container loading",
        "es": "líneas de ferretería de alta rotación — malla soldada, malla hexagonal, alambre galvanizado y clavos — a precio de fábrica",
        "pt": "linhas de ferragens de alto giro — tela soldada, tela hexagonal, arame galvanizado e pregos — a preço de fábrica",
    },
    "europe": {
        "en": "CE/RoHS-compliant 3D & double-wire panels, euro fence and gabions from a TÜV-audited factory with full batch traceability",
        "es": "paneles 3D y doble alambre, malla euro y gaviones con CE/RoHS, de una fábrica auditada por TÜV",
        "pt": "painéis 3D e duplo fio, tela euro e gabiões com CE/RoHS, de uma fábrica auditada pela TÜV",
    },
    "north_america_au": {
        "en": "field fence, barbed wire, welded mesh rolls and T-posts for farm & rural supply channels, with OEM labels and mixed containers",
        "es": "malla ganadera, alambre de púas, rollos de malla soldada y postes T para el canal agro, con etiquetas OEM",
        "pt": "tela campestre, arame farpado, rolos de tela soldada e postes T para o canal agro, com etiquetas OEM",
    },
}

T = {
    "en": {
        "s0": ["{prod} supply for {short}", "Quick question for {short}"],
        "b0": ("Hi {name},\n\nI came across {company} while researching {topic} in {country}. {hook}\n\n"
               "I'm {sender} from {brand} — we have manufactured wire mesh & fencing in our own {factory} since {founded} "
               "({certs}). For partners like you we supply {angle}.\n\n"
               "Which specifications do you buy most often? I can send our 2026 catalog and a reference FOB price for your port.\n\n"
               "If this isn't relevant, just let me know and I won't follow up.\n\n"
               "Best regards,\n{sender} | {brand}\nWhatsApp: +{wa} | {web}"),
        "s3": "Re: {prod} supply for {short}",
        "b3": ("Hi {name},\n\nJust following up — could you share the wire diameter, mesh opening, roll/panel size, quantity "
               "and destination port you usually work with? I'll prepare an exact container-loading quote within 24h.\n\n{sender} | {brand}"),
        "s7": "Mixed container idea for {short}",
        "b7": ("Hi {name},\n\nOne idea that saves our distributors 8-12% landed cost: combining up to 10 SKUs (mesh, wire, posts, "
               "accessories) in one container, with OEM labels. Happy to share a sample loading plan for {country}.\n\n{sender} | {brand}"),
        "s14": "Should I close your file?",
        "b14": ("Hi {name},\n\nI haven't heard back, so I'll assume timing isn't right. If you ever need {prod} quotes, "
                "just reply to this email or WhatsApp +{wa}. Wishing {company} a great season!\n\n{sender}"),
        "wa": "Hi {name}, this is {sender} from {brand} (TÜV-audited wire mesh & fence factory, since {founded}). Saw {company}'s work in {topic} — may I send our 2026 spec sheet & FOB prices?",
        "hook_default": "Your range in {topic} looks like a strong match for what we make.",
    },
    "es": {
        "s0": ["Suministro de {prod} para {short}", "Consulta rápida para {short}"],
        "b0": ("Hola {name},\n\nEncontré {company} investigando el mercado de {topic} en {country}. {hook}\n\n"
               "Soy {sender} de {brand}: fabricamos mallas y cercos en nuestra propia planta ({factory}) desde {founded} "
               "({certs}). Para distribuidores como ustedes ofrecemos {angle}.\n\n"
               "¿Qué especificaciones compran con más frecuencia? Con gusto les envío nuestro catálogo 2026 y un precio FOB de referencia.\n\n"
               "Si no es de su interés, avíseme y no volveré a escribir.\n\n"
               "Saludos cordiales,\n{sender} | {brand}\nWhatsApp: +{wa} | {web}"),
        "s3": "Re: Suministro de {prod} para {short}",
        "b3": ("Hola {name},\n\nUn breve seguimiento: ¿podría indicarme diámetro de alambre, abertura de malla, medida de rollo/panel, "
               "cantidad y puerto de destino? Le preparo una cotización exacta por contenedor en 24 h.\n\n{sender} | {brand}"),
        "s7": "Idea de contenedor mixto para {short}",
        "b7": ("Hola {name},\n\nUna idea que ahorra a nuestros distribuidores un 8-12% del costo puesto en destino: combinar hasta "
               "10 SKUs (mallas, alambre, postes, accesorios) en un solo contenedor, con etiquetas OEM. ¿Le comparto un plan de carga?\n\n{sender} | {brand}"),
        "s14": "¿Cierro su expediente?",
        "b14": ("Hola {name},\n\nAl no tener respuesta, entiendo que no es el momento. Si necesita cotizar {prod}, responda este "
                "correo o escríbame al WhatsApp +{wa}. ¡Éxitos para {company}!\n\n{sender}"),
        "wa": "Hola {name}, soy {sender} de {brand} (fábrica de mallas y cercos auditada por TÜV, desde {founded}). Vi el trabajo de {company} en {topic}, ¿le puedo enviar nuestro catálogo 2026 y precios FOB?",
        "hook_default": "Su línea de {topic} encaja muy bien con lo que fabricamos.",
    },
    "pt": {
        "s0": ["Fornecimento de {prod} para {short}", "Pergunta rápida para {short}"],
        "b0": ("Olá {name},\n\nEncontrei a {company} pesquisando o mercado de {topic} no {country}. {hook}\n\n"
               "Sou {sender}, da {brand}: fabricamos telas e cercas em nossa própria fábrica ({factory}) desde {founded} "
               "({certs}). Para distribuidores como vocês oferecemos {angle}.\n\n"
               "Quais especificações vocês compram com mais frequência? Posso enviar nosso catálogo 2026 e um preço FOB de referência.\n\n"
               "Se não for relevante, é só avisar que não voltarei a escrever.\n\n"
               "Atenciosamente,\n{sender} | {brand}\nWhatsApp: +{wa} | {web}"),
        "s3": "Re: Fornecimento de {prod} para {short}",
        "b3": ("Olá {name},\n\nSó um breve acompanhamento: poderia informar diâmetro do arame, abertura da malha, tamanho do rolo/painel, "
               "quantidade e porto de destino? Preparo uma cotação exata por contêiner em 24 h.\n\n{sender} | {brand}"),
        "s7": "Ideia de contêiner misto para {short}",
        "b7": ("Olá {name},\n\nUma ideia que economiza 8-12% do custo final aos nossos distribuidores: combinar até 10 SKUs "
               "(telas, arame, postes, acessórios) em um só contêiner, com etiquetas OEM. Posso compartilhar um plano de carga?\n\n{sender} | {brand}"),
        "s14": "Posso encerrar seu cadastro?",
        "b14": ("Olá {name},\n\nComo não tive retorno, entendo que não é o momento. Se precisar cotar {prod}, responda este e-mail "
                "ou chame no WhatsApp +{wa}. Sucesso para a {company}!\n\n{sender}"),
        "wa": "Olá {name}, sou {sender} da {brand} (fábrica de telas e cercas auditada pela TÜV, desde {founded}). Vi o trabalho da {company} em {topic}, posso enviar nosso catálogo 2026 e preços FOB?",
        "hook_default": "A linha de {topic} de vocês combina muito com o que fabricamos.",
    },
}

PROD_BY_MARKET = {
    "south_america": "gabion & welded mesh", "middle_east": "security fencing", "sea": "wire mesh & hardware",
    "europe": "fence panels & gabions", "north_america_au": "farm fencing wire",
}
TOPIC = {
    "en": {"south_america": "mining & construction materials", "middle_east": "perimeter security", "sea": "hardware distribution",
           "europe": "fencing distribution", "north_america_au": "farm & fence supply"},
    "es": {"south_america": "materiales para minería y construcción", "middle_east": "seguridad perimetral",
           "sea": "distribución de ferretería", "europe": "distribución de cercos", "north_america_au": "cercos agrícolas"},
    "pt": {"south_america": "materiais para mineração e construção", "middle_east": "segurança perimetral",
           "sea": "distribuição de ferragens", "europe": "distribuição de cercas", "north_america_au": "cercas rurais"},
}


def template_drafts(lead, cfg):
    c = cfg["company"]
    lang = lead.get("lang", "en")
    if lead.get("country") == "Brazil":
        lang = "pt"
    elif lead.get("market") == "south_america" and lang not in ("pt",):
        lang = "es"
    if lang not in T:
        lang = "en"
    t = T[lang]
    market = lead.get("market") or "sea"
    company = lead.get("company") or lead.get("domain", "your company")
    short = company.split(" ")[0] if len(company) > 18 else company
    desc = (lead.get("description") or "").strip()
    topic = TOPIC[lang].get(market, TOPIC[lang]["sea"])
    hook = t["hook_default"].format(topic=topic)
    if desc and lang == "en":
        hook = "I noticed your focus on \"%s\"." % desc[:90].rstrip(" .,")
    v = dict(name=(lead.get("contact") or "").split(" ")[0] or {"en": "there", "es": "equipo", "pt": "equipe"}[lang],
             company=company, short=short, country=lead.get("country") or "your market", topic=topic, hook=hook,
             sender=c["sender_name"], brand=c["brand"], factory=c["factory"], founded=c["founded"], certs=c["certs"],
             angle=MARKET_ANGLE.get(market, MARKET_ANGLE["sea"])[lang], wa=c["whatsapp"],
             web=c["websites"].split("|")[0].strip(), prod=PROD_BY_MARKET.get(market, "wire mesh"))
    drafts = {
        "d0": {"subject": t["s0"][0].format(**v), "body": t["b0"].format(**v)},
        "d3": {"subject": t["s3"].format(**v), "body": t["b3"].format(**v)},
        "d7": {"subject": t["s7"].format(**v), "body": t["b7"].format(**v)},
        "d14": {"subject": t["s14"].format(**v), "body": t["b14"].format(**v)},
    }
    return drafts, t["wa"].format(**v)
