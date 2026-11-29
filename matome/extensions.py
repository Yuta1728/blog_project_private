# ======================================================================
# extensions.py — Flask 拡張機能インスタンスの「置き場」
# ======================================================================
# 拡張機能のインスタンスだけを中立な場所に先に作っておく（Application Factory
# パターン）。app.py 内で db = SQLAlchemy(app) とすると models.py が app.py を
# import して循環インポートになるため、ここに置いて双方から同じオブジェクトを
# 参照できるようにする。実際の初期化は app.py の create_app() 内で
# db.init_app(app) / login_manager.init_app(app) / migrate.init_app(app, db) が行う。
# ======================================================================

from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate


# ORM インスタンス。models.py でテーブル定義、views/ で db.session 経由の読み書きに使う。
db = SQLAlchemy()

# ログイン状態の管理（@login_required / current_user / login_view / user_loader）。
login_manager = LoginManager()

# DB スキーマのバージョン管理（flask db migrate → flask db upgrade）。
migrate = Migrate()
