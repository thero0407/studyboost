"""StudyBoost - assistant de révision IA (Streamlit + Claude). FICHIER UNIQUE.

Lancer :   python studyboost.py
(installe automatiquement les dépendances, puis ouvre l'app dans le navigateur)
Option :   python studyboost.py --init   -> crée README.md, requirements.txt, .gitignore pour GitHub
Clé API :  variable d'environnement ANTHROPIC_API_KEY ou saisie dans la barre latérale.
"""
import sys, subprocess, importlib.util
from pathlib import Path

def _init_repo():
    Path("requirements.txt").write_text("streamlit>=1.40\nanthropic>=0.40\npypdf\npython-docx\n")
    Path(".gitignore").write_text("data/\n__pycache__/\n*.pyc\n.env\n")
    Path("README.md").write_text(
        "# 🎓 StudyBoost\n\nAssistant de révision IA : synthèses, flashcards (SM-2), quiz, examen blanc, "
        "tuteur, planning, progrès.\n\n```\npython studyboost.py\n```\n\n"
        "Clé API : `export ANTHROPIC_API_KEY=...` ou saisie dans l'app.\n", encoding="utf-8")
    print("README.md, requirements.txt, .gitignore créés.")

def _running_in_streamlit():
    try:
        from streamlit.runtime import exists
        return exists()
    except Exception:
        return False

if not _running_in_streamlit():
    if "--init" in sys.argv:
        _init_repo(); sys.exit(0)
    need = {"streamlit": "streamlit", "anthropic": "anthropic", "pypdf": "pypdf", "docx": "python-docx"}
    missing = [p for m, p in need.items() if importlib.util.find_spec(m) is None]
    if missing:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
    sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", __file__]))

import io, json, os, re, uuid, datetime as dt
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
import anthropic

DATA = Path("data"); DATA.mkdir(exist_ok=True)
DB = DATA / "db.json"
TODAY = dt.date.today()


# ---------- Stockage ----------
def load():
    return json.loads(DB.read_text(encoding="utf-8")) if DB.exists() else {"courses": {}}

