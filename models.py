from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

# Tabela de Utilizadores
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    nome = db.Column(db.String(100), nullable=False)
    foto = db.Column(db.String(255))
    codigo_afiliado = db.Column(db.String(20), unique=True, nullable=False)
    saldo_carteira = db.Column(db.Float, default=0.0)
    is_admin = db.Column(db.Boolean, default=False)
    
    # Relações
    pedidos = db.relationship('Order', backref='comprador', lazy=True)
    saques = db.relationship('Withdrawal', backref='utilizador', lazy=True)

# Tabela de Produtos (Beats, T-shirts, Ingressos)
class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    tipo = db.Column(db.String(20), nullable=False) # 'fisico' ou 'digital'
    preco = db.Column(db.Float, nullable=False)
    comissao_percentual = db.Column(db.Float, default=10.0) # ex: 10%
    ficheiro_download = db.Column(db.String(255), nullable=True) # Para Beats/Músicas

# Tabela de Encomendas / Vendas
class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    afiliado_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True) # Afiliado que indicou
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    valor_pago = db.Column(db.Float, nullable=False)
    localizacao_entrega = db.Column(db.Text, nullable=True) # Apenas produtos físicos
    estado = db.Column(db.String(20), default='Pendente') # 'Pendente', 'Pago', 'Entregue'
    data = db.Column(db.DateTime, default=datetime.utcnow)

# Tabela de Pedidos de Saque
class Withdrawal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    valor = db.Column(db.Float, nullable=False)
    dados_bancarios = db.Column(db.Text, nullable=False)
    estado = db.Column(db.String(20), default='Solicitado') # 'Solicitado', 'Pago'
    data = db.Column(db.DateTime, default=datetime.utcnow)