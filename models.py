from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

# Association table: which users handle which categories
category_handlers = db.Table(
    'category_handlers',
    db.Column('category_id', db.Integer, db.ForeignKey('category.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True)
    role = db.Column(db.String(20), nullable=False, default='resitel')  # zadavatel / resitel / admin

    submitted_requests = db.relationship('Request', foreign_keys='Request.zadavatel_id', backref='zadavatel', lazy=True)
    assigned_requests = db.relationship('Request', foreign_keys='Request.resitel_id', backref='resitel', lazy=True)

    def __repr__(self):
        return f'<User {self.name}>'


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.String(255))

    # Users responsible for this category
    handlers = db.relationship('User', secondary=category_handlers, backref='handled_categories')
    requests = db.relationship('Request', backref='category', lazy=True)

    def __repr__(self):
        return f'<Category {self.name}>'


class Request(db.Model):
    __tablename__ = 'request'

    id = db.Column(db.Integer, primary_key=True)
    nazev = db.Column(db.String(200), nullable=False)
    popis = db.Column(db.Text, nullable=False)
    kategorie_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    zadavatel_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    resitel_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    # Workflow statuses: zalozeno / v_reseni / vyreseno / zamitnuto
    stav = db.Column(db.String(30), nullable=False, default='novy')
    reseni = db.Column(db.Text, nullable=True)

    vytvoreno = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    zmeneno = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    uzavreno = db.Column(db.DateTime, nullable=True)

    email_odeslan = db.Column(db.Boolean, nullable=False, default=False)

    email_logs = db.relationship('EmailLog', backref='request', lazy=True)

    STAVY = {
        'novy': 'Nový',
        'zalozeno': 'Založeno',
        'v_reseni': 'V řešení',
        'vyreseno': 'Vyřešeno',
        'zamitnuto': 'Zamítnuto',
    }

    def stav_label(self):
        return self.STAVY.get(self.stav, self.stav)

    def stav_css(self):
        css = {
            'novy': 'secondary',
            'zalozeno': 'primary',
            'v_reseni': 'warning',
            'vyreseno': 'success',
            'zamitnuto': 'danger',
        }
        return css.get(self.stav, 'secondary')

    def __repr__(self):
        return f'<Request #{self.id} {self.nazev}>'


class EmailLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey('request.id'), nullable=False)
    odeslano_kdy = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    prijemci = db.Column(db.Text, nullable=False)   # comma-separated emails
    predmet = db.Column(db.String(200), nullable=False)
    typ = db.Column(db.String(50), nullable=False, default='zalozeni')  # zalozeni / aktualizace

    def __repr__(self):
        return f'<EmailLog req={self.request_id} {self.odeslano_kdy}>'