def save():
    DB.write_text(json.dumps(db, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- Extraction de texte ----------
def extract(f):
    name = f.name.lower()
    raw = f.read()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages)
    if name.endswith(".docx"):
        from docx import Document
        return "\n".join(p.text for p in Document(io.BytesIO(raw)).paragraphs)
    return raw.decode("utf-8", errors="ignore")


# ---------- IA ----------
def system_prompt():
    return (f"Tu es StudyBoost, un tuteur expert, rigoureux et bienveillant. Réponds en {S['lang']}, "
            f"adapté au niveau « {S['level']} ». Appuie-toi d'abord sur le cours fourni ; si une information "
            "n'y figure pas, dis-le avant de la compléter avec tes connaissances. Ne fabrique jamais de faits.")

def llm(task, course=None, history=None, max_tokens=4096):
    if not S["key"]:
        st.error("Ajoute ta clé API Anthropic dans la barre latérale."); st.stop()
    content = task
    if course:
        content = f"COURS :\n<<<\n{course['text'][:60000]}\n>>>\n\n{task}"
    msgs = (history or []) + [{"role": "user", "content": content}]
    try:
        r = anthropic.Anthropic(api_key=S["key"]).messages.create(
            model=S["model"], max_tokens=max_tokens, system=system_prompt(), messages=msgs)
        return r.content[0].text
    except Exception as e:
        st.error(f"Erreur API : {e}"); st.stop()

def llm_json(task, course=None, max_tokens=6000):
    out = llm(task + "\n\nRéponds UNIQUEMENT avec du JSON valide, sans texte ni balises markdown.",
              course, max_tokens=max_tokens)
    out = re.sub(r"```(?:json)?", "", out)
    m = re.search(r"[\[{]", out)
    try:
        return json.loads(out[m.start(): max(out.rfind("]"), out.rfind("}")) + 1])
    except Exception:
        st.error("Réponse IA illisible, réessaie."); st.stop()


# ---------- Répétition espacée (SM-2) ----------
def new_card(q, a):
    return {"q": q, "a": a, "ease": 2.5, "interval": 0, "reps": 0, "due": TODAY.isoformat()}

def grade_card(c, g):  # g: 2 à revoir, 3 difficile, 4 bien, 5 facile
    if g < 3:
        c["reps"], c["interval"] = 0, 1
    else:
        c["interval"] = 1 if c["reps"] == 0 else 6 if c["reps"] == 1 else round(c["interval"] * c["ease"])
        c["reps"] += 1
    c["ease"] = max(1.3, c["ease"] + 0.1 - (5 - g) * (0.08 + (5 - g) * 0.02))
    c["due"] = (TODAY + dt.timedelta(days=c["interval"])).isoformat()

def due_cards(course):
    return [c for c in course["cards"] if c["due"] <= TODAY.isoformat()]


# ---------- Page ----------
st.set_page_config(page_title="StudyBoost", page_icon="🎓", layout="wide")
db = load()
S = st.session_state
S["key"] = S.get("key", os.getenv("ANTHROPIC_API_KEY", ""))

if "_goto" in S:
    S["sel"] = S.pop("_goto")

with st.sidebar:
    st.title("🎓 StudyBoost")
    S["key"] = st.text_input("Clé API Anthropic", type="password", value=S["key"])
    S["model"] = st.text_input("Modèle", S.get("model", "claude-sonnet-5-5"))
    S["lang"] = st.selectbox("Langue", ["Français", "English", "Español", "Deutsch"])
    S["level"] = st.selectbox("Niveau", ["Collège", "Lycée", "Licence / Prépa",
                                         "Master / Grandes écoles", "Professionnel"], index=2)
    st.divider()
    names = {k: v["name"] for k, v in db["courses"].items()}
    NEW = "➕ Nouveau cours"
    sel = st.selectbox("📚 Mes cours", [NEW] + list(names), key="sel",
                       format_func=lambda x: x if x == NEW else names[x])
    st.divider()
    st.caption("⏱️ Pomodoro")
    components.html("""
    <div style="font-family:sans-serif;text-align:center">
      <div id="t" style="font-size:36px;font-weight:600">25:00</div>
      <button onclick="go(1500)">Focus 25</button>
      <button onclick="go(300)">Pause 5</button>
      <button onclick="clearInterval(i);">Stop</button></div>
    <script>let i,s;function go(n){clearInterval(i);s=n;i=setInterval(()=>{s--;
    document.getElementById('t').innerText=String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');
    if(s<=0){clearInterval(i);alert('Temps écoulé !')}},1000)}</script>""", height=120)

# ---------- Nouveau cours ----------
if sel == NEW:
    st.header("➕ Ajouter un cours")
    name = st.text_input("Nom du cours (ex : Biologie – Chapitre 3)")
    files = st.file_uploader("Importer PDF / DOCX / TXT / MD", type=["pdf", "docx", "txt", "md"],
                             accept_multiple_files=True)
    pasted = st.text_area("…ou colle ton cours ici", height=250)
    if st.button("Créer le cours", type="primary"):
        text = pasted + "\n".join(extract(f) for f in files or [])
        if not name or len(text.strip()) < 50:
            st.warning("Donne un nom et au moins un peu de contenu.")
        else:
            cid = uuid.uuid4().hex[:8]
            db["courses"][cid] = {"name": name, "text": text, "notes": {}, "cards": [],
                                  "quiz_hist": [], "chat": [], "exam_date": None, "plan": ""}
            save(); S["_goto"] = cid; st.rerun()
    st.stop()

course = db["courses"][sel]
st.header(f"📘 {course['name']}")
tabs = st.tabs(["📝 Synthèses", "🃏 Flashcards", "❓ Quiz", "📋 Examen blanc",
                "💬 Tuteur", "📅 Planning", "📊 Progrès", "⚙️ Cours"])

# ---------- Synthèses ----------
NOTE_TYPES = {
    "Résumé court": "Fais un résumé clair et dense du cours en 10 à 15 lignes maximum.",
    "Fiche de révision": "Crée une fiche de révision structurée (titres, définitions, points clés, exemples, pièges à éviter).",
    "Carte mentale (plan hiérarchique)": "Crée une carte mentale sous forme de liste hiérarchique markdown à 3 niveaux.",
    "À savoir absolument": "Liste les 15 notions/formules/dates les plus susceptibles de tomber à l'examen, avec une phrase d'explication chacune.",
    "Glossaire": "Crée un glossaire alphabétique de tous les termes importants avec définitions précises.",
    "Explique-moi simplement": "Explique tout le cours comme à un débutant complet, avec analogies et exemples du quotidien.",
    "Moyens mnémotechniques": "Invente des moyens mnémotechniques (acronymes, histoires, associations) pour retenir les éléments difficiles.",
}
with tabs[0]:
    kind = st.selectbox("Type de synthèse", list(NOTE_TYPES))
    if st.button("✨ Générer", key="gen_note"):
        with st.spinner("Rédaction…"):
            course["notes"][kind] = llm(NOTE_TYPES[kind], course); save()
    if kind in course["notes"]:
        st.markdown(course["notes"][kind])
        st.download_button("⬇️ Télécharger (.md)", course["notes"][kind],
                           f"{course['name']} - {kind}.md")

# ---------- Flashcards ----------
with tabs[1]:
    mode = st.radio("Mode", ["Réviser", "Générer", "Ajouter à la main", "Parcourir / exporter"],
                    horizontal=True)
    if mode == "Réviser":
        due = due_cards(course)
        st.metric("Cartes à revoir aujourd'hui", len(due))
        if not due:
            st.success("🎉 Rien à revoir pour aujourd'hui !")
        else:
            card = due[0]
            st.info(f"**{card['q']}**")
            if S.get("show"):
                st.success(card["a"])
                cols = st.columns(4)
                for col, (label, g) in zip(cols, [("😵 À revoir", 2), ("😓 Difficile", 3),
                                                  ("🙂 Bien", 4), ("😎 Facile", 5)]):
                    if col.button(label, use_container_width=True):
                        grade_card(card, g); save(); S["show"] = False; st.rerun()
            elif st.button("Voir la réponse", type="primary"):
                S["show"] = True; st.rerun()
    elif mode == "Générer":
        n = st.slider("Nombre de cartes", 5, 40, 15)
        focus = st.text_input("Focus (optionnel, ex : chapitre 2, définitions)")
        if st.button("✨ Générer les flashcards"):
            with st.spinner("Création des cartes…"):
                items = llm_json(f"Crée {n} flashcards variées (définitions, causes/effets, application, "
                                 f"calculs) {('sur : ' + focus) if focus else ''}. "
                                 'Format : [{"q":"...","a":"..."}]. Questions précises, réponses courtes.', course)
            course["cards"] += [new_card(i["q"], i["a"]) for i in items]; save()
            st.success(f"{len(items)} cartes ajoutées.")
    elif mode == "Ajouter à la main":
        q = st.text_input("Question"); a = st.text_area("Réponse")
        if st.button("Ajouter") and q and a:
            course["cards"].append(new_card(q, a)); save(); st.success("Ajoutée.")
    else:
        st.write(f"{len(course['cards'])} cartes")
        if course["cards"]:
            anki = "\n".join(f"{c['q']}\t{c['a']}" for c in course["cards"])
            st.download_button("⬇️ Export Anki (TSV)", anki, f"{course['name']}.tsv")
        for i, c in enumerate(course["cards"]):
            with st.expander(c["q"]):
                st.write(c["a"]); st.caption(f"Prochaine révision : {c['due']}")
                if st.button("🗑️ Supprimer", key=f"del{i}"):
                    course["cards"].pop(i); save(); st.rerun()

# ---------- Quiz ----------
with tabs[2]:
    c1, c2, c3 = st.columns(3)
    nq = c1.slider("Questions", 3, 30, 10)
    diff = c2.selectbox("Difficulté", ["Facile", "Moyen", "Difficile", "Niveau examen"], index=1)
    topic = c3.text_input("Thème (optionnel)")
    if st.button("🎯 Lancer un quiz"):
        with st.spinner("Préparation…"):
            S["quiz"] = {"cid": sel, "done": False, "items": llm_json(
                f"Crée un QCM de {nq} questions, difficulté {diff} {('sur : ' + topic) if topic else ''}. "
                'Format : [{"question":"","options":["A","B","C","D"],"answer":0,"explanation":""}] '
                "où answer est l'index (0-3) de la bonne option. Distracteurs plausibles.", course)}
    qz = S.get("quiz")
    if qz and qz["cid"] == sel:
        with st.form("quizform"):
            picks = [st.radio(f"**{i + 1}. {it['question']}**", it["options"], index=None, key=f"q{i}")
                     for i, it in enumerate(qz["items"])]
            sent = st.form_submit_button("Corriger")
        if sent:
            wrong, score = [], 0
            for it, p in zip(qz["items"], picks):
                ok = p == it["options"][it["answer"]]
                score += ok
                (st.success if ok else st.error)(
                    f"{'✅' if ok else '❌'} {it['question']}\n\nBonne réponse : **{it['options'][it['answer']]}**"
                    f"\n\n{it['explanation']}")
                if not ok:
                    wrong.append(it)
            st.subheader(f"Score : {score}/{len(qz['items'])}")
            course["quiz_hist"].append({"date": TODAY.isoformat(), "score": round(100 * score / len(qz["items"]))})
            save(); S["wrong"] = wrong
        if S.get("wrong") and st.button("🃏 Transformer mes erreurs en flashcards"):
            course["cards"] += [new_card(w["question"], f"{w['options'][w['answer']]} — {w['explanation']}")
                                for w in S.pop("wrong")]
            save(); st.success("Ajoutées à tes flashcards.")

# ---------- Examen blanc ----------
with tabs[3]:
    ne = st.slider("Nombre de questions", 3, 10, 5, key="ne")
    if st.button("📋 Générer un examen blanc"):
        with st.spinner("Création du sujet…"):
            S["exam"] = {"cid": sel, "items": llm_json(
                f"Crée un examen blanc de {ne} questions ouvertes (mélange : cours, application, raisonnement) "
                'avec barème total /20. Format : [{"question":"","points":4}].', course)}
        S.pop("corr", None)
    ex = S.get("exam")
    if ex and ex["cid"] == sel:
        answers = [st.text_area(f"**Q{i + 1} ({q['points']} pts)** {q['question']}", key=f"ex{i}")
                   for i, q in enumerate(ex["items"])]
        if st.button("✅ Rendre ma copie"):
            with st.spinner("Correction…"):
                qa = [{"question": q["question"], "points": q["points"], "reponse": a}
                      for q, a in zip(ex["items"], answers)]
                S["corr"] = llm_json("Corrige sévèrement mais justement cette copie, à partir du cours. "
                                     f"Copie : {json.dumps(qa, ensure_ascii=False)}\n"
                                     'Format : [{"note":0,"max":0,"feedback":"","modele":"réponse attendue"}]', course)
        for q, r in zip(ex["items"], S.get("corr", [])):
            with st.expander(f"{q['question']} — {r['note']}/{r['max']}"):
                st.write(r["feedback"]); st.success(r["modele"])
        if S.get("corr"):
            tot = sum(r["note"] for r in S["corr"]); mx = sum(r["max"] for r in S["corr"])
            st.subheader(f"Note finale : {tot}/{mx}")

# ---------- Tuteur ----------
with tabs[4]:
    style = st.radio("Style", ["Explication claire", "Socratique (il me pose des questions)",
                               "Avec exemples concrets", "Corrige mon raisonnement"], horizontal=True)
    for m in course["chat"]:
        st.chat_message(m["role"]).write(m["content"])
    if q := st.chat_input("Pose ta question sur le cours…"):
        st.chat_message("user").write(q)
        hist = course["chat"][-10:]
        first = f"[Style : {style}] {q}"
        with st.spinner("…"):
            ans = llm(first, course, history=hist)
        course["chat"] += [{"role": "user", "content": q}, {"role": "assistant", "content": ans}]
        save(); st.chat_message("assistant").write(ans)
    if course["chat"] and st.button("Effacer la conversation"):
        course["chat"] = []; save(); st.rerun()

# ---------- Planning ----------
with tabs[5]:
    d = st.date_input("Date de l'examen / interro", value=dt.date.fromisoformat(course["exam_date"])
                      if course["exam_date"] else TODAY + dt.timedelta(days=14), min_value=TODAY)
    hrs = st.slider("Heures de révision par jour", 0.5, 8.0, 2.0, 0.5)
    left = (d - TODAY).days
    st.metric("Jours restants", left)
    if st.button("📅 Générer mon planning"):
        course["exam_date"] = d.isoformat()
        with st.spinner("Planification…"):
            course["plan"] = llm(
                f"Nous sommes le {TODAY}, l'examen est le {d} ({left} jours), {hrs} h/jour disponibles. "
                "Crée un planning jour par jour : chapitres à voir, méthodes (flashcards, quiz, examen blanc), "
                "révisions espacées, et une veille d'examen allégée. Format tableau markdown.", course)
        save()
    if course["plan"]:
        st.markdown(course["plan"])

# ---------- Progrès ----------
with tabs[6]:
    cards = course["cards"]
    a, b, c = st.columns(3)
    a.metric("Flashcards", len(cards))
    b.metric("À revoir aujourd'hui", len(due_cards(course)))
    c.metric("Maîtrisées (≥21 j)", sum(x["interval"] >= 21 for x in cards))
    if course["quiz_hist"]:
        st.subheader("Scores aux quiz (%)")
        st.line_chart([h["score"] for h in course["quiz_hist"]])
        st.caption(f"Moyenne : {sum(h['score'] for h in course['quiz_hist']) / len(course['quiz_hist']):.0f} %")
    else:
        st.info("Fais un quiz pour suivre ta progression.")

# ---------- Gestion du cours ----------
with tabs[7]:
    course["name"] = st.text_input("Nom", course["name"])
    course["text"] = st.text_area("Contenu du cours", course["text"], height=300)
    extra = st.file_uploader("Ajouter un fichier", type=["pdf", "docx", "txt", "md"], key="extra")
    if extra and st.button("Ajouter au cours"):
        course["text"] += "\n" + extract(extra); save(); st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("💾 Enregistrer"):
        save(); st.success("Enregistré.")
    if c2.button("🗑️ Supprimer ce cours"):
        db["courses"].pop(sel); save(); S["_goto"] = NEW; st.rerun()
