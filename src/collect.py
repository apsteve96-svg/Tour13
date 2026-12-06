#!/usr/bin/env python3
"""Tour13: recherche web approfondie, déduplication et livraison Telegram."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = ROOT / "data" / "seen.json"
BENIN_TZ = ZoneInfo("Africa/Porto-Novo")
MAX_TELEGRAM_CHARS = 3900
STATE_LIMIT = 5000


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Variable requise absente : {name}")
    return value


def http_json(url: str, payload: dict, headers: dict, timeout: int = 240) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:3000]
        raise RuntimeError(f"Erreur HTTP {exc.code} sur {url}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Erreur réseau sur {url}: {exc}") from exc


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def fingerprint(title: str, url: str) -> str:
    # L'URL canonique évite de renvoyer le même article lors des collectes suivantes.
    key = (normalize(title) + "|" + normalize(url)).encode("utf-8")
    return hashlib.sha256(key).hexdigest()


def load_state() -> dict:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not STATE_FILE.exists():
        return {"version": 1, "items": {}}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(state.get("items"), dict):
            raise ValueError("Format de mémoire invalide")
        return state
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        raise RuntimeError(f"Impossible de lire la mémoire anti-doublons: {exc}") from exc


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def research_prompt(now: datetime) -> str:
    slot = now.strftime("%H:%M")
    date = now.strftime("%A %d %B %Y")
    return f"""
Nous sommes le {date}, il est {slot} au Bénin (UTC+1). Tu es un service de veille journalistique internationale.
Effectue une VRAIE RECHERCHE WEB EN DIRECT avant de rédiger. Recherche des informations récentes publiées depuis les dernières 24 heures en priorité, et jusqu'à 72 heures si un sujet important vient d'émerger ou connaît un nouveau développement.

OBJECTIF ET COUVERTURE
- Afrique : recherche les informations dans les 54 pays, y compris les médias nationaux et locaux, sans te limiter aux grands médias internationaux.
- Reste du monde : informations récentes et remarquables de toutes les régions.
- Explore largement : insolite, buzz, faits divers, histoires humaines, société, actualité générale, politique, économie, sport, culture, sciences, technologie, environnement, records, découvertes, événements inhabituels et phénomènes viraux.
- Ne te limite pas à une sélection de sujets « sérieux » : les histoires étonnantes, surprenantes, populaires ou singulières sont également recherchées.
- Varie les pays, régions, langues et médias. Cherche aussi dans les langues locales et étrangères lorsque cela aide à découvrir des informations pertinentes.

EXIGENCES POUR CHAQUE DOSSIER
Présente chaque information en français, avec une traduction fidèle des sources étrangères. Fournis un dossier aussi complet que les éléments vérifiables le permettent, sans longueur fixe :
- titre précis et pays/lieu ;
- date de publication de la source et date des faits, en les distinguant ;
- récit détaillé et contexte ;
- chronologie et circonstances, si elles sont documentées ;
- identité/fonction des personnes et organisations impliquées, seulement si publiquement établies et pertinentes ;
- chiffres, déclarations, réactions et conséquences disponibles ;
- ce qui est confirmé, ce qui est allégué et ce qui reste incertain ;
- développements ultérieurs connus ;
- liens directs vers les articles ou documents consultés, avec nom du média, titre et date.
Privilégie les sources primaires et les médias locaux proches des faits. Recoupe les faits importants avec plusieurs sources indépendantes quand possible. N'invente jamais un détail, une citation, une date ou une source. Si une information n'est confirmée que par une source, indique-le clairement. Ne transforme pas une rumeur en fait établi.

