import os
import sqlite3
import re
import uuid
import urllib.parse
import requests
from flask import Flask, render_template, request, redirect, url_for, jsonify, session, send_from_directory
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix
from oauthlib.oauth2 import WebApplicationClient
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "tropa_do_cia_secret_key_suprema")

# --- CONFIGURAÇÃO PARA RECONHECER O PROXY DO DEV TUNNEL / NGROK ---
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# --- CONFIGURAÇÃO GOOGLE OAUTH 2.0 ---
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"

# E-mail do Administrador Principal
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "rafaellucianodasilva02@gmail.com")

google_client = WebApplicationClient(GOOGLE_CLIENT_ID) if GOOGLE_CLIENT_ID else None

# Configurações de Upload
UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp3', 'wav'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# Número de WhatsApp para vendas em Angola
WHATSAPP_NUMBER = "244931412339"

def get_db_connection():
    conn = sqlite3.connect('tropa_cia.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                google_id TEXT UNIQUE,
                nome TEXT NOT NULL,
                email TEXT NOT NULL,
                foto TEXT,
                codigo_ref TEXT UNIQUE,
                saldo_kz REAL DEFAULT 0.0,
                badge TEXT DEFAULT 'FA_OFICIAL'
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS musicas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                artista TEXT NOT NULL,
                categoria TEXT DEFAULT 'Geral',
                is_vip INTEGER DEFAULT 0,
                capa TEXT,
                audio TEXT,
                likes INTEGER DEFAULT 0
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS produtos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                preco TEXT NOT NULL,
                imagem TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS vendas_merch (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                produto_id INTEGER,
                nome_cliente TEXT,
                telefone TEXT,
                endereco TEXT,
                total_kz REAL,
                afiliado_id INTEGER,
                estado TEXT DEFAULT 'Pendente'
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS saques (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario_id INTEGER,
                valor_kz REAL,
                iban TEXT,
                estado TEXT DEFAULT 'Pendente',
                data TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                youtube_id TEXT NOT NULL
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS comentarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                musica_id INTEGER,
                usuario TEXT NOT NULL,
                texto TEXT NOT NULL,
                data TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS beats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                bpm INTEGER,
                tom TEXT,
                preco TEXT NOT NULL,
                audio_preview TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                evento TEXT NOT NULL,
                data TEXT NOT NULL,
                local TEXT NOT NULL,
                estado TEXT DEFAULT 'Confirmado'
            )
        ''')

init_db()

def extrair_youtube_id(url):
    pattern = r'(?:https?:\/\/)?(?:www\.)?(?:youtube\.com\/(?:[^\/\n\s]+\/\S+\/|(?:v|e(?:mbed)?)\/|\S*?[?&]v=)|youtu\.be\/)([a-zA-Z0-9_-]{11})'
    match = re.search(pattern, url)
    return match.group(1) if match else url

# --- ROTAS DE AUTENTICAÇÃO GOOGLE ---
@app.route('/login/google')
def login_google():
    if not google_client:
        return "Configuração do Google OAuth ausente no servidor.", 500

    ref = request.args.get('ref')
    if ref:
        session['ref_code'] = ref

    google_provider_cfg = requests.get(GOOGLE_DISCOVERY_URL).json()
    authorization_endpoint = google_provider_cfg["authorization_endpoint"]

    request_uri = google_client.prepare_request_uri(
        authorization_endpoint,
        redirect_uri=url_for('google_callback', _external=True),
        scope=["openid", "email", "profile"],
    )
    return redirect(request_uri)

@app.route('/login/google/callback')
def google_callback():
    code = request.args.get("code")
    google_provider_cfg = requests.get(GOOGLE_DISCOVERY_URL).json()
    token_endpoint = google_provider_cfg["token_endpoint"]

    token_url, headers, body = google_client.prepare_token_request(
        token_endpoint,
        authorization_response=request.url,
        redirect_url=url_for('google_callback', _external=True),
        code=code
    )
    token_response = requests.post(
        token_url,
        headers=headers,
        data=body,
        auth=(GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET),
    )
    google_client.parse_request_body_response(token_response.text)

    userinfo_endpoint = google_provider_cfg["userinfo_endpoint"]
    uri, headers, body = google_client.add_token(userinfo_endpoint)
    userinfo_response = requests.get(uri, headers=headers, data=body).json()

    if userinfo_response.get("email_verified"):
        google_id = userinfo_response["sub"]
        email = userinfo_response["email"]
        nome = userinfo_response["name"]
        foto = userinfo_response.get("picture", "")
    else:
        return "Erro de autenticação na conta Google.", 400

    with get_db_connection() as conn:
        user = conn.execute('SELECT * FROM usuarios WHERE google_id = ?', (google_id,)).fetchone()

        if not user:
            codigo_ref = str(uuid.uuid4())[:8]
            conn.execute('INSERT INTO usuarios (google_id, nome, email, foto, codigo_ref) VALUES (?, ?, ?, ?, ?)',
                         (google_id, nome, email, foto, codigo_ref))
            user = conn.execute('SELECT * FROM usuarios WHERE google_id = ?', (google_id,)).fetchone()

    session['user_id'] = user['id']
    session['user_email'] = user['email']
    session['user_nome'] = user['nome']
    session['user_foto'] = user['foto']

    if email == ADMIN_EMAIL:
        return redirect(url_for('admin'))
    
    return redirect(url_for('index'))

@app.route('/logout')
def logout():
    for key in ['user_id', 'user_email', 'user_nome', 'user_foto']:
        session.pop(key, None)
    return redirect(url_for('index'))

# --- ROTA PRINCIPAL ---
@app.route('/')
def index():
    ref = request.args.get('ref')
    if ref:
        session['ref_code'] = ref

    conn = get_db_connection()
    musicas = conn.execute('SELECT * FROM musicas WHERE is_vip = 0 ORDER BY id DESC').fetchall()
    musicas_vip = conn.execute('SELECT * FROM musicas WHERE is_vip = 1 ORDER BY id DESC').fetchall()
    produtos = conn.execute('SELECT * FROM produtos ORDER BY id DESC').fetchall()
    videos = conn.execute('SELECT * FROM videos ORDER BY id DESC').fetchall()
    comentarios = conn.execute('SELECT * FROM comentarios ORDER BY id DESC LIMIT 10').fetchall()
    beats = conn.execute('SELECT * FROM beats ORDER BY id DESC').fetchall()
    shows = conn.execute('SELECT * FROM shows ORDER BY id DESC').fetchall()
    
    current_user = None
    if 'user_id' in session:
        current_user = conn.execute('SELECT * FROM usuarios WHERE id = ?', (session['user_id'],)).fetchone()

    conn.close()

    return render_template('index.html', 
                           musicas=musicas, 
                           musicas_vip=musicas_vip,
                           produtos=produtos, 
                           videos=videos, 
                           comentarios=comentarios,
                           beats=beats,
                           shows=shows,
                           whatsapp_number=WHATSAPP_NUMBER,
                           current_user=current_user,
                           admin_email=ADMIN_EMAIL)

# --- PERFIL E CARTEIRA DIGITAL DE AFILIADO ---
@app.route('/perfil')
def perfil():
    if 'user_id' not in session:
        return redirect(url_for('login_google'))

    conn = get_db_connection()
    user = conn.execute('SELECT * FROM usuarios WHERE id = ?', (session['user_id'],)).fetchone()
    saques = conn.execute('SELECT * FROM saques WHERE usuario_id = ? ORDER BY id DESC', (session['user_id'],)).fetchall()
    vendas = conn.execute('SELECT * FROM vendas_merch WHERE afiliado_id = ? ORDER BY id DESC', (session['user_id'],)).fetchall()
    conn.close()

    return render_template('profile.html', user=user, saques=saques, vendas=vendas)

# --- SOLICITAR SAQUE DE COMISSÕES ---
@app.route('/perfil/saque', methods=['POST'])
def solicitar_saque():
    if 'user_id' not in session:
        return redirect(url_for('login_google'))

    try:
        valor = float(request.form.get('valor', 0))
    except ValueError:
        valor = 0.0

    iban = request.form.get('iban', '').strip()

    with get_db_connection() as conn:
        user = conn.execute('SELECT * FROM usuarios WHERE id = ?', (session['user_id'],)).fetchone()

        if user and valor >= 5000 and user['saldo_kz'] >= valor and iban:
            conn.execute('UPDATE usuarios SET saldo_kz = saldo_kz - ? WHERE id = ?', (valor, user['id']))
            conn.execute('INSERT INTO saques (usuario_id, valor_kz, iban) VALUES (?, ?, ?)', (user['id'], valor, iban))

    return redirect(url_for('perfil'))

# --- CHECKOUT DE MERCH COM COMISSÃO DE AFILIADO E REDIRECIONAMENTO WHATSAPP ---
@app.route('/checkout/merch', methods=['POST'])
def checkout_merch():
    produto_id = request.form.get('produto_id')
    nome = request.form.get('nome')
    telefone = request.form.get('telefone')
    endereco = request.form.get('endereco')

    with get_db_connection() as conn:
        produto = conn.execute('SELECT * FROM produtos WHERE id = ?', (produto_id,)).fetchone()

        if not produto:
            return redirect(url_for('index'))

        try:
            preco_limpo = float(re.sub(r'[^\d.]', '', str(produto['preco']).replace(',', '.')))
        except ValueError:
            preco_limpo = 0.0

        afiliado_id = None
        if 'ref_code' in session:
            afiliado = conn.execute('SELECT * FROM usuarios WHERE codigo_ref = ?', (session['ref_code'],)).fetchone()
            if afiliado:
                afiliado_id = afiliado['id']
                comissao = preco_limpo * 0.10
                conn.execute('UPDATE usuarios SET saldo_kz = saldo_kz + ? WHERE id = ?', (comissao, afiliado['id']))

        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO vendas_merch (produto_id, nome_cliente, telefone, endereco, total_kz, afiliado_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (produto_id, nome, telefone, endereco, preco_limpo, afiliado_id))

    mensagem = (
        f"🔥 *NOVA ENCOMENDA DE MERCH - TROPA DO C.I.A.*\n\n"
        f"📦 *Produto:* {produto['nome']}\n"
        f"💰 *Valor:* {produto['preco']} Kz\n\n"
        f"👤 *Cliente:* {nome}\n"
        f"📞 *Contacto:* {telefone}\n"
        f"📍 *Endereço de Entrega:* {endereco}"
    )

    texto_encoded = urllib.parse.quote(mensagem)
    whatsapp_url = f"https://wa.me/{WHATSAPP_NUMBER}?text={texto_encoded}"

    return redirect(whatsapp_url)

# --- TELA DE ESPERA DE DOWNLOAD (5s COM MONETIZAÇÃO) ---
@app.route('/baixar/<path:filename>')
def preparar_download(filename):
    if 'user_id' not in session:
        return redirect(url_for('login_google'))
    return render_template('download_wait.html', filename=filename)

# --- DOWNLOAD REAL DE MP3 ---
@app.route('/download/<path:filename>')
def download_file(filename):
    if 'user_id' not in session:
        return redirect(url_for('login_google'))
    return send_from_directory('static', filename, as_attachment=True)

# --- ROTAS DE INTERAÇÃO ---
@app.route('/like/<int:musica_id>', methods=['POST'])
def curtir_musica(musica_id):
    with get_db_connection() as conn:
        conn.execute('UPDATE musicas SET likes = likes + 1 WHERE id = ?', (musica_id,))
        musica = conn.execute('SELECT likes FROM musicas WHERE id = ?', (musica_id,)).fetchone()
    
    if musica:
        return jsonify({'success': True, 'likes': musica['likes']})
    return jsonify({'success': False}), 404

@app.route('/comentar', methods=['POST'])
def comentar():
    usuario = request.form.get('usuario')
    texto = request.form.get('texto')
    if usuario and texto:
        with get_db_connection() as conn:
            conn.execute('INSERT INTO comentarios (usuario, texto) VALUES (?, ?)', (usuario, texto))
    return redirect(url_for('index'))

# --- PAINEL ADMIN COMPLETO E PROTEGIDO ---
@app.route('/admin')
def admin():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('perfil'))

    conn = get_db_connection()

    total_users = conn.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0]
    total_musicas = conn.execute('SELECT COUNT(*) FROM musicas').fetchone()[0]
    total_vendas = conn.execute('SELECT COUNT(*) FROM vendas_merch').fetchone()[0]
    total_faturamento = conn.execute('SELECT SUM(total_kz) FROM vendas_merch').fetchone()[0] or 0.0

    utilizadores = conn.execute('SELECT * FROM usuarios ORDER BY id DESC').fetchall()
    top_afiliados = conn.execute('SELECT * FROM usuarios WHERE saldo_kz > 0 ORDER BY saldo_kz DESC LIMIT 10').fetchall()

    musicas = conn.execute('SELECT * FROM musicas ORDER BY id DESC').fetchall()
    produtos = conn.execute('SELECT * FROM produtos ORDER BY id DESC').fetchall()
    videos = conn.execute('SELECT * FROM videos ORDER BY id DESC').fetchall()
    beats = conn.execute('SELECT * FROM beats ORDER BY id DESC').fetchall()
    shows = conn.execute('SELECT * FROM shows ORDER BY id DESC').fetchall()
    comentarios = conn.execute('SELECT * FROM comentarios ORDER BY id DESC').fetchall()
    saques = conn.execute('SELECT s.*, u.nome FROM saques s JOIN usuarios u ON s.usuario_id = u.id ORDER BY s.id DESC').fetchall()
    
    vendas = conn.execute('''
        SELECT v.*, p.nome as produto_nome 
        FROM vendas_merch v 
        LEFT JOIN produtos p ON v.produto_id = p.id 
        ORDER BY v.id DESC
    ''').fetchall()
    
    conn.close()
    return render_template('admin.html', 
                           total_users=total_users,
                           total_musicas=total_musicas,
                           total_vendas=total_vendas,
                           total_faturamento=total_faturamento,
                           utilizadores=utilizadores,
                           top_afiliados=top_afiliados,
                           musicas=musicas, 
                           produtos=produtos, 
                           videos=videos, 
                           beats=beats, 
                           shows=shows, 
                           comentarios=comentarios,
                           saques=saques,
                           vendas=vendas)

@app.route('/admin/aprovar_saque/<int:saque_id>')
def aprovar_saque(saque_id):
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    with get_db_connection() as conn:
        conn.execute('UPDATE saques SET estado = "Concluído" WHERE id = ?', (saque_id,))
    return redirect(url_for('admin'))

# --- ROTAS DE DELEÇÃO COMPLETAS NO ADMIN ---
@app.route('/admin/deletar_musica/<int:id>')
def deletar_musica(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM musicas WHERE id = ?', (id,))
    return redirect(url_for('admin'))

@app.route('/admin/deletar_produto/<int:id>')
def deletar_produto(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM produtos WHERE id = ?', (id,))
    return redirect(url_for('admin'))

@app.route('/admin/deletar_beat/<int:id>')
def deletar_beat(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM beats WHERE id = ?', (id,))
    return redirect(url_for('admin'))

@app.route('/admin/deletar_show/<int:id>')
def deletar_show(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM shows WHERE id = ?', (id,))
    return redirect(url_for('admin'))

@app.route('/admin/deletar_video/<int:id>')
def deletar_video(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM videos WHERE id = ?', (id,))
    return redirect(url_for('admin'))

@app.route('/admin/deletar_comentario/<int:id>')
def deletar_comentario(id):
    if 'user_email' in session and session['user_email'] == ADMIN_EMAIL:
        with get_db_connection() as conn:
            conn.execute('DELETE FROM comentarios WHERE id = ?', (id,))
    return redirect(url_for('admin'))

# --- ROTAS DE ADIÇÃO NO ADMIN ---
@app.route('/admin/add_musica', methods=['POST'])
def add_musica():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    titulo = request.form.get('titulo')
    artista = request.form.get('artista')
    is_vip = 1 if request.form.get('is_vip') else 0
    capa_file = request.files.get('capa')
    audio_file = request.files.get('audio')
    capa_path, audio_path = '', ''

    if capa_file:
        capa_filename = secure_filename(capa_file.filename)
        capa_file.save(os.path.join(app.config['UPLOAD_FOLDER'], capa_filename))
        capa_path = f'uploads/{capa_filename}'

    if audio_file:
        audio_filename = secure_filename(audio_file.filename)
        audio_file.save(os.path.join(app.config['UPLOAD_FOLDER'], audio_filename))
        audio_path = f'uploads/{audio_filename}'

    with get_db_connection() as conn:
        conn.execute('INSERT INTO musicas (titulo, artista, is_vip, capa, audio) VALUES (?, ?, ?, ?, ?)',
                     (titulo, artista, is_vip, capa_path, audio_path))
    return redirect(url_for('admin'))

@app.route('/admin/add_produto', methods=['POST'])
def add_produto():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    nome = request.form.get('nome')
    preco = request.form.get('preco')
    imagem_file = request.files.get('imagem')
    img_path = ''

    if imagem_file:
        img_filename = secure_filename(imagem_file.filename)
        imagem_file.save(os.path.join(app.config['UPLOAD_FOLDER'], img_filename))
        img_path = f'uploads/{img_filename}'

    with get_db_connection() as conn:
        conn.execute('INSERT INTO produtos (nome, preco, imagem) VALUES (?, ?, ?)', (nome, preco, img_path))
    return redirect(url_for('admin'))

@app.route('/admin/add_video', methods=['POST'])
def add_video():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    titulo = request.form.get('titulo')
    youtube_url = request.form.get('youtube_url')
    youtube_id = extrair_youtube_id(youtube_url)

    with get_db_connection() as conn:
        conn.execute('INSERT INTO videos (titulo, youtube_id) VALUES (?, ?)', (titulo, youtube_id))
    return redirect(url_for('admin'))

@app.route('/admin/add_beat', methods=['POST'])
def add_beat():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    titulo = request.form.get('titulo')
    bpm = request.form.get('bpm')
    tom = request.form.get('tom')
    preco = request.form.get('preco')
    audio_file = request.files.get('audio')
    audio_path = ''

    if audio_file:
        audio_filename = secure_filename(audio_file.filename)
        audio_file.save(os.path.join(app.config['UPLOAD_FOLDER'], audio_filename))
        audio_path = f'uploads/{audio_filename}'

    with get_db_connection() as conn:
        conn.execute('INSERT INTO beats (titulo, bpm, tom, preco, audio_preview) VALUES (?, ?, ?, ?, ?)',
                     (titulo, bpm, tom, preco, audio_path))
    return redirect(url_for('admin'))

@app.route('/admin/add_show', methods=['POST'])
def add_show():
    if 'user_email' not in session or session['user_email'] != ADMIN_EMAIL:
        return redirect(url_for('index'))

    evento = request.form.get('evento')
    data = request.form.get('data')
    local = request.form.get('local')

    with get_db_connection() as conn:
        conn.execute('INSERT INTO shows (evento, data, local) VALUES (?, ?, ?)', (evento, data, local))
    return redirect(url_for('admin'))

if __name__ == '__main__':
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
    app.run(debug=True, host='0.0.0.0', port=5000)