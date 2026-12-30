import os
import io
import base64
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory, render_template_string
from werkzeug.utils import secure_filename

# ============================================================
# NOVA AI STUDIO - single-file image generation web app
#
# Install:
#   pip install flask openai python-dotenv
#
# Optional local model support:
#   pip install torch diffusers transformers accelerate safetensors
#
# Run:
#   Set OPENAI_API_KEY in your environment, then:
#   python app.py
#
# Open:
#   http://127.0.0.1:5000
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "generated"
DB_PATH = BASE_DIR / "history.db"
OUTPUT_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["JSON_AS_ASCII"] = False

STYLES = {
    "auto": "",
    "photorealistic": "Photorealistic photography, natural details, realistic lighting.",
    "anime": "High-quality Japanese anime illustration, expressive clean line art.",
    "3d": "Polished 3D render, detailed materials, professional studio lighting.",
    "illustration": "Detailed digital illustration, balanced composition.",
    "fantasy": "Fantasy concept art, atmospheric lighting, imaginative environment.",
    "pixel": "Crisp pixel art, carefully designed limited color palette.",
    "watercolor": "Traditional watercolor painting, delicate pigment textures.",
    "cinematic": "Cinematic composition, dramatic but natural lighting, film still.",
    "product": "Professional commercial product photography, clean presentation.",
    "architecture": "Architectural visualization, accurate perspective, refined materials."
}

SIZES = {
    "square": "1024x1024",
    "portrait": "1024x1536",
    "landscape": "1536x1024"
}