FORMAT DE SORTIE
Rédige des dossiers autonomes, séparés par une ligne « --- ».
Chaque dossier commence par « 🚨 » et un titre en français.
Termine chaque dossier par une section « SOURCES ET LIENS » contenant les URL complètes et cliquables, pas seulement des noms de médias.
N'ajoute aucune image, suggestion d'image, légende photo, texte de publication Facebook ou appel à publier.
Ne fixe aucun nombre de lignes ou de paragraphes. Rapporte toutes les découvertes pertinentes que la recherche permet de documenter sérieusement, sans inventer de quota artificiel.
Évite les sujets déjà largement anciens sans nouveau développement. Si aucune nouvelle information fiable n'est trouvée, dis-le explicitement.
""".strip()


def call_openai(api_key: str, prompt: str) -> str:
    model = os.environ.get("OPENAI_MODEL", "gpt-6.2-astra")
    payload = {
        "model": model,
        "tools": [
            {
                "type": "web_search",
                "search_context_size": "high",
                "external_web_access": True,
            }
        ],
        "tool_choice": "required",
        "include": ["web_search_call.action.sources"],
        "input": prompt,
    }
    data = http_json(
        "https://api.openai.com/v1/responses",
        payload,
        {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    output = data.get("output_text")
    if isinstance(output, str) and output.strip():
        return output.strip()

    # Compatibilité avec les réponses qui n'exposent pas output_text à la racine.
    parts: list[str] = []
    for item in data.get("output", []):
        if item.get("type") == "message":
            for content in item.get("content", []):
                if content.get("type") == "output_text" and content.get("text"):
                    parts.append(content["text"])
    result = "\n".join(parts).strip()
    if not result:
        raise RuntimeError("L'API OpenAI n'a renvoyé aucun dossier exploitable.")
    return result


def split_telegram(text: str) -> list[str]:
    text = text.strip()
    if len(text) <= MAX_TELEGRAM_CHARS:
        return [text] if text else []

    chunks: list[str] = []
    current = ""
    for paragraph in re.split(r"(?<=\n)\n", text):
        if len(current) + len(paragraph) > MAX_TELEGRAM_CHARS and current:
            chunks.append(current.rstrip())
            current = ""
        while len(paragraph) > MAX_TELEGRAM_CHARS:
            if current:
                chunks.append(current.rstrip())
                current = ""
            cut = paragraph.rfind("\n", 0, MAX_TELEGRAM_CHARS)
            if cut < 500:
                cut = MAX_TELEGRAM_CHARS
            chunks.append(paragraph[:cut].rstrip())
            paragraph = paragraph[cut:].lstrip()
        current += paragraph
    if current.strip():
        chunks.append(current.strip())
    return chunks


def telegram_send(token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for part in split_telegram(text):
        data = http_json(
            url,
            {
                "chat_id": chat_id,
                "text": part,
                "disable_web_page_preview": True,
            },
            {"Content-Type": "application/json"},
            timeout=45,
        )
        if not data.get("ok"):
            raise RuntimeError(f"Telegram a refusé le message : {data}")
        time.sleep(0.4)


def extract_dossiers(report: str) -> list[str]:
    # Les séparateurs demandés dans l'instruction donnent des unités de déduplication.
    candidates = [part.strip() for part in re.split(r"\n\s*---\s*\n", report) if part.strip()]
    return candidates or ([report.strip()] if report.strip() else [])


def dossier_title(dossier: str) -> str:
    for line in dossier.splitlines():
        line = line.strip()
        if line:
            return re.sub(r"^🚨\s*", "", line)[:240]
    return "Information sans titre"


def dossier_urls(dossier: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"https?://[^\s)\]>]+", dossier)))


def main() -> int:
    api_key = required_env("OPENAI_API_KEY")
    bot_token = required_env("TELEGRAM_BOT_TOKEN")
    chat_id = required_env("TELEGRAM_CHAT_ID")
    state = load_state()
    now = datetime.now(BENIN_TZ)

    print(f"Début de collecte : {now.isoformat()}")
    report = call_openai(api_key, research_prompt(now))
    dossiers = extract_dossiers(report)

    new_dossiers: list[str] = []
    for dossier in dossiers:
        title = dossier_title(dossier)
        urls = dossier_urls(dossier)
        # Plusieurs liens : chaque URL contribue à la signature pour limiter les variantes.
        canonical = urls[0] if urls else normalize(dossier)[:500]
        key = fingerprint(title, canonical)
        if key in state["items"]:
            print(f"Doublon ignoré : {title}")
            continue
        new_dossiers.append(dossier)
        state["items"][key] = {
            "title": title,
            "url": canonical,
            "sent_at": now.isoformat(),
            "fingerprint": key,
        }

    if not new_dossiers:
        telegram_send(
            bot_token,
            chat_id,
            "🔎 TOUR13 — COLLECTE TERMINÉE\n\nAucun nouveau dossier distinct n'a été trouvé lors de cette recherche. Les sujets déjà transmis ont été écartés.",
        )
        print("Aucun nouveau dossier.")
    else:
        header = (
            f"🌍 TOUR13 — AFRICA & WORLD BUZZ\n"
            f"Collecte du {now.strftime('%d/%m/%Y à %H:%M')} (heure du Bénin)\n"
            f"{len(new_dossiers)} nouveau(x) dossier(s) détaillé(s)\n"
            f"{'═' * 28}\n\n"
        )
        telegram_send(bot_token, chat_id, header)
        for index, dossier in enumerate(new_dossiers, start=1):
            telegram_send(bot_token, chat_id, dossier)
            print(f"Dossier envoyé ({index}/{len(new_dossiers)}) : {dossier_title(dossier)}")

    # Conserver une mémoire bornée pour éviter une croissance infinie du dépôt.
    if len(state["items"]) > STATE_LIMIT:
        ordered = sorted(
            state["items"].items(),
            key=lambda item: item[1].get("sent_at", ""),
        )
        state["items"] = dict(ordered[-STATE_LIMIT:])
    save_state(state)
    print(f"Collecte terminée : {len(new_dossiers)} nouveau(x) dossier(s).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise
