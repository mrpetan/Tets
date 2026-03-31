from datetime import datetime
from flask import Flask, render_template, redirect, url_for, request as flask_request, flash, session
from flask_mail import Mail, Message
from models import db, User, Category, Request, EmailLog
from config import Config

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
mail = Mail(app)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def send_request_email(req: Request) -> bool:
    """Send notification email for a new request. Returns True on success."""
    category = Category.query.get(req.kategorie_id)
    zadavatel = User.query.get(req.zadavatel_id)

    recipients = set()
    if zadavatel and zadavatel.email:
        recipients.add(zadavatel.email)
    if category:
        for handler in category.handlers:
            if handler.email:
                recipients.add(handler.email)

    if not recipients:
        return False

    subject = f'[Požadavek #{req.id}] {req.nazev}'
    body = render_template(
        'email/new_request.txt',
        req=req,
        category=category,
        zadavatel=zadavatel,
    )

    try:
        msg = Message(subject=subject, recipients=list(recipients), body=body)
        mail.send(msg)

        log = EmailLog(
            request_id=req.id,
            prijemci=', '.join(sorted(recipients)),
            predmet=subject,
            typ='zalozeni',
        )
        db.session.add(log)
        req.email_odeslan = True
        req.stav = 'zalozeno'
        db.session.commit()
        return True
    except Exception as exc:
        app.logger.error('Chyba při odesílání emailu pro požadavek #%s: %s', req.id, exc)
        return False


# ---------------------------------------------------------------------------
# Routes – requests
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    stavy = flask_request.args.getlist('stav')
    query = Request.query.order_by(Request.vytvoreno.desc())
    if stavy:
        query = query.filter(Request.stav.in_(stavy))
    pozadavky = query.all()
    return render_template('index.html', pozadavky=pozadavky, stavy=Request.STAVY, aktivni_stavy=stavy)


