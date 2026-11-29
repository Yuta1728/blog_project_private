# ======================================================================
# views/auth.py — 管理者のログイン・ログアウト機能
# ======================================================================
# 多層防御でログイン画面を保護する:
#   ① 秘密の URL（ADMIN_LOGIN_PATH で隠蔽）
#   ② ゲートキー方式（合言葉 Cookie を持たない訪問者には 404 で存在自体を隠す）
#   ③ ユーザー名（ADMIN_USERNAME）
#   ④ パスワード（ハッシュ照合。平文比較はしない）
# さらにブルートフォース対策（連続失敗でセッションロックアウト）を行う。
# ======================================================================

import os
import time  # ロックアウト時間計算に使用
from flask import (Blueprint, render_template, request, redirect,
                   flash, session, abort, make_response)
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash  # ハッシュ済みパスワードとの照合
from models import User
import config

# Blueprint 定義（url_for('auth.secret_login') のように参照される）
auth_bp = Blueprint('auth', __name__)


# ---- ブルートフォース対策 --------------------------------------------
_MAX_ATTEMPTS    = 5    # この回数を超えて失敗するとロックアウト
_LOCKOUT_SECONDS = 300  # ロック継続時間（秒）= 5分

# ---- ゲートキー方式 --------------------------------------------------
# ADMIN_GATE_KEY: ログインページを表示するための合言葉（.env に長いランダム文字列）。
# 管理者は「秘密URL?key=合言葉」をブックマークしておく。初回アクセスでサーバーが
# 検証して Cookie を発行し、key なし URL へリダイレクトする。以降は Cookie だけで
# アクセスでき、Cookie を持たない第三者には 404 を返す。
_GATE_KEY            = os.getenv("ADMIN_GATE_KEY")
_GATE_COOKIE_NAME    = 'admin_gate'
_GATE_COOKIE_MAX_AGE = 60 * 60 * 24 * 90  # 90日


def _check_gate():
    """ゲートキーによるアクセス制御を行う。

    戻り値は、Cookie 発行のリダイレクトが必要なら Response、通過なら None。
    通過できない場合はこの関数内で abort(404) する。
    ADMIN_GATE_KEY 未設定時は無条件に 404 とする（設定ミスで無防備になる事故を防ぐ
    フェイルクローズ）。
    """
    # ゲートキー未設定 → 安全側に倒して常に 404
    if not _GATE_KEY:
        abort(404)

    # 合言葉が ?key= で来たら Cookie を発行し、key なし URL へリダイレクトする。
    # key 付き URL のまま表示すると履歴・ログ・Referer に合言葉が残るため即付け替える。
    if request.args.get('key') == _GATE_KEY:
        resp = make_response(redirect(f'/{config.ADMIN_LOGIN_PATH}'))
        resp.set_cookie(
            _GATE_COOKIE_NAME,
            _GATE_KEY,
            httponly=True,                 # JS から読み取れないようにする（XSS 対策）
            secure=request.is_secure,      # HTTPS 時のみ secure 付与（本番は ProxyFix で正しく判定）
            samesite='Lax',                # 外部サイトからのリクエストに Cookie を乗せない
            max_age=_GATE_COOKIE_MAX_AGE,
        )
        return resp

    # 正しいゲート Cookie が無ければ 404（ページの存在自体を隠す）
    if request.cookies.get(_GATE_COOKIE_NAME) != _GATE_KEY:
        abort(404)

    return None


def _is_locked_out() -> bool:
    """セッションの失敗回数・ロック開始時刻から、現在ロックアウト中かを返す。

    session['login_attempts'] と session['login_locked_at'] を使う（Flask のセッションは
    署名済み Cookie で改ざんできず、外部ストレージ不要）。ロック時間を過ぎていれば
    セッションをリセットして解除する。
    ※ セッションベースのため「ブラウザを変える」と回避できる。より強固にするには
       Flask-Limiter + Redis による IP ベースの制限を推奨。
    """
    attempts  = session.get('login_attempts', 0)
    locked_at = session.get('login_locked_at')

    if locked_at:
        elapsed   = time.time() - locked_at
        remaining = int(_LOCKOUT_SECONDS - elapsed)

        if elapsed < _LOCKOUT_SECONDS:
            # まだロック中 → 残り時間を通知
            flash(f'ログイン試行が多すぎます。{remaining} 秒後に再試行してください。', 'danger')
            return True
        else:
            # ロック時間が経過したのでリセットして解除
            session.pop('login_attempts', None)
            session.pop('login_locked_at', None)

    return False


# URL は秘密のパス config.ADMIN_LOGIN_PATH を使って動的に設定される
@auth_bp.route(f'/{config.ADMIN_LOGIN_PATH}', methods=['GET', 'POST'])
def secret_login():
    """管理者ログインページの表示（GET）と認証処理（POST）を行う。"""

    # ゲートキー検証を最優先で実行（不正なら 404、合言葉付きなら Cookie 発行リダイレクト）
    gate_response = _check_gate()
    if gate_response is not None:
        return gate_response

    # すでにログイン済みならマイページへ（二重ログイン防止）
    if current_user.is_authenticated:
        return redirect('/mypage')

    if request.method == 'POST':
        # ロックアウト中は認証処理を行わずリダイレクト
        if _is_locked_out():
            return redirect(f'/{config.ADMIN_LOGIN_PATH}')

        username = request.form.get('username', '')
        password = request.form.get('password', '')

        # 単一管理者を想定し、config.ADMIN_USERNAME と一致するユーザーのみ照合対象にする
        user = User.query.filter_by(username=config.ADMIN_USERNAME).first()

        # check_password_hash: 保存されたハッシュと入力パスワードを安全に比較する
        if user and check_password_hash(user.password, password):
            # 認証成功: 失敗カウントをリセットしてログイン
            session.pop('login_attempts', None)
            session.pop('login_locked_at', None)

            login_user(user)

            flash('管理者としてログインしました。')
            return redirect('/mypage')

        else:
            # 認証失敗: 失敗回数を加算し、上限到達でロック開始
            attempts = session.get('login_attempts', 0) + 1
            session['login_attempts'] = attempts

            if attempts >= _MAX_ATTEMPTS:
                session['login_locked_at'] = time.time()
                flash(f'ログイン試行が {_MAX_ATTEMPTS} 回を超えました。'
                      f'{_LOCKOUT_SECONDS // 60} 分間ロックされます。', 'danger')
            else:
                # どちらが違うかを明かすとユーザー名を特定されるため、汎用メッセージにする
                flash('ユーザー名またはパスワードが正しくありません。')

            return redirect(f'/{config.ADMIN_LOGIN_PATH}')

    # GET: ログインフォームを表示
    return render_template('login.html')


@auth_bp.route('/logout')
@login_required  # 未ログイン時は app.py の unauthorized_handler により 404 を返す
def logout():
    """ログアウトして（認証セッションを破棄して）トップページへリダイレクトする。

    推測可能な /logout にログイン画面の HTML を紐付けないよう、レンダリングせず
    リダイレクトのみ行う。ゲート Cookie（admin_gate）はログアウトでは削除しない
    （認証の解除であってゲート通過状態の解除ではないため）。
    """
    logout_user()

    flash('ログアウトしました。')
    return redirect('/')
