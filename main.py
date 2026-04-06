import json
import re
import os
import sqlite3
import hashlib
import uuid
import time
import httpx
import base64
from fastapi import FastAPI, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from groq import Groq

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

GROQ_API_KEY = os.environ.get(
    "GROQ_API_KEY",
    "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",
)
OPENWEATHER_API_KEY = os.environ.get(
    "OPENWEATHER_API_KEY",
    "e01ae9b51c66025dfc82623e0666a3ad",
)
OLLAMA_BASE_URL = "http://localhost:11434"

groq_client = Groq(api_key=GROQ_API_KEY)


def init_db():
    conn = sqlite3.connect("farmer_chats.db")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        name TEXT,
        email TEXT UNIQUE,
        phone TEXT,
        password TEXT,
        created_at INTEGER
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS chats (
        id TEXT PRIMARY KEY,
        title TEXT,
        messages TEXT,
        created_at INTEGER,
        user_id TEXT DEFAULT 'guest'
        )"""
    )
    try:
        conn.execute("ALTER TABLE chats ADD COLUMN user_id TEXT DEFAULT 'guest'")
    except Exception:
        pass
    conn.commit()
    conn.close()


init_db()

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    return FileResponse("static/index.html")


@app.get("/login")
async def login_page():
    return FileResponse("static/login.html")


# ---------- AUTH ----------
@app.post("/api/register")
async def register(request: Request):
    data = await request.json()
    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    phone = data.get("phone", "").strip()
    password = data.get("password", "")
    if not all([name, email, phone, password]):
        return JSONResponse(
            {"success": False, "error": "அனைத்து தகவல்களையும் உள்ளிடவும்."}
        )
    hashed = hashlib.sha256(password.encode()).hexdigest()
    try:
        conn = sqlite3.connect("farmer_chats.db")
        conn.execute(
            "INSERT INTO users VALUES (?,?,?,?,?,?)",
            (str(uuid.uuid4()), name, email, phone, hashed, int(time.time() * 1000)),
        )
        conn.commit()
        conn.close()
        return JSONResponse({"success": True})
    except sqlite3.IntegrityError:
        return JSONResponse(
            {
                "success": False,
                "error": "இந்த மின்னஞ்சல் ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது.",
            }
        )


@app.post("/api/login")
async def login(request: Request):
    data = await request.json()
    email = data.get("email", "").strip().lower()
    hashed = hashlib.sha256(data.get("password", "").encode()).hexdigest()
    conn = sqlite3.connect("farmer_chats.db")
    row = conn.execute(
        "SELECT id,name,email,phone FROM users WHERE email=? AND password=?",
        (email, hashed),
    ).fetchone()
    conn.close()
    if row:
        return JSONResponse(
            {
                "success": True,
                "user": {
                    "id": row[0],
                    "name": row[1],
                    "email": row[2],
                    "phone": row[3],
                },
            }
        )
    return JSONResponse(
        {"success": False, "error": "மின்னஞ்சல் அல்லது கடவுச்சொல் தவறானது."}
    )


# ---------- OLLAMA ----------
@app.get("/api/ollama/status")
async def ollama_status():
    try:
        async with httpx.AsyncClient(timeout=3) as hc:
            res = await hc.get(f"{OLLAMA_BASE_URL}/api/tags")
            if res.status_code == 200:
                return JSONResponse({"running": True})
    except Exception:
        pass
    return JSONResponse({"running": False})


@app.get("/api/ollama/models")
async def get_ollama_models():
    try:
        async with httpx.AsyncClient(timeout=5) as hc:
            data = (await hc.get(f"{OLLAMA_BASE_URL}/api/tags")).json()
            models = [m["name"] for m in data.get("models", [])]
            return JSONResponse({"success": True, "models": models})
    except Exception:
        return JSONResponse(
            {"success": False, "models": [], "error": "Ollama is not running."}
        )


# ---------- CHAT ----------
@app.post("/api/chat")
async def chat_endpoint(request: Request):
    data = await request.json()
    user_msg = data.get("message", "")
    lang_prompt = data.get(
        "lang_prompt", "You MUST reply ONLY in Tamil language."
    )
    provider = data.get("provider", "groq")
    model = data.get("model", "llama-3.3-70b-versatile")
    system_msg = (
        f"{lang_prompt} No matter what language the user types in, "
        f"respond ONLY in the language specified. "
        f"You are an expert agricultural advisor helping Indian farmers. "
        f"Give practical, clear, helpful farming advice."
    )

    if provider == "groq":
        client = Groq(api_key=GROQ_API_KEY)

        def generate_groq():
            try:
                stream = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": user_msg},
                    ],
                    stream=True,
                    temperature=0.7,
                )
                for chunk in stream:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        yield f"data: {json.dumps({'answer': delta})}\n\n"
            except Exception as e:
                yield (
                    f"data: {json.dumps({'answer': f'⚠️ Groq பிழை: {str(e)}'})}\n\n"
                )

        return StreamingResponse(generate_groq(), media_type="text/event-stream")

    if provider == "ollama":

        async def generate_ollama():
            try:
                async with httpx.AsyncClient(timeout=120) as hc:
                    async with hc.stream(
                        "POST",
                        f"{OLLAMA_BASE_URL}/api/chat",
                        json={
                            "model": model,
                            "messages": [
                                {"role": "system", "content": system_msg},
                                {"role": "user", "content": user_msg},
                            ],
                            "stream": True,
                        },
                    ) as resp:
                        async for line in resp.aiter_lines():
                            if line.strip():
                                try:
                                    content = (
                                        json.loads(line)
                                        .get("message", {})
                                        .get("content", "")
                                    )
                                    if content:
                                        yield (
                                            f"data: {json.dumps({'answer': content})}\n\n"
                                        )
                                except Exception:
                                    pass
            except httpx.ConnectError:
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "answer": "❌ Ollama இயங்கவில்லை. ollama serve இயக்கவும்."
                        }
                    )
                    + "\n\n"
                )
            except Exception as e:
                yield (
                    "data: "
                    + json.dumps({"answer": f"Ollama Error: {str(e)}"})
                    + "\n\n"
                )

        return StreamingResponse(generate_ollama(), media_type="text/event-stream")


# ---------- CROP RECOMMEND ----------
CROP_DATA = [
    {"crop":"rice","tamil":"நெல்","N":80,"P":40,"K":40,"temp":25,"hum":82,"ph":6.5,"rain":200,"season":"ஆடி/தை","soil":"களிமண்"},
    {"crop":"wheat","tamil":"கோதுமை","N":100,"P":50,"K":50,"temp":20,"hum":65,"ph":6.5,"rain":75,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"maize","tamil":"மக்காச்சோளம்","N":90,"P":45,"K":45,"temp":22,"hum":70,"ph":6.2,"rain":80,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"cotton","tamil":"பருத்தி","N":120,"P":60,"K":60,"temp":28,"hum":65,"ph":7.0,"rain":85,"season":"வைகாசி","soil":"கருப்பு மண்"},
    {"crop":"sugarcane","tamil":"கரும்பு","N":200,"P":60,"K":80,"temp":27,"hum":80,"ph":6.5,"rain":150,"season":"சித்திரை","soil":"களிமண்"},
    {"crop":"groundnut","tamil":"வேர்க்கடலை","N":25,"P":50,"K":30,"temp":28,"hum":60,"ph":6.2,"rain":60,"season":"ஆடி","soil":"மணல் மண்"},
    {"crop":"soybean","tamil":"சோயாபீன்","N":20,"P":60,"K":40,"temp":24,"hum":70,"ph":6.5,"rain":100,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"tomato","tamil":"தக்காளி","N":80,"P":40,"K":60,"temp":24,"hum":70,"ph":6.2,"rain":70,"season":"ஐப்பசி","soil":"கரிசல் மண்"},
    {"crop":"onion","tamil":"வெங்காயம்","N":80,"P":46,"K":50,"temp":20,"hum":65,"ph":6.5,"rain":50,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"banana","tamil":"வாழை","N":100,"P":75,"K":300,"temp":27,"hum":80,"ph":6.5,"rain":120,"season":"சித்திரை","soil":"களிமண்"},
    {"crop":"mango","tamil":"மாமரம்","N":100,"P":50,"K":75,"temp":27,"hum":60,"ph":6.0,"rain":100,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"coconut","tamil":"தென்னை","N":100,"P":40,"K":200,"temp":27,"hum":80,"ph":6.5,"rain":150,"season":"வருடம் முழுவதும்","soil":"மணல் மண்"},
    {"crop":"turmeric","tamil":"மஞ்சள்","N":60,"P":50,"K":120,"temp":25,"hum":80,"ph":6.0,"rain":150,"season":"ஆடி","soil":"கரிசல் மண்"},
    {"crop":"chilli","tamil":"மிளகாய்","N":100,"P":50,"K":50,"temp":25,"hum":70,"ph":6.5,"rain":80,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"brinjal","tamil":"கத்தரிக்காய்","N":100,"P":50,"K":50,"temp":25,"hum":70,"ph":6.5,"rain":75,"season":"ஐப்பசி","soil":"செம்மண்"},

    {"crop":"ragi","tamil":"ராகி","N":40,"P":20,"K":20,"temp":24,"hum":60,"ph":6.5,"rain":70,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"sorghum","tamil":"சோளம்","N":60,"P":30,"K":30,"temp":27,"hum":55,"ph":6.7,"rain":55,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"pearl_millet","tamil":"கம்பு","N":45,"P":20,"K":20,"temp":30,"hum":50,"ph":6.8,"rain":45,"season":"ஆடி","soil":"மணல் மண்"},
    {"crop":"foxtail_millet","tamil":"தினை","N":35,"P":18,"K":18,"temp":26,"hum":55,"ph":6.3,"rain":50,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"little_millet","tamil":"சாமை","N":35,"P":18,"K":18,"temp":25,"hum":55,"ph":6.4,"rain":55,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"kodo_millet","tamil":"வரகு","N":35,"P":18,"K":18,"temp":26,"hum":52,"ph":6.6,"rain":60,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"barnyard_millet","tamil":"குதிரைவாலி","N":30,"P":15,"K":15,"temp":24,"hum":58,"ph":6.2,"rain":65,"season":"ஆடி","soil":"மலையடி மண்"},
    {"crop":"proso_millet","tamil":"பனிவரகு","N":30,"P":15,"K":15,"temp":25,"hum":50,"ph":6.4,"rain":45,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"finger_millet","tamil":"கேழ்வரகு","N":40,"P":20,"K":20,"temp":23,"hum":60,"ph":6.5,"rain":80,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"samai","tamil":"சாமை","N":35,"P":18,"K":18,"temp":25,"hum":55,"ph":6.4,"rain":55,"season":"ஆடி","soil":"செம்மண்"},

    {"crop":"blackgram","tamil":"உளுந்து","N":20,"P":40,"K":20,"temp":28,"hum":65,"ph":6.5,"rain":60,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"greengram","tamil":"பாசிப்பயறு","N":20,"P":40,"K":20,"temp":27,"hum":60,"ph":6.4,"rain":55,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"redgram","tamil":"துவரை","N":25,"P":50,"K":20,"temp":28,"hum":60,"ph":6.8,"rain":70,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"horsegram","tamil":"கொள்ளு","N":15,"P":30,"K":15,"temp":27,"hum":45,"ph":6.5,"rain":40,"season":"ஆவணி","soil":"உலர் மண்"},
    {"crop":"cowpea","tamil":"கராமணி","N":20,"P":35,"K":20,"temp":28,"hum":60,"ph":6.3,"rain":55,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"bengal_gram","tamil":"கொண்டைக்கடலை","N":20,"P":50,"K":20,"temp":20,"hum":50,"ph":6.7,"rain":45,"season":"மார்கழி","soil":"கருப்பு மண்"},
    {"crop":"green_pea","tamil":"பட்டாணி","N":25,"P":55,"K":25,"temp":18,"hum":60,"ph":6.5,"rain":50,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"field_bean","tamil":"மொச்சை","N":25,"P":40,"K":20,"temp":24,"hum":60,"ph":6.6,"rain":60,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"lablab","tamil":"அவரை","N":25,"P":40,"K":20,"temp":25,"hum":62,"ph":6.4,"rain":65,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"lentil","tamil":"மசூர் பருப்பு","N":20,"P":40,"K":20,"temp":19,"hum":50,"ph":6.3,"rain":40,"season":"மார்கழி","soil":"செம்மண்"},

    {"crop":"sesame","tamil":"எள்","N":30,"P":20,"K":20,"temp":27,"hum":50,"ph":6.5,"rain":45,"season":"ஆடி","soil":"மணல் மண்"},
    {"crop":"sunflower","tamil":"சூரியகாந்தி","N":60,"P":40,"K":40,"temp":24,"hum":55,"ph":6.8,"rain":60,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"castor","tamil":"ஆமணக்கு","N":40,"P":20,"K":20,"temp":28,"hum":50,"ph":6.7,"rain":50,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"mustard","tamil":"கடுகு","N":60,"P":30,"K":20,"temp":18,"hum":50,"ph":6.5,"rain":40,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"safflower","tamil":"குசும்பா","N":40,"P":20,"K":20,"temp":22,"hum":45,"ph":7.0,"rain":35,"season":"மார்கழி","soil":"கருப்பு மண்"},
    {"crop":"linseed","tamil":"ஆளி விதை","N":40,"P":25,"K":20,"temp":19,"hum":50,"ph":6.7,"rain":45,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"niger","tamil":"ராம்தில்","N":35,"P":20,"K":20,"temp":24,"hum":55,"ph":6.4,"rain":60,"season":"ஆடி","soil":"மலைப்பகுதி மண்"},
    {"crop":"oil_palm","tamil":"ஆயில் பாம்","N":120,"P":60,"K":200,"temp":28,"hum":80,"ph":5.8,"rain":180,"season":"வருடம் முழுவதும்","soil":"ஆழ்மண்"},
    {"crop":"soybean_rabi","tamil":"சோயாபீன் (ரபி)","N":20,"P":55,"K":40,"temp":22,"hum":65,"ph":6.4,"rain":80,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"groundnut_irrigated","tamil":"வேர்க்கடலை (நீர்ப்பாசன)","N":30,"P":50,"K":35,"temp":27,"hum":65,"ph":6.3,"rain":70,"season":"ஐப்பசி","soil":"மணல் மண்"},

    {"crop":"sugar_beet","tamil":"சர்க்கரை பீட்","N":100,"P":50,"K":80,"temp":20,"hum":60,"ph":7.0,"rain":60,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"jute","tamil":"சணல்","N":80,"P":40,"K":40,"temp":28,"hum":80,"ph":6.5,"rain":150,"season":"ஆனி","soil":"அல்லுவியல் மண்"},
    {"crop":"mesta","tamil":"மேஸ்டா","N":70,"P":35,"K":35,"temp":29,"hum":75,"ph":6.4,"rain":120,"season":"ஆனி","soil":"அல்லுவியல் மண்"},
    {"crop":"tobacco","tamil":"புகையிலை","N":80,"P":40,"K":80,"temp":24,"hum":60,"ph":6.0,"rain":50,"season":"ஐப்பசி","soil":"மணற்பாங்கான மண்"},
    {"crop":"tea","tamil":"தேயிலை","N":120,"P":60,"K":120,"temp":22,"hum":85,"ph":5.0,"rain":200,"season":"மலைப்பகுதி","soil":"அமில மண்"},
    {"crop":"coffee","tamil":"காப்பி","N":100,"P":40,"K":100,"temp":22,"hum":75,"ph":6.0,"rain":150,"season":"மலைப்பகுதி","soil":"சாய்வு மண்"},
    {"crop":"rubber","tamil":"ரப்பர்","N":80,"P":40,"K":80,"temp":28,"hum":85,"ph":5.5,"rain":200,"season":"வருடம் முழுவதும்","soil":"ஆழ்மண்"},
    {"crop":"arecanut","tamil":"பாக்கு","N":100,"P":40,"K":140,"temp":27,"hum":80,"ph":6.0,"rain":150,"season":"வருடம் முழுவதும்","soil":"ஆழ்மண்"},
    {"crop":"cashew","tamil":"முந்திரி","N":60,"P":30,"K":40,"temp":28,"hum":65,"ph":5.8,"rain":90,"season":"சித்திரை","soil":"மணல் மண்"},
    {"crop":"cocoa","tamil":"கோகோ","N":100,"P":40,"K":140,"temp":26,"hum":80,"ph":6.2,"rain":140,"season":"வருடம் முழுவதும்","soil":"சாய்வு மண்"},

    {"crop":"potato","tamil":"உருளைக்கிழங்கு","N":120,"P":60,"K":100,"temp":18,"hum":65,"ph":5.8,"rain":60,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"sweet_potato","tamil":"சர்க்கரை வள்ளிக்கிழங்கு","N":50,"P":25,"K":60,"temp":24,"hum":60,"ph":6.0,"rain":70,"season":"ஆடி","soil":"மணல் மண்"},
    {"crop":"tapioca","tamil":"மரவள்ளிக்கிழங்கு","N":75,"P":50,"K":100,"temp":27,"hum":70,"ph":6.0,"rain":100,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"carrot","tamil":"காரட்","N":80,"P":40,"K":60,"temp":18,"hum":65,"ph":6.3,"rain":55,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"beetroot","tamil":"பீட்ரூட்","N":70,"P":35,"K":60,"temp":20,"hum":65,"ph":6.4,"rain":55,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"radish","tamil":"முள்ளங்கி","N":60,"P":30,"K":40,"temp":20,"hum":65,"ph":6.2,"rain":50,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"turnip","tamil":"டர்னிப்","N":60,"P":30,"K":40,"temp":18,"hum":65,"ph":6.4,"rain":50,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"garlic","tamil":"பூண்டு","N":75,"P":40,"K":50,"temp":20,"hum":60,"ph":6.5,"rain":40,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"ginger","tamil":"இஞ்சி","N":80,"P":50,"K":100,"temp":25,"hum":80,"ph":5.8,"rain":150,"season":"ஆடி","soil":"கரிசல் மண்"},
    {"crop":"coriander","tamil":"கொத்தமல்லி","N":40,"P":20,"K":20,"temp":22,"hum":55,"ph":6.5,"rain":35,"season":"மார்கழி","soil":"செம்மண்"},

    {"crop":"cumin","tamil":"சீரகம்","N":30,"P":20,"K":20,"temp":20,"hum":45,"ph":7.0,"rain":25,"season":"மார்கழி","soil":"உலர் மண்"},
    {"crop":"fenugreek","tamil":"வெந்தயம்","N":30,"P":20,"K":20,"temp":18,"hum":50,"ph":6.6,"rain":30,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"fennel","tamil":"சோம்பு","N":50,"P":25,"K":25,"temp":20,"hum":50,"ph":6.8,"rain":35,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"okra","tamil":"வெண்டை","N":80,"P":40,"K":50,"temp":26,"hum":70,"ph":6.5,"rain":70,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"cabbage","tamil":"முட்டைக்கோஸ்","N":120,"P":60,"K":60,"temp":18,"hum":70,"ph":6.5,"rain":60,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"cauliflower","tamil":"காலிஃபிளவர்","N":120,"P":60,"K":60,"temp":17,"hum":70,"ph":6.4,"rain":60,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"broccoli","tamil":"ப்ரோக்கோலி","N":110,"P":55,"K":55,"temp":18,"hum":70,"ph":6.3,"rain":55,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"knol_khol","tamil":"நோல்கோல்","N":90,"P":45,"K":45,"temp":18,"hum":68,"ph":6.4,"rain":50,"season":"மார்கழி","soil":"கரிசல் மண்"},
    {"crop":"beans","tamil":"பீன்ஸ்","N":60,"P":40,"K":40,"temp":22,"hum":65,"ph":6.3,"rain":60,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"cluster_bean","tamil":"கொத்தவரங்காய்","N":35,"P":20,"K":20,"temp":28,"hum":55,"ph":7.0,"rain":40,"season":"ஆடி","soil":"உலர் மண்"},

    {"crop":"bitter_gourd","tamil":"பாகற்காய்","N":60,"P":35,"K":45,"temp":26,"hum":70,"ph":6.4,"rain":70,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"ridge_gourd","tamil":"பீர்க்கங்காய்","N":60,"P":35,"K":45,"temp":26,"hum":68,"ph":6.5,"rain":65,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"snake_gourd","tamil":"புடலங்காய்","N":60,"P":35,"K":45,"temp":27,"hum":70,"ph":6.4,"rain":70,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"bottle_gourd","tamil":"சுரைக்காய்","N":60,"P":35,"K":45,"temp":26,"hum":70,"ph":6.5,"rain":70,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"pumpkin","tamil":"பூசணி","N":65,"P":35,"K":50,"temp":25,"hum":70,"ph":6.5,"rain":75,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"ash_gourd","tamil":"வெள்ளைப்பூசணி","N":60,"P":35,"K":45,"temp":25,"hum":68,"ph":6.4,"rain":70,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"cucumber","tamil":"வெள்ளரி","N":55,"P":30,"K":40,"temp":24,"hum":70,"ph":6.3,"rain":60,"season":"சித்திரை","soil":"மணல் மண்"},
    {"crop":"watermelon","tamil":"தர்பூசணி","N":50,"P":25,"K":40,"temp":27,"hum":60,"ph":6.5,"rain":40,"season":"சித்திரை","soil":"மணல் மண்"},
    {"crop":"muskmelon","tamil":"முலாம்பழம்","N":45,"P":25,"K":40,"temp":28,"hum":55,"ph":6.7,"rain":35,"season":"சித்திரை","soil":"மணல் மண்"},
    {"crop":"ivy_gourd","tamil":"கோவைக்காய்","N":50,"P":30,"K":35,"temp":27,"hum":65,"ph":6.4,"rain":60,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},

    {"crop":"drumstick","tamil":"முருங்கை","N":50,"P":25,"K":40,"temp":28,"hum":55,"ph":6.8,"rain":45,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"banana_robusta","tamil":"வாழை (ரோபஸ்டா)","N":110,"P":75,"K":300,"temp":27,"hum":80,"ph":6.5,"rain":130,"season":"சித்திரை","soil":"களிமண்"},
    {"crop":"banana_nendran","tamil":"வாழை (நேந்திரன்)","N":105,"P":70,"K":280,"temp":28,"hum":80,"ph":6.4,"rain":125,"season":"சித்திரை","soil":"களிமண்"},
    {"crop":"grapes","tamil":"திராட்சை","N":90,"P":50,"K":120,"temp":25,"hum":60,"ph":6.7,"rain":50,"season":"மார்ச்/ஆகஸ்ட்","soil":"செம்மண்"},
    {"crop":"guava","tamil":"கொய்யா","N":60,"P":40,"K":60,"temp":26,"hum":65,"ph":6.5,"rain":70,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"sapota","tamil":"சப்போட்டா","N":70,"P":35,"K":70,"temp":27,"hum":70,"ph":6.5,"rain":80,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"papaya","tamil":"பப்பாளி","N":100,"P":60,"K":100,"temp":27,"hum":75,"ph":6.2,"rain":100,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"pineapple","tamil":"அன்னாசி","N":60,"P":30,"K":100,"temp":26,"hum":80,"ph":5.5,"rain":150,"season":"மழைக்காலம்","soil":"அமில மண்"},
    {"crop":"orange","tamil":"ஆரஞ்சு","N":80,"P":40,"K":80,"temp":22,"hum":65,"ph":6.0,"rain":90,"season":"மலை/சற்று குளிர்","soil":"செம்மண்"},
    {"crop":"acid_lime","tamil":"எலுமிச்சை","N":70,"P":35,"K":70,"temp":27,"hum":65,"ph":6.5,"rain":75,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},

    {"crop":"lemon","tamil":"எலுமிச்சை வகை","N":70,"P":35,"K":70,"temp":27,"hum":65,"ph":6.5,"rain":70,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"pomegranate","tamil":"மாதுளை","N":60,"P":30,"K":60,"temp":25,"hum":55,"ph":6.8,"rain":45,"season":"சித்திரை","soil":"உலர் மண்"},
    {"crop":"jackfruit","tamil":"பலா","N":80,"P":40,"K":100,"temp":27,"hum":75,"ph":6.0,"rain":120,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"amla","tamil":"நெல்லிக்காய்","N":50,"P":25,"K":50,"temp":26,"hum":55,"ph":7.0,"rain":50,"season":"சித்திரை","soil":"உலர் மண்"},
    {"crop":"custard_apple","tamil":"சீதாப்பழம்","N":45,"P":20,"K":40,"temp":28,"hum":50,"ph":7.0,"rain":40,"season":"சித்திரை","soil":"உலர் மண்"},
    {"crop":"fig","tamil":"அத்திப்பழம்","N":40,"P":20,"K":40,"temp":27,"hum":50,"ph":6.8,"rain":35,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"jamun","tamil":"நாவல்","N":50,"P":25,"K":50,"temp":27,"hum":65,"ph":6.5,"rain":80,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"ber","tamil":"இலந்தை","N":40,"P":20,"K":35,"temp":30,"hum":45,"ph":7.2,"rain":30,"season":"சித்திரை","soil":"உலர் மண்"},
    {"crop":"mulberry","tamil":"மல்பெரி","N":100,"P":50,"K":50,"temp":24,"hum":70,"ph":6.5,"rain":75,"season":"வருடம் முழுவதும்","soil":"செம்மண்"},
    {"crop":"rose","tamil":"ரோஜா","N":90,"P":45,"K":60,"temp":22,"hum":65,"ph":6.3,"rain":55,"season":"ஐப்பசி","soil":"செம்மண்"},

    {"crop":"jasmine","tamil":"மல்லிகை","N":60,"P":30,"K":60,"temp":26,"hum":65,"ph":6.5,"rain":60,"season":"சித்திரை","soil":"செம்மண்"},
    {"crop":"marigold","tamil":"சாமந்தி","N":70,"P":35,"K":45,"temp":24,"hum":65,"ph":6.4,"rain":55,"season":"ஐப்பசி","soil":"செம்மண்"},
    {"crop":"sunhemp","tamil":"சணப்பை","N":25,"P":15,"K":15,"temp":28,"hum":60,"ph":6.6,"rain":60,"season":"ஆடி","soil":"செம்மண்"},
    {"crop":"lucerne","tamil":"லூசர்ன்","N":25,"P":40,"K":20,"temp":22,"hum":60,"ph":7.0,"rain":50,"season":"மார்கழி","soil":"செம்மண்"},
    {"crop":"fodder_maize","tamil":"மாட்டு தீவன மக்காச்சோளம்","N":90,"P":45,"K":45,"temp":24,"hum":70,"ph":6.5,"rain":75,"season":"ஆடி","soil":"செம்மண்"}
]


@app.post("/api/crop-recommend")
async def crop_recommend(request: Request):
    try:
        data = await request.json()
        N, P, K, T, H, pH, R = (
            float(data.get("nitrogen", 0)),
            float(data.get("phosphorus", 0)),
            float(data.get("potassium", 0)),
            float(data.get("temperature", 0)),
            float(data.get("humidity", 0)),
            float(data.get("ph", 0)),
            float(data.get("rainfall", 0)),
        )

        results = []
        for c in CROP_DATA:
            dist = (
                abs(N - c["N"]) / 200
                + abs(P - c["P"]) / 100
                + abs(K - c["K"]) / 300
                + abs(T - c["temp"]) / 30
                + abs(H - c["hum"]) / 100
                + abs(pH - c["ph"]) / 14
                + abs(R - c["rain"]) / 300
            )
            results.append(
                {
                    "crop": c["crop"],
                    "tamil_name": c["tamil"],
                    "season": c["season"],
                    "soil": c["soil"],
                    "distance": round(dist, 3),
                }
            )

        results.sort(key=lambda x: x["distance"])
        best = results[0] if results else {
            "crop": "",
            "tamil_name": "",
            "season": "",
            "soil": "",
        }
        return JSONResponse(
            {
                "best_crop": best["tamil_name"],
                "best_english": best["crop"],
                "season": best["season"],
                "soil": best["soil"],
                "top3": results[:3],
            }
        )
    except Exception as e:
        return JSONResponse({"error": str(e)})


# ---------- SUBSIDIES ----------
SUBSIDIES = [
    # 1. PM-KISAN – Income support
    {
        "name": "PM-KISAN",
        "tamil_name": "பிரதம மந்திரி கிசான் நிதி திட்டம்",
        "category": "central",
        "amount": "₹6,000/ஆண்டு",
        "desc": "நிலமுள்ள விவசாய குடும்பங்களுக்கு ஆண்டுக்கு ₹6,000 நேரடி வருமான உதவி (3 தவணைகள்).",
        "eligibility": "தகுதியான நிலமுள்ள விவசாய குடும்பங்கள்",
        "link": "https://pmkisan.gov.in"
    },

    # 2–3. Crop Insurance – PMFBY
    {
        "name": "PMFBY (முக்கிய தளம்)",
        "tamil_name": "பிரதம மந்திரி பயிர் காப்பீடு திட்டம்",
        "category": "central",
        "amount": "குறைந்த பிரீமியம்",
        "desc": "இயற்கை பேரிடர், வெள்ளம், வறட்சி, காற்றடி போன்றவற்றால் பயிர் சேதம் ஏற்பட்டால் காப்பீடு தொகை.",
        "eligibility": "பயிர் செய்கை செய்யும் அனைத்து விவசாயிகளும்",
        "link": "https://pmfby.gov.in"
    },
    {
        "name": "PMFBY Farmer Login",
        "tamil_name": "PMFBY விவசாயி உள்நுழைவு",
        "category": "central",
        "amount": "ஆன்லைன் விண்ணப்பம்",
        "desc": "பயிர் காப்பீடு பதிவு, பாலிசி விவரம் மற்றும் கோரிக்கை நிலை பார்க்க உள்நுழைவு தளம்.",
        "eligibility": "PMFBY பயனாளர்கள்",
        "link": "https://pmfby.gov.in/farmerLogin"
    },

    # 4. Soil Health Card
    {
        "name": "Soil Health Card",
        "tamil_name": "மண் சுகாதார அட்டை திட்டம்",
        "category": "central",
        "amount": "இலவச மண் பரிசோதனை",
        "desc": "மண்ணின் NPK, pH உள்ளிட்ட ஊட்டச்சத்து நிலை அறிந்து சரியான உரப் பரிந்துரை பெறும் அட்டை.",
        "eligibility": "அனைத்து விவசாயிகளும்",
        "link": "https://soilhealth.dac.gov.in"
    },

    # 5–7. KCC + credit
    {
        "name": "Kisan Credit Card (KCC)",
        "tamil_name": "கிசான் கிரெடிட் கார்டு",
        "category": "loan",
        "amount": "பொதுவாக ₹3–5 லட்சம் வரை கடன்",
        "desc": "விவசாய உள்ளீடுகள் (விதை, உரம், பூச்சிக்கொல்லி) வாங்க சலுகை வட்டியிலான குறுகியகால கடன்.",
        "eligibility": "விவசாயிகள், கால்நடை / மீன்வள உற்பத்தியாளர்கள்",
        "link": "https://www.nabard.org"
    },
    {
        "name": "Interest Subvention Scheme",
        "tamil_name": "வட்டி இளைப்பாறுதல் திட்டம்",
        "category": "loan",
        "amount": "3% கூடுதல் வட்டி சலுகை வரை",
        "desc": "குறுகியகால பயிர் கடனை காலத்திற்கு முன் திருப்பிச் செலுத்தும் விவசாயிகளுக்கு மத்திய அரசு கூடுதல் வட்டி சலுகை.",
        "eligibility": "KCC / குறுகியகால வேளாண் கடன் பெற்ற விவசாயிகள்",
        "link": "https://agricoop.nic.in"
    },
    {
        "name": "NABARD Agriculture Schemes",
        "tamil_name": "நபார்டு வேளாண் மற்றும் கிராம வளர்ச்சி திட்டங்கள்",
        "category": "loan",
        "amount": "திட்டத்தின் அடிப்படையில் கடன்/மானியம்",
        "desc": "நீர்ப்பாசனம், கிடங்கு, பால்நடை, FPO, கிராம கட்டமைப்பு போன்ற பல திட்டங்களுக்கு நபார்டு ஆதரவு.",
        "eligibility": "விவசாயிகள், FPO, SHG (வங்கிகள் வழியாக)",
        "link": "https://www.nabard.org/content1.aspx?catid=23&id=23&mid=530"
    },

    # 8–10. TN micro irrigation (working links)
    {
        "name": "TN Micro Irrigation Apply",
        "tamil_name": "சொட்டு / தெளிப்பு நீர்ப்பாசன மானியம் (விண்ணப்பம்)",
        "category": "irrigation",
        "amount": "75–100% வரை மானியம்",
        "desc": "தமிழ்நாடு ஹார்டிகல்ச்சர் துறையின் micro irrigation மானியத்திற்கு ஆன்லைன் விண்ணப்ப தளம்.",
        "eligibility": "தமிழ்நாடு விவசாயிகள்",
        "link": "https://tnhorticulture.tn.gov.in:8080/Subsidy/ApplySubsidy"
    },
    {
        "name": "TN PMKSY Micro Irrigation",
        "tamil_name": "PMKSY – மைக்ரோ நீர்ப்பாசனம் (தமிழ்நாடு)",
        "category": "irrigation",
        "amount": "55–100% மானியம்",
        "desc": "PMKSY – Per Drop More Crop கீழ் தமிழ்நாட்டில் மைக்ரோ நீர்ப்பாசன திட்ட விவரங்கள்.",
        "eligibility": "திட்டத் தகுதி உடைய தமிழ்நாடு விவசாயிகள்",
        "link": "https://aed.tn.gov.in/en/schemes/water-management/pmksy-mimis-swma/"
    },
    {
        "name": "PMKSY (Central Portal)",
        "tamil_name": "பிரதம மந்திரி வேளாண் நீர்ப்பாசன திட்டம்",
        "category": "irrigation",
        "amount": "நீர் மேலாண்மை திட்ட மானியம்",
        "desc": "நீர் சேமிப்பு, மைக்ரோ நீர்ப்பாசனம், நீர் சேமிப்பகங்கள் போன்றவற்றிற்கான மத்திய அரசு தகவல் தளம்.",
        "eligibility": "மாநிலங்கள் / திட்ட விவசாயிகள்",
        "link": "https://pmksy.mowr.gov.in"
    },

    # 11–13. Fertilizer: Urea, DAP/NPK

    {
        "name": "DAP / NPK Subsidy",
        "tamil_name": "DAP மற்றும் கலப்பு NPK உர மானியம்",
        "category": "fertilizer",
        "amount": "NBS (Nutrient Based Subsidy) விகிதப்படி",
        "desc": "DAP, NPK போன்ற பாஸ்பேட் மற்றும் கலப்பு உரங்களுக்கு nutrient based subsidy அளிக்கும் மத்திய கொள்கை.",
        "eligibility": "அனைத்து விவசாயிகளும்",
        "link": "https://fert.nic.in/en/subsidies/complex-fertilizers"
    },
    {
        "name": "Fertilizer Subsidy Info",
        "tamil_name": "உர மானிய பொது தகவல்",
        "category": "fertilizer",
        "amount": "தேசிய அளவிலான மானியம்",
        "desc": "யூரியா, DAP, NPK உள்ளிட்ட உரங்களுக்கான மானிய விலை, கொள்கை மற்றும் அறிவிப்புகள் பற்றிய மத்திய துறை தளம்.",
        "eligibility": "தகவல் நோக்கம்",
        "link": "https://fert.nic.in"
    },

    # 14–17. Solar & power for farmers
    {
        "name": "TN Free Power – Agriculture",
        "tamil_name": "தமிழ்நாடு விவசாய இலவச மின்சாரம்",
        "category": "state",
        "amount": "இலவச மின்சாரம்",
        "desc": "விவசாய மோட்டார் பம்புகளுக்கு தமிழ்நாடு அரசு வழங்கும் இலவச மின் சேவை பற்றிய அதிகாரப்பூர்வ தகவல்.",
        "eligibility": "தமிழ்நாடு விவசாயிகள் (மின்சார இணைப்பு விதிமுறைகள் படி)",
        "link": "https://www.tangedco.org/en/consumer-info/agricultural-service/"
    },
    {
        "name": "TN Solar Powered Pump Sets",
        "tamil_name": "தமிழ்நாடு சூரிய பம்ப்செட் மானியம்",
        "category": "irrigation",
        "amount": "அதிகபட்சம் 80% வரை மானியம்",
        "desc": "Chief Minister’s Solar Powered Pumpset Scheme மூலம் சூரிய பம்ப்செட் அமைக்க மாநில & மத்திய உதவி.",
        "eligibility": "சூரிய பம்ப்செட் அமைக்க விரும்பும் தமிழ்நாடு விவசாயிகள்",
        "link": "https://tamilnadusolarsubsidy.in/chief-ministers-solar-powered-pump-set-scheme-tamil-nadu-solar-subsidy-for-farmers/"
    },
    {
        "name": "PM-KUSUM Solar Pumps",
        "tamil_name": "PM-KUSUM சூரிய பம்ப் திட்டம்",
        "category": "irrigation",
        "amount": "சுமார் 60%+ மானியம் (மாநிலத்தைப் பொறுத்து)",
        "desc": "Pradhan Mantri Kisan Urja Suraksha evam Utthan Mahabhiyan (PM-KUSUM) கீழ் சூரிய நீர்ப்பாசன பம்ப்களுக்கு மானியம்.",
        "eligibility": "தகுதியான விவசாயிகள் (மாநில nodal agency மூலம் விண்ணப்பம்)",
        "link": "https://mnre.gov.in/pm-kusum"
    },
    {
        "name": "National Solar Pump Portal",
        "tamil_name": "சூரிய நீர்ப்பம்பு தேசிய தளம்",
        "category": "irrigation",
        "amount": "PM-KUSUM திட்ட தகவல்",
        "desc": "சூரிய நீர்ப்பம்பு அமைப்புகளுக்கான PM-KUSUM Component B தொடர்பான மைய தகவல் தளம்.",
        "eligibility": "PM-KUSUM பயனாளர்கள்",
        "link": "https://mnreliveportal.hkapl.in"
    },

    # 18–20. Tamil Nadu horticulture & TNIAMP
    {
        "name": "TN Horticulture Schemes",
        "tamil_name": "தமிழ்நாடு தோட்டக்கலை திட்டங்கள்",
        "category": "state",
        "amount": "பயிர் / அமைப்பு அடிப்படையில் மானியம்",
        "desc": "தோட்டக்கலை, நர்சரி, post-harvest centre, cool storage போன்ற பல ஹார்டிகல்ச்சர் மானியத் திட்டங்கள்.",
        "eligibility": "தமிழ்நாடு தோட்டக்கலை விவசாயிகள்",
        "link": "https://tnhorticulture.tn.gov.in"
    },
    {
        "name": "TNIAMP – Horticulture & Water",
        "tamil_name": "TNIAMP நீர் மற்றும் தோட்டக்கலை ஆதரவு",
        "category": "irrigation",
        "amount": "திட்ட அடிப்படையில் பின்அடை மானியம்",
        "desc": "Tamil Nadu Irrigated Agriculture Modernization Project (TNIAMP) கீழ் தோட்டக்கலை & நீர்ப்பாசன மேம்பாட்டு திட்டங்கள்.",
        "eligibility": "TNIAMP திட்டப் பகுதிகளில் உள்ள தமிழ்நாடு விவசாயிகள்",
        "link": "https://coimbatore.nic.in/department-of-horticulture-plantation-crops/"
    },
    {
        "name": "TNAU – Schemes Info",
        "tamil_name": "TNAU திட்டத் தகவல்கள்",
        "category": "state",
        "amount": "தகவல் தளம்",
        "desc": "பல்வேறு பயிர்களுக்கு (நெல், கோதுமை, எண்ணெய் விளை நிலம்) தொடர்பான அரசுத் திட்ட விவரங்கள் தொகுப்பு.",
        "eligibility": "தகவல் நோக்கம்",
        "link": "https://agritech.tnau.ac.in/expert_system/paddy/Schemes.html"
    },

    # 21–22. National horticulture / warehouse, etc.
    {
        "name": "MIDH – Horticulture Mission",
        "tamil_name": "தோட்டக்கலை ஒருங்கிணைந்த மேம்பாட்டு மிஷன் (MIDH)",
        "category": "state",
        "amount": "தோட்டக்கலை திட்ட மானியம்",
        "desc": "மாவட்ட அளவில் தோட்டக்கலை, planting material, cold storage, processing unit போன்றவற்றுக்கான உதவி.",
        "eligibility": "தோட்டக்கலை விவசாயிகள் / குழுக்கள்",
        "link": "https://midh.gov.in"
    },
    {
        "name": "Rural Godown / Warehouse",
        "tamil_name": "கிராமிய கிடங்கு / களஞ்சியம் திட்டங்கள்",
        "category": "loan",
        "amount": "மூலதன மானியம் + வங்கி கடன்",
        "desc": "கிராமிய கிடங்கு, குளிர்சாதன, களஞ்சியம் அமைப்பதற்கான மானியம் மற்றும் கடன் தகவல்கள் (நபார்டு வழியாக).",
        "eligibility": "விவசாயிகள், FPO, SHG, கூட்டுறவுகள்",
        "link": "https://www.nabard.org"
    },

    # 23–25. General “Major Schemes” info (English, but official)
    {
        "name": "Major Schemes for Farmers – GoI",
        "tamil_name": "விவசாயிகளுக்கான முக்கிய மத்திய திட்டங்கள்",
        "category": "central",
        "amount": "பல்வேறு",
        "desc": "PM-KISAN, PMFBY, PM-KMY, AIF, RKVY உள்ளிட்ட முக்கிய விவசாய திட்டங்களின் சுருக்க தகவல்.",
        "eligibility": "திட்ட நிபந்தனைப்படி",
        "link": "https://services.india.gov.in/service/detail/major-schemes-for-farmers-1"
    },
    {
        "name": "Schemes for Welfare of Farmers – PIB",
        "tamil_name": "விவசாயிகள் நலனுக்கான மத்திய திட்டங்கள் (PIB)",
        "category": "central",
        "amount": "பல்வேறு",
        "desc": "PM-KISAN, PM-KMY, KCC, AIF, RKVY, NFSM, SHC போன்ற 11க்கும் மேற்பட்ட திட்டங்களை பட்டியலிடும் Press Information Bureau குறிப்பு.",
        "eligibility": "திட்ட நிபந்தனைப்படி",
        "link": "https://pib.gov.in/PressReleasePage.aspx?PRID=2002012"
    },
    {
        "name": "Digital India – PM-KISAN Info",
        "tamil_name": "PM-KISAN (Digital India தகவல்)",
        "category": "central",
        "amount": "₹6,000/ஆண்டு",
        "desc": "Digital India தளத்தில் PM-KISAN திட்டத்தின் குறுக்குவிளக்கம், நோக்கம் மற்றும் செயல்பாடு பற்றிய தகவல்.",
        "eligibility": "தகுதியான நிலமுள்ள விவசாய குடும்பங்கள்",
        "link": "https://www.digitalindia.gov.in/initiative/pm-kisan"
    }
]


@app.get("/api/subsidies")
async def get_subsidies():
    return JSONResponse(SUBSIDIES)


# ---------- WEATHER ----------
WEATHER_ICONS = {
    "clear sky": "☀️",
    "few clouds": "🌤️",
    "scattered clouds": "⛅",
    "broken clouds": "🌥️",
    "overcast clouds": "☁️",
    "light rain": "🌧️",
    "moderate rain": "🌧️",
    "heavy intensity rain": "🌧️",
    "shower rain": "🌦️",
    "drizzle": "🌦️",
    "thunderstorm": "⛈️",
    "snow": "❄️",
    "light snow": "❄️",
    "mist": "🌫️",
    "fog": "🌫️",
    "rain": "🌧️",
}

DAYS_TA = ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"]


def get_icon(desc: str) -> str:
    dl = desc.lower()
    for k, v in WEATHER_ICONS.items():
        if k in dl:
            return v
    return "🌡️"


@app.get("/api/weather")
async def get_weather(city: str = None, lat: float = None, lon: float = None):
    if OPENWEATHER_API_KEY in ("", "your_openweather_key_here"):
        return JSONResponse(
            {
                "error": "⚠️ OpenWeather API Key அமைக்கப்படவில்லை! "
                "main.py-ல் OPENWEATHER_API_KEY-ஐ உங்கள் key-ஆல் மாற்றவும்."
            }
        )
    try:
        async with httpx.AsyncClient(timeout=10) as hc:
            if lat is not None and lon is not None:
                cur_url = (
                    "https://api.openweathermap.org/data/2.5/weather?"
                    f"lat={lat}&lon={lon}&appid={OPENWEATHER_API_KEY}&units=metric"
                )
                fore_url = (
                    "https://api.openweathermap.org/data/2.5/forecast?"
                    f"lat={lat}&lon={lon}&appid={OPENWEATHER_API_KEY}&units=metric"
                )
            else:
                cur_url = (
                    "https://api.openweathermap.org/data/2.5/weather?"
                    f"q={city}&appid={OPENWEATHER_API_KEY}&units=metric"
                )
                fore_url = (
                    "https://api.openweathermap.org/data/2.5/forecast?"
                    f"q={city}&appid={OPENWEATHER_API_KEY}&units=metric"
                )

            cr = await hc.get(cur_url)
            fr = await hc.get(fore_url)

            if cr.status_code == 401:
                return JSONResponse(
                    {
                        "error": "❌ தவறான API Key! openweathermap.org-ல் இருந்து சரியான key பெறவும்."
                    }
                )
            if cr.status_code == 404:
                return JSONResponse(
                    {
                        "error": "❌ நகர் கண்டுபிடிக்கவில்லை. ஆங்கிலத்தில் நகர் பெயர் உள்ளிடவும் (எ.கா: Chennai, Madurai)."
                    }
                )
            if cr.status_code != 200:
                return JSONResponse(
                    {"error": f"வானிலை API பிழை: HTTP {cr.status_code}"}
                )

            cd = cr.json()
            fd = fr.json()
            city_name = cd.get("name", "Unknown")
            today = {
                "temp": round(cd["main"]["temp"]),
                "feels": round(cd["main"]["feels_like"]),
                "temp_min": round(cd["main"]["temp_min"]),
                "temp_max": round(cd["main"]["temp_max"]),
                "humidity": cd["main"]["humidity"],
                "wind": round(cd["wind"]["speed"] * 3.6),
                "desc": cd["weather"][0]["description"],
                "icon": get_icon(cd["weather"][0]["description"]),
            }

            from datetime import datetime, timedelta

            base = datetime.now()
            fore_map = {}
            for item in fd.get("list", []):
                d = item["dt_txt"][:10]
                if d not in fore_map:
                    fore_map[d] = item

            days = []
            for off in [-2, -1, 0, 1, 2]:
                target = base + timedelta(days=off)
                tstr = target.strftime("%Y-%m-%d")
                dname = DAYS_TA[target.weekday()]
                ddate = target.strftime("%d/%m")
                if off == 0:
                    days.append(
                        {
                            "day": dname,
                            "date": ddate,
                            "is_today": True,
                            "is_past": False,
                            "temp": today["temp"],
                            "temp_min": today["temp_min"],
                            "temp_max": today["temp_max"],
                            "humidity": today["humidity"],
                            "wind": today["wind"],
                            "desc": today["desc"],
                            "icon": today["icon"],
                        }
                    )
                elif tstr in fore_map:
                    fi = fore_map[tstr]
                    days.append(
                        {
                            "day": dname,
                            "date": ddate,
                            "is_today": False,
                            "is_past": off < 0,
                            "temp": round(fi["main"]["temp"]),
                            "temp_min": round(fi["main"]["temp_min"]),
                            "temp_max": round(fi["main"]["temp_max"]),
                            "humidity": fi["main"]["humidity"],
                            "wind": round(fi["wind"]["speed"] * 3.6),
                            "desc": fi["weather"][0]["description"],
                            "icon": get_icon(fi["weather"][0]["description"]),
                        }
                    )
                else:
                    days.append(
                        {
                            "day": dname,
                            "date": ddate,
                            "is_today": False,
                            "is_past": off < 0,
                            "temp": None,
                            "temp_min": None,
                            "temp_max": None,
                            "humidity": None,
                            "wind": None,
                            "desc": "",
                            "icon": "❓",
                        }
                    )

            return JSONResponse({"city": city_name, "today": today, "days": days})
    except Exception as e:
        return JSONResponse({"error": f"வானிலை பிழை: {str(e)}"})


# ---------- CHATS CRUD ----------
@app.post("/api/chats/save")
async def save_chat(request: Request):
    data = await request.json()
    user_id = data.get("user_id", "guest")
    conn = sqlite3.connect("farmer_chats.db")
    conn.execute(
        "INSERT OR REPLACE INTO chats VALUES (?,?,?,?,?)",
        (
            data["chat_id"],
            data["title"],
            json.dumps(data["messages"]),
            data["created_at"],
            user_id,
        ),
    )
    conn.commit()
    conn.close()
    return JSONResponse({"success": True})


@app.get("/api/chats")
async def get_chats(user_id: str = "guest"):
    conn = sqlite3.connect("farmer_chats.db")
    rows = conn.execute(
        "SELECT id,title,created_at FROM chats WHERE user_id=? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()
    return JSONResponse(
        [{"id": r[0], "title": r[1], "createdAt": r[2]} for r in rows]
    )


@app.get("/api/chats/{chat_id}")
async def get_chat(chat_id: str):
    conn = sqlite3.connect("farmer_chats.db")
    row = conn.execute(
        "SELECT id,title,messages,created_at,user_id FROM chats WHERE id=?",
        (chat_id,),
    ).fetchone()
    conn.close()
    if not row:
        return JSONResponse({"error": "Not found"})
    return JSONResponse(
        {
            "id": row[0],
            "title": row[1],
            "messages": json.loads(row[2]),
            "createdAt": row[3],
            "user_id": row[4],
        }
    )


@app.put("/api/chats/{chat_id}/rename")
async def rename_chat(chat_id: str, request: Request):
    data = await request.json()
    title = data.get("title", "").strip()
    if not title:
        return JSONResponse(
            {"success": False, "error": "பெயர் காலியாக இருக்க முடியாது"},
            status_code=400,
        )
    conn = sqlite3.connect("farmer_chats.db")
    conn.execute("UPDATE chats SET title=? WHERE id=?", (title, chat_id))
    conn.commit()
    conn.close()
    return JSONResponse({"success": True, "title": title})


@app.delete("/api/chats/{chat_id}")
async def delete_chat(chat_id: str):
    conn = sqlite3.connect("farmer_chats.db")
    conn.execute("DELETE FROM chats WHERE id=?", (chat_id,))
    conn.commit()
    conn.close()
    return JSONResponse({"success": True})


## ---------- FERTILIZER OCR ----------
@app.post("/api/fertilizer-ocr")
async def fertilizer_ocr(file: UploadFile = File(...)):
    try:
        image_bytes = await file.read()
        if not image_bytes:
            return JSONResponse(
                {"success": False, "error": "படம் காலியாக உள்ளது."}
            )

        mime = file.content_type or "image/jpeg"
        image_data_url = (
            f"data:{mime};base64,"
            f"{base64.b64encode(image_bytes).decode()}"
        )

        prompt = """