HTML = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOVA AI STUDIO</title>
<style>
:root{color-scheme:dark;--bg:#0b1020;--panel:#131b31;--line:#293653;--text:#eef3ff;--muted:#9eabc5;--accent:#8b9cff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 20% 0%,#1c2850 0,transparent 36%),var(--bg);color:var(--text);font-family:Arial,sans-serif}
main{max-width:1100px;margin:36px auto;padding:0 18px}.head{margin-bottom:24px}.head h1{font-size:30px;margin:0 0 8px;letter-spacing:2px}.head p{color:var(--muted);margin:0}
.layout{display:grid;grid-template-columns:360px 1fr;gap:18px}.panel{background:rgba(19,27,49,.94);border:1px solid var(--line);border-radius:18px;padding:20px;min-width:0}
label{display:block;font-size:13px;color:#c9d4eb;margin:14px 0 7px}textarea,select,input{width:100%;border:1px solid var(--line);border-radius:10px;background:#0c1428;color:var(--text);padding:12px;font:inherit}
textarea{min-height:125px;resize:vertical}select{cursor:pointer}button{border:0;border-radius:11px;background:linear-gradient(120deg,#788cff,#a77cff);color:#fff;font-weight:700;padding:13px 16px;cursor:pointer;width:100%;margin-top:18px}button:disabled{opacity:.55;cursor:wait}
.small{font-size:12px;color:var(--muted);line-height:1.5}.result{min-height:430px;display:flex;align-items:center;justify-content:center;background:#0b1224;border:1px dashed #354363;border-radius:14px;overflow:hidden}
.result img{display:block;max-width:100%;max-height:650px;object-fit:contain}.placeholder{text-align:center;color:var(--muted);padding:30px}
.actions{display:flex;gap:10px;margin-top:12px}.actions a{flex:1;text-align:center;text-decoration:none;color:#fff;background:#263455;padding:11px;border-radius:10px}
.status{margin-top:12px;color:#b8c7e8;font-size:13px;min-height:20px}.history{display:grid;grid-template-columns:repeat(auto-fill,minmax(125px,1fr));gap:10px;margin-top:14px}.history img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:10px;border:1px solid var(--line)}
@media(max-width:800px){.layout{grid-template-columns:1fr}.result{min-height:300px}main{margin-top:22px}}
</style>
</head>
<body>
<main>
  <header class="head">
    <h1>NOVA AI STUDIO</h1>
    <p>상상한 장면을 이미지로 만드는 나만의 AI 스튜디오</p>
  </header>
  <section class="layout">
    <div class="panel">
      <label for="prompt">이미지 설명</label>
      <textarea id="prompt" maxlength="2000" placeholder="예: 푸른 바다 위를 날아가는 작은 흰색 드래곤, 석양, 판타지 일러스트"></textarea>
      <label for="style">그림 스타일</label>
      <select id="style">
        <option value="auto">자동</option><option value="photorealistic">실사</option>
        <option value="anime">애니메이션</option><option value="3d">3D 렌더</option>
        <option value="illustration">일러스트</option><option value="fantasy">판타지</option>
        <option value="pixel">픽셀 아트</option><option value="watercolor">수채화</option>
        <option value="cinematic">시네마틱</option><option value="product">제품 사진</option>
        <option value="architecture">건축 시각화</option>
      </select>
      <label for="size">이미지 비율</label>
      <select id="size"><option value="square">정사각형</option><option value="portrait">세로형</option><option value="landscape">가로형</option></select>
      <label for="quality">품질</label>
      <select id="quality"><option value="low">빠르게</option><option value="medium" selected>표준</option><option value="high">높은 품질</option></select>
      <label for="engine">생성 엔진</label>
      <select id="engine"><option value="openai">OpenAI 클라우드 API</option><option value="local">로컬 Diffusers 모델</option></select>
      <p class="small">클라우드 엔진은 API 키와 사용 요금이 필요할 수 있어. 로컬 엔진은 별도 모델 설치와 충분한 컴퓨터 성능이 필요해.</p>
      <button id="generate" onclick="generateImage()">이미지 생성하기</button>
      <div class="status" id="status"></div>
    </div>
    <div class="panel">
      <div class="result" id="result"><div class="placeholder">생성한 이미지가 여기에 표시돼.</div></div>
      <div class="actions" id="actions" hidden><a id="download" href="#" download>이미지 다운로드</a></div>
      <h3 style="margin:24px 0 6px">최근 생성 기록</h3>
      <div class="small">이 브라우저에서 생성한 이미지 기록이 표시돼.</div>
      <div class="history" id="history"></div>
    </div>
  </section>
</main>
<script>
const statusBox=document.getElementById('status');
async function generateImage(){
  const prompt=document.getElementById('prompt').value.trim();
  if(!prompt){statusBox.textContent='먼저 이미지 설명을 입력해 줘.';return;}
  const button=document.getElementById('generate');button.disabled=true;button.textContent='생성 중...';
  statusBox.textContent='이미지를 만들고 있어. 잠시 기다려 줘.';
  document.getElementById('actions').hidden=true;
  try{
    const response=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      prompt,style:document.getElementById('style').value,size:document.getElementById('size').value,
      quality:document.getElementById('quality').value,engine:document.getElementById('engine').value
    })});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||'이미지 생성에 실패했어.');
    const img=document.createElement('img');img.src=data.url;img.alt='생성된 이미지';
    const result=document.getElementById('result');result.innerHTML='';result.appendChild(img);
    const link=document.getElementById('download');link.href=data.url;link.download=data.filename;
    document.getElementById('actions').hidden=false;statusBox.textContent='이미지 생성 완료!';
    loadHistory();
  }catch(error){statusBox.textContent='오류: '+error.message;}
  finally{button.disabled=false;button.textContent='이미지 생성하기';}
}
async function loadHistory(){
  try{
    const response=await fetch('/api/history');const items=await response.json();
    const box=document.getElementById('history');box.innerHTML='';
    items.forEach(item=>{const img=document.createElement('img');img.src=item.url;img.alt='이전 생성 이미지';img.title=item.prompt;img.onclick=()=>{document.getElementById('result').innerHTML='';document.getElementById('result').appendChild(img.cloneNode());const link=document.getElementById('download');link.href=item.url;link.download=item.filename;document.getElementById('actions').hidden=false;};box.appendChild(img);});
  }catch(e){}
}
loadHistory();
</script>
</body>
</html>"""


def db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    with db_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                prompt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def generate_with_openai(prompt, size, quality):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY 환경변수를 설정해야 해.")

    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError("OpenAI 패키지가 없어. pip install openai 를 실행해 줘.")

    client = OpenAI(api_key=api_key)
    model = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare")
    result = client.images.generate(
        model=model,
        prompt=prompt,
        size=size,
        quality=quality,
        n=1
    )
    return base64.b64decode(result.data[0].b64_json)


def generate_with_diffusers(prompt, size):
    try:
        import torch
        from diffusers import AutoPipelineForText2Image
    except ImportError:
        raise RuntimeError(
            "로컬 생성 기능을 쓰려면 torch와 diffusers를 설치해야 해. "
            "pip install torch diffusers transformers accelerate safetensors"
        )

    model_id = os.getenv("LOCAL_MODEL_ID", "stabilityai/sdxl-turbo")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    pipeline = AutoPipelineForText2Image.from_pretrained(
        model_id,
        torch_dtype=dtype,
        use_safetensors=True
    )
    pipeline = pipeline.to(device)

    width, height = map(int, size.split("x"))
    # 로컬 모델의 메모리 사용량을 줄이기 위해 크기를 조정
    scale = min(1.0, 768 / max(width, height))
    width = max(512, int(width * scale) // 8 * 8)
    height = max(512, int(height * scale) // 8 * 8)

    result = pipeline(
        prompt=prompt,
        width=width,
        height=height,
        num_inference_steps=4 if "turbo" in model_id.lower() else 25
    )
    image = result.images[0]
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    del pipeline
    if device == "cuda":
        torch.cuda.empty_cache()
    return buffer.getvalue()


@app.get("/")
def home():
    return render_template_string(HTML)


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/generate")
def generate():
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt", "")).strip()

    if not prompt:
        return jsonify({"error": "이미지 설명을 입력해 줘."}), 400
    if len(prompt) > 2000:
        return jsonify({"error": "이미지 설명은 2000자 이하로 입력해 줘."}), 400

    style = data.get("style", "auto")
    size_key = data.get("size", "square")
    quality = data.get("quality", "medium")
    engine = data.get("engine", "openai")

    if style not in STYLES or size_key not in SIZES:
        return jsonify({"error": "지원하지 않는 스타일 또는 이미지 비율이야."}), 400
    if quality not in {"low", "medium", "high"}:
        return jsonify({"error": "지원하지 않는 품질 설정이야."}), 400
    if engine not in {"openai", "local"}:
        return jsonify({"error": "지원하지 않는 생성 엔진이야."}), 400

    final_prompt = prompt
    if STYLES[style]:
        final_prompt = f"{prompt}\n\nStyle direction: {STYLES[style]}"

    try:
        if engine == "openai":
            image_bytes = generate_with_openai(final_prompt, SIZES[size_key], quality)
        else:
            image_bytes = generate_with_diffusers(final_prompt, SIZES[size_key])

        filename = f"{uuid.uuid4().hex}.png"
        (OUTPUT_DIR / filename).write_bytes(image_bytes)

        with db_connection() as conn:
            conn.execute(
                "INSERT INTO images(filename, prompt, created_at) VALUES (?, ?, ?)",
                (filename, prompt, datetime.now().isoformat(timespec="seconds"))
            )

        return jsonify({
            "success": True,
            "filename": filename,
            "url": f"/generated/{filename}"
        })
    except Exception as exc:
        # 실제 서비스에서는 상세 오류를 서버 로그에만 기록하는 것이 안전해.
        app.logger.exception("Image generation failed")
        return jsonify({"error": str(exc)}), 500


@app.get("/api/history")
def history():
    with db_connection() as conn:
        rows = conn.execute(
            "SELECT filename, prompt, created_at FROM images ORDER BY id DESC LIMIT 30"
        ).fetchall()

    return jsonify([
        {
            "filename": row["filename"],
            "prompt": row["prompt"],
            "created_at": row["created_at"],
            "url": f"/generated/{row['filename']}"
        }
        for row in rows
    ])


@app.get("/generated/<path:filename>")
def generated_file(filename):
    safe_name = secure_filename(filename)
    return send_from_directory(OUTPUT_DIR, safe_name, as_attachment=False)


if __name__ == "__main__":
    initialize_database()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
