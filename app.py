
import os, json
from datetime import datetime
from flask import Flask, request, jsonify, render_template, redirect, url_for, flash
from dotenv import load_dotenv

load_dotenv()
PANEL_TOKEN = os.environ.get("PANEL_TOKEN","")
SHARED_PATH = os.environ.get("SHARED_PATH","../shared")
HOST = os.environ.get("PANEL_HOST","0.0.0.0")
PORT = int(os.environ.get("PANEL_PORT","7860"))
SECRET = os.environ.get("FLASK_SECRET","digitalbee")

app = Flask(__name__)
app.secret_key = SECRET

DATA_DIR = os.path.join(SHARED_PATH, "data")
CONFIG_PATH = os.path.join(SHARED_PATH, "config.json")
FILES = {
  "KNOW": f"{DATA_DIR}/knowledge.json",
  "LOGS": f"{DATA_DIR}/logs.json",
  "STATE": f"{DATA_DIR}/state.json",
  "CR_SNAPSHOT": f"{DATA_DIR}/channels_roles.json",
  "PANELQ": f"{DATA_DIR}/panel_queue.json"
}

def load_json(p):
    try:
        with open(p,"r",encoding="utf-8") as f: return json.load(f)
    except: return {}
def save_json(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p,"w",encoding="utf-8") as f: json.dump(data,f,indent=2,ensure_ascii=False)

@app.route("/")
def index():
    cfg = load_json(CONFIG_PATH)
    know = load_json(FILES["KNOW"])
    logs = load_json(FILES["LOGS"]).get("events", [])[-20:]
    state = load_json(FILES["STATE"])
    return render_template("index.html", page="dashboard", cfg=cfg, kcount=len(know), logs=logs, state=state)

@app.route("/setup", methods=["GET","POST"])
def setup():
    cfg = load_json(CONFIG_PATH)
    snapshot = load_json(FILES["CR_SNAPSHOT"])
    channels = []
    roles = []
    if snapshot.get("guilds"):
        g = snapshot["guilds"][0]
        channels = [c["name"] for c in g["channels"] if c["type"]=="text"]
        roles = [r["name"] for r in g["roles"]]
    if request.method=="POST":
        staff_training = request.form.get("staff_training","").strip()
        trainer_role = request.form.get("trainer_role","Formateur").strip() or "Formateur"
        training_allowed = request.form.getlist("training_allowed")
        chat_allowed = request.form.getlist("chat_allowed")
        proactive_targets = request.form.getlist("proactive_targets")
        cfg["channels"]["staff_training"] = staff_training or cfg["channels"].get("staff_training","formation-bot")
        cfg["channels"]["training_allowed"] = training_allowed or cfg["channels"].get("training_allowed",[])
        cfg["channels"]["chat_allowed"] = chat_allowed or cfg["channels"].get("chat_allowed",[])
        cfg["channels"]["proactive_targets"] = proactive_targets or cfg["channels"].get("proactive_targets",[])
        cfg["permissions"]["roles"]["trainer"] = trainer_role
        save_json(CONFIG_PATH, cfg)
        flash("Configuration sauvegardée ✅","success")
        return redirect(url_for("setup"))
    return render_template("setup.html", page="setup", cfg=cfg, channels=channels, roles=roles)

@app.route("/knowledge")
def knowledge():
    know = load_json(FILES["KNOW"])
    items = [{"key":k, **v} for k,v in know.items()]
    items.sort(key=lambda x: x.get("updated","")); items.reverse()
    return render_template("knowledge.html", page="knowledge", items=items)

@app.route("/knowledge/add", methods=["POST"])
def knowledge_add():
    key = request.form.get("key","").strip().lower()
    content = request.form.get("content","").strip()
    url = request.form.get("url","").strip() or None
    if not key or not content:
        flash("Clé et contenu requis.","error"); return redirect(url_for("knowledge"))
    know = load_json(FILES["KNOW"]); know[key] = {"content":content,"source":"panel","confidence":1.0,"url":url,"updated":datetime.utcnow().isoformat()}
    save_json(FILES["KNOW"], know)
    flash(f"Ajouté {key}.","success")
    return redirect(url_for("knowledge"))

@app.route("/knowledge/delete", methods=["POST"])
def knowledge_delete():
    key = request.form.get("key","").strip().lower()
    know = load_json(FILES["KNOW"])
    if key in know: del know[key]; save_json(FILES["KNOW"], know); flash(f"Supprimé {key}.","success")
    else: flash("Introuvable.","error")
    return redirect(url_for("knowledge"))

@app.route("/train-chat")
def train_chat():
    return render_template("train_chat.html", page="train")

@app.route("/api/train/send", methods=["POST"])
def api_train_send():
    data = request.get_json(force=True) or {}
    msg = data.get("message","").strip()
    q = load_json(FILES["PANELQ"])
    inc = q.get("incoming", []); inc.append({"from":"panel","ts": datetime.utcnow().isoformat(), "message": msg})
    q["incoming"]=inc; save_json(FILES["PANELQ"], q)
    return {"ok": True}

@app.route("/api/train/stream")
def api_train_stream():
    q = load_json(FILES["PANELQ"])
    return {"items": q.get("outgoing", [])[-60:]}

@app.route("/train")
def train_page():
    know = load_json(FILES["KNOW"])
    return render_template("train.html", page="finetune", count=len(know))

@app.route("/api/fine_tune", methods=["POST"])
def api_fine_tune():
    know = load_json(FILES["KNOW"])
    lines = []
    for k, v in know.items():
        content = v.get("content","")
        item = {"messages":[
            {"role":"system","content":"Tu es Digital Bee, assistant expert Bee Swarm Simulator."},
            {"role":"user","content":f"Parle-moi de {k}."},
            {"role":"assistant","content":content}
        ]}
        lines.append(json.dumps(item, ensure_ascii=False))
    ds_path = os.path.join(SHARED_PATH, "dataset.jsonl")
    with open(ds_path,"w",encoding="utf-8") as f: f.write("\\n".join(lines))
    return {"dataset_path": ds_path}

# Logs API (from bot)
@app.route("/api/log", methods=["POST"])
def api_log():
    token = request.headers.get("X-Panel-Token")
    if PANEL_TOKEN and token != PANEL_TOKEN:
        return jsonify({"error":"unauthorized"}), 401
    data = request.json or {}
    logs = load_json(FILES["LOGS"])
    arr = logs.get("events", [])
    arr.append({"ts": datetime.utcnow().isoformat(), "kind": data.get("kind","event"), "payload": data.get("payload",{})})
    logs["events"] = arr[-2000:]
    save_json(FILES["LOGS"], logs)
    return {"ok": True}

@app.route("/api/knowledge", methods=["POST"])
def api_knowledge():
    token = request.headers.get("X-Panel-Token")
    if PANEL_TOKEN and token != PANEL_TOKEN:
        return jsonify({"error":"unauthorized"}), 401
    data = request.json or {}
    key = data.get("key","").strip().lower()
    if not key: return {"error":"no key"}, 400
    know = load_json(FILES["KNOW"])
    know[key] = {
        "content": data.get("content",""),
        "source": data.get("source","api"),
        "confidence": float(data.get("confidence", 1.0)),
        "url": data.get("url"),
        "updated": datetime.utcnow().isoformat()
    }
    save_json(FILES["KNOW"], know)
    return {"ok": True}

if __name__ == "__main__":
    from waitress import serve
    serve(app, host=HOST, port=PORT)