@app.route('/pozadavek/novy', methods=['GET', 'POST'])
def novy_pozadavek():
    uzivatele = User.query.order_by(User.name).all()
    kategorie = Category.query.order_by(Category.name).all()

    if flask_request.method == 'POST':
        nazev = flask_request.form.get('nazev', '').strip()
        popis = flask_request.form.get('popis', '').strip()
        kategorie_id = flask_request.form.get('kategorie_id', type=int)
        zadavatel_id = flask_request.form.get('zadavatel_id', type=int)

        errors = []
        if not nazev:
            errors.append('Název požadavku je povinný.')
        if not popis:
            errors.append('Popis požadavku je povinný.')
        if not kategorie_id:
            errors.append('Vyberte kategorii.')
        if not zadavatel_id:
            errors.append('Vyberte zadavatele.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('novy_pozadavek.html', uzivatele=uzivatele, kategorie=kategorie)

        req = Request(
            nazev=nazev,
            popis=popis,
            kategorie_id=kategorie_id,
            zadavatel_id=zadavatel_id,
            stav='novy',
        )
        db.session.add(req)
        db.session.commit()

        # Send notification email → marks request as "zalozeno"
        sent = send_request_email(req)
        if sent:
            flash(f'Požadavek #{req.id} byl úspěšně vytvořen a notifikační email byl odeslán.', 'success')
        else:
            # If email fails, still mark as zalozeno manually
            req.stav = 'zalozeno'
            db.session.commit()
            flash(
                f'Požadavek #{req.id} byl vytvořen, ale email se nepodařilo odeslat. '
                'Zkontrolujte konfiguraci emailu.',
                'warning',
            )

        return redirect(url_for('detail_pozadavku', id=req.id))

    return render_template('novy_pozadavek.html', uzivatele=uzivatele, kategorie=kategorie)


@app.route('/pozadavek/<int:id>', methods=['GET', 'POST'])
def detail_pozadavku(id):
    req = Request.query.get_or_404(id)
    uzivatele = User.query.filter_by(role='resitel').order_by(User.name).all()
    email_logy = EmailLog.query.filter_by(request_id=id).order_by(EmailLog.odeslano_kdy.desc()).all()

    if flask_request.method == 'POST':
        action = flask_request.form.get('action')

        if action == 'resit':
            # Resolver opens the request and saves their progress → v_reseni
            reseni = flask_request.form.get('reseni', '').strip()
            resitel_id = flask_request.form.get('resitel_id', type=int)

            req.reseni = reseni
            if resitel_id:
                req.resitel_id = resitel_id

            # Transition to "v reseni" when resolver closes the form
            if req.stav == 'zalozeno':
                req.stav = 'v_reseni'
                flash('Požadavek přešel do stavu "V řešení".', 'info')

            req.zmeneno = datetime.utcnow()
            db.session.commit()
            flash('Řešení bylo uloženo.', 'success')
            return redirect(url_for('detail_pozadavku', id=req.id))

        elif action == 'uzavrit':
            # Resolver closes/resolves the request
            reseni = flask_request.form.get('reseni', '').strip()
            resitel_id = flask_request.form.get('resitel_id', type=int)

            if not reseni:
                flash('Před uzavřením vyplňte popis řešení.', 'danger')
                return render_template(
                    'detail_pozadavku.html', req=req, uzivatele=uzivatele, email_logy=email_logy
                )

            req.reseni = reseni
            if resitel_id:
                req.resitel_id = resitel_id
            req.stav = 'vyreseno'
            req.uzavreno = datetime.utcnow()
            req.zmeneno = datetime.utcnow()
            db.session.commit()
            flash('Požadavek byl uzavřen jako vyřešený.', 'success')
            return redirect(url_for('detail_pozadavku', id=req.id))

        elif action == 'zamitnout':
            req.stav = 'zamitnuto'
            req.zmeneno = datetime.utcnow()
            db.session.commit()
            flash('Požadavek byl zamítnut.', 'warning')
            return redirect(url_for('detail_pozadavku', id=req.id))

    return render_template('detail_pozadavku.html', req=req, uzivatele=uzivatele, email_logy=email_logy)


# ---------------------------------------------------------------------------
# Routes – admin (users & categories)
# ---------------------------------------------------------------------------

@app.route('/admin/uzivatele', methods=['GET', 'POST'])
def admin_uzivatele():
    if flask_request.method == 'POST':
        name = flask_request.form.get('name', '').strip()
        email = flask_request.form.get('email', '').strip()
        role = flask_request.form.get('role', 'resitel')
        if name and email:
            user = User(name=name, email=email, role=role)
            db.session.add(user)
            db.session.commit()
            flash(f'Uživatel {name} byl přidán.', 'success')
        else:
            flash('Vyplňte jméno a email.', 'danger')
        return redirect(url_for('admin_uzivatele'))

    uzivatele = User.query.order_by(User.name).all()
    return render_template('admin_uzivatele.html', uzivatele=uzivatele)


@app.route('/admin/kategorie', methods=['GET', 'POST'])
def admin_kategorie():
    if flask_request.method == 'POST':
        name = flask_request.form.get('name', '').strip()
        description = flask_request.form.get('description', '').strip()
        handler_ids = flask_request.form.getlist('handler_ids', type=int)
        if name:
            cat = Category(name=name, description=description)
            cat.handlers = User.query.filter(User.id.in_(handler_ids)).all()
            db.session.add(cat)
            db.session.commit()
            flash(f'Kategorie "{name}" byla přidána.', 'success')
        else:
            flash('Vyplňte název kategorie.', 'danger')
        return redirect(url_for('admin_kategorie'))

    kategorie = Category.query.order_by(Category.name).all()
    uzivatele = User.query.order_by(User.name).all()
    return render_template('admin_kategorie.html', kategorie=kategorie, uzivatele=uzivatele)


# ---------------------------------------------------------------------------
# DB init & seed
# ---------------------------------------------------------------------------

@app.cli.command('init-db')
def init_db():
    """Create tables and seed demo data."""
    db.create_all()

    if not User.query.first():
        users = [
            User(name='Jan Novák', email='jan.novak@firma.cz', role='zadavatel'),
            User(name='Petra Svobodová', email='petra.svobodova@firma.cz', role='resitel'),
            User(name='Martin Kovář', email='martin.kovar@firma.cz', role='resitel'),
            User(name='Admin', email='admin@firma.cz', role='admin'),
        ]
        db.session.add_all(users)
        db.session.flush()

        categories = [
            Category(name='IT podpora', description='Hardwarové a softwarové problémy', handlers=[users[1]]),
            Category(name='Personalistika', description='HR a mzdové záležitosti', handlers=[users[2]]),
            Category(name='Facility', description='Správa budovy a vybavení', handlers=[users[1], users[2]]),
        ]
        db.session.add_all(categories)
        db.session.commit()
        print('Databáze inicializována s demo daty.')
    else:
        print('Databáze již obsahuje data.')


if __name__ == '__main__':
    app.run(debug=True)