இந்த படத்தில் இருக்கும் உர / பூச்சிமருந்து / இரசாயன பாட்டில் அல்லது பையின் லேபலை வாசிக்கவும்.
கண்டுபிடிக்க வேண்டியது:
1. பொருள் பெயர்
2. தெரியும் ஆங்கில லேபல் உரை
3. dosage / usage instructions
4. அதை எளிய தமிழில் மொழிபெயர்த்து கொடுக்கவும்
5. அளவு தெளிவாக தெரியவில்லை என்றால் அதை நேராக சொல்லவும்
6. ஆபத்தான அளவை யூகிக்க வேண்டாம்

JSON மட்டும் return செய்யவும்:
{
  "product_name": "",
  "label_text": "",
  "dosage_english": "",
  "dosage_tamil": "",
  "warning_tamil": ""
}
"""

        completion = groq_client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": image_data_url},
                        },
                    ],
                }
            ],
            temperature=0.2,
            max_tokens=800,
        )

        raw = (completion.choices[0].message.content or "").strip()

        # --- smarter JSON extraction ---
        json_str = raw

        # 1) Look for ```json ... ``` or ``` ... ``` blocks
        m = re.search(r"```(?:json)?(.*)```", raw, re.DOTALL | re.IGNORECASE)
        if m:
            json_str = m.group(1).strip()

        # 2) If not a clean {..}, try to grab first {...} block
        if not (json_str.strip().startswith("{") and json_str.strip().endswith("}")):
            m2 = re.search(r"\{.*\}", raw, re.DOTALL)
            if m2:
                json_str = m2.group(0).strip()

        try:
            data = json.loads(json_str)
        except Exception:
            return JSONResponse(
                {
                    "success": True,
                    "product_name": "",
                    "label_text": raw,
                    "dosage_english": "",
                    "dosage_tamil": "AI பதிலை JSON ஆகப் பிரிக்க முடியவில்லை. மேலே உள்ள உரையை சரிபார்க்கவும்.",
                    "warning_tamil": "அளவு தெளிவாக தெரியாவிட்டால் பயன்படுத்துவதற்கு முன் உறுதி செய்யவும்.",
                }
            )

        return JSONResponse(
            {
                "success": True,
                "product_name": data.get("product_name", ""),
                "label_text": data.get("label_text", ""),
                "dosage_english": data.get("dosage_english", ""),
                "dosage_tamil": data.get("dosage_tamil", ""),
                "warning_tamil": data.get("warning_tamil", ""),
            }
        )

    except Exception as e:
        return JSONResponse(
            {"success": False, "error": f"{type(e).__name__}: {str(e)}"}
        )

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)