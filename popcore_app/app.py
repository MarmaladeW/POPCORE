"""
app.py — POPCORE application factory.

Route implementations live in blueprints/. Shared DB and auth helpers
are in db.py and auth.py respectively.
"""
import os
import sentry_sdk
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from sentry_sdk.integrations.flask import FlaskIntegration
from telemetry import scrub_event

from db import (
    BASE_DIR, STATIC_DIR, HIDDEN_IMG_DIR,
    close_db, migrate_db,
)
from auth import AUTH0_DOMAIN

# ─── Sentry ───────────────────────────────────────────────────────────────────
sentry_sdk.init(
    dsn=os.environ.get('SENTRY_DSN', ''),
    integrations=[FlaskIntegration()],
    send_default_pii=False,
    before_send=scrub_event,
    traces_sample_rate=0.2,
    profiles_sample_rate=0.1,
    environment=os.environ.get('APP_ENV', 'development'),
    release=os.environ.get('APP_RELEASE', 'local'),
    server_name=os.environ.get('SERVER_NAME', 'localhost'),
)

# ─── Flask app ────────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path='')

# ─── CORS ─────────────────────────────────────────────────────────────────────
_cors_env     = os.environ.get('CORS_ORIGINS', 'http://localhost:5173')
_cors_origins = [o.strip() for o in _cors_env.split(',') if o.strip()]
CORS(app, origins=_cors_origins, supports_credentials=False)

# ─── Startup guard ────────────────────────────────────────────────────────────
# Fail loudly if required Auth0 config is absent rather than silently accepting
# wrong-tenant tokens in production.
if not AUTH0_DOMAIN:
    raise RuntimeError(
        'AUTH0_DOMAIN environment variable is not set. '
        'Set it to your Auth0 tenant domain before starting the server.'
    )

os.makedirs(HIDDEN_IMG_DIR, exist_ok=True)

# ─── DB lifecycle ─────────────────────────────────────────────────────────────
app.teardown_appcontext(close_db)
migrate_db()

# ─── Blueprints ───────────────────────────────────────────────────────────────
from blueprints.users     import bp as users_bp
from blueprints.products  import bp as products_bp
from blueprints.stores    import bp as stores_bp
import activity
import stock_moves
from blueprints.stock     import bp as stock_bp
from blueprints.sales     import bp as sales_bp
from blueprints.restock   import bp as restock_bp
from blueprints.inventory import bp as inventory_bp
from blueprints.schedule  import bp as schedule_bp
from blueprints.insights  import bp as insights_bp
from blueprints.settings  import bp as settings_bp
from blueprints.goods     import bp as goods_bp
from blueprints.sale_documents import bp as sale_documents_bp
from blueprints.checkout import bp as checkout_bp
from blueprints.store_events import bp as store_events_bp
from blueprints.payments  import bp as payments_bp
from blueprints.closing   import bp as closing_bp
from blueprints.trades    import bp as trades_bp
from blueprints.today     import bp as today_bp
from blueprints.reports   import bp as reports_bp
from blueprints.special_orders import bp as special_orders_bp
from blueprints.clover_matches import bp as clover_matches_bp
from blueprints.health    import bp as health_bp
from blueprints.counting  import bp as counting_bp
from blueprints.website   import bp as website_bp
from blueprints.design_prices import bp as design_prices_bp
from blueprints.losses    import bp as losses_bp
from blueprints.dex       import bp as dex_bp
from blueprints.watch_list import bp as watch_list_bp
from blueprints.staff_discounts import bp as staff_discounts_bp
from blueprints.watch     import bp as watch_bp
from blueprints.popmart_prices import bp as popmart_prices_bp

app.register_blueprint(health_bp)  # unauthenticated: ok + release only
# 动态 Activity: every change leaves a line with who did it (owner, 2026-11-20).
activity.init_app(app)
app.register_blueprint(users_bp)
app.register_blueprint(products_bp)
app.register_blueprint(stores_bp)
app.register_blueprint(stock_bp)
app.register_blueprint(sales_bp)
app.register_blueprint(restock_bp)
app.register_blueprint(inventory_bp)
app.register_blueprint(schedule_bp)
app.register_blueprint(insights_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(goods_bp)
app.register_blueprint(counting_bp)
app.register_blueprint(sale_documents_bp)
app.register_blueprint(payments_bp)
app.register_blueprint(checkout_bp)
app.register_blueprint(store_events_bp)
app.register_blueprint(closing_bp)
app.register_blueprint(trades_bp)
app.register_blueprint(today_bp)
app.register_blueprint(reports_bp)
app.register_blueprint(special_orders_bp)
app.register_blueprint(clover_matches_bp)
app.register_blueprint(website_bp)
app.register_blueprint(design_prices_bp)
app.register_blueprint(losses_bp)
app.register_blueprint(dex_bp)
app.register_blueprint(watch_list_bp)
app.register_blueprint(stock_moves.bp)
app.register_blueprint(staff_discounts_bp)
app.register_blueprint(watch_bp)
app.register_blueprint(popmart_prices_bp)

# ─── Nightly insight scheduler ────────────────────────────────────────────────
# Guard with DISABLE_SCHEDULER so tests and dev workers don't double-start it.
# With gunicorn preload_app=True this module runs once in the master process,
# so the scheduler thread is not duplicated across workers.
if not os.environ.get('DISABLE_SCHEDULER'):
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    from insights import run_due_daily_insights as _run_due_insights

    def _insights_job():
        """Run nightly insights at the time stored in app_settings.insight_generate_time."""
        try:
            _run_due_insights()
        except Exception:
            app.logger.exception('Daily insight generation failed')

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(_insights_job, 'interval', minutes=1, id='nightly_insights')
    _scheduler.start()
    atexit.register(lambda: _scheduler.shutdown(wait=False))

# ─── Clover checkout sync ─────────────────────────────────────────────────────
# Records sales paid entirely on Clover and retries Clover write-backs even when no checkout
# screen is open. Runs with the scheduler, or alone with CLOVER_BACKGROUND_SYNC=1 in development.
if not os.environ.get('DISABLE_SCHEDULER') or os.environ.get('CLOVER_BACKGROUND_SYNC') == '1':
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    import clover_checkout

    def _clover_job():
        try:
            clover_checkout.background_sync()
        except Exception:
            app.logger.exception('Clover checkout sync failed')

    try:
        _clover_enabled = clover_checkout.config() is not None
    except ValueError:
        app.logger.error('Clover checkout settings are invalid; Clover sync is off')
        _clover_enabled = False
    if _clover_enabled:
        _clover_scheduler = BackgroundScheduler(daemon=True)
        _clover_scheduler.add_job(_clover_job, 'interval', seconds=5, id='clover_sync',
                                  max_instances=1, coalesce=True)
        _clover_scheduler.start()
        atexit.register(lambda: _clover_scheduler.shutdown(wait=False))

# ─── Website stock and price sync (popcore.ca) ───────────────────────────────
# Reads web orders and pushes stock and prices every 30 seconds once WEBSITE_* is set; it writes to
# the website only after an admin turns the sync on (docs/website-sync.md). Runs with the scheduler, or
# alone with WEBSITE_BACKGROUND_SYNC=1: staging, whose scheduler is off, talks only to staging.popcore.ca.
if not os.environ.get('DISABLE_SCHEDULER') or os.environ.get('WEBSITE_BACKGROUND_SYNC') == '1':
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    import website_sync

    def _website_job():
        try:
            website_sync.background_sync()
        except Exception:
            app.logger.exception('Website sync failed')

    try:
        _website_configured = website_sync.config() is not None
    except ValueError:
        app.logger.error('Website settings are invalid; website sync is off')
        _website_configured = False
    if _website_configured:
        _website_scheduler = BackgroundScheduler(daemon=True)
        _website_scheduler.add_job(_website_job, 'interval', seconds=30, id='website_sync',
                                   max_instances=1, coalesce=True)
        _website_scheduler.start()
        atexit.register(lambda: _website_scheduler.shutdown(wait=False))

# ─── 图鉴 Dex sync to popcore.ca (step 3) ─────────────────────────────────────
# Its own job and scheduler beside the stock sync's, every 30 seconds, never two at once. It returns at once
# while its own switch is off or the website settings are missing, and a failure in it is logged and kept as
# its last error; it never reaches the stock sync (docs/dex-book.md).
if not os.environ.get('DISABLE_SCHEDULER'):
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    import dex_sync

    def _dex_sync_job():
        try:
            dex_sync.background_sync()
        except Exception:
            app.logger.exception('Dex sync failed')

    _dex_scheduler = BackgroundScheduler(daemon=True)
    _dex_scheduler.add_job(_dex_sync_job, 'interval', seconds=30, id='dex_sync', max_instances=1, coalesce=True)
    _dex_scheduler.start()
    atexit.register(lambda: _dex_scheduler.shutdown(wait=False))

# ─── 异常提醒 Watcher ─────────────────────────────────────────────────────────
# Every 10 minutes, never two at once: the rules once an hour and the Claude review once a day (watcher.py). It
# returns at once while the watcher's switch in 设置 is off; a failure is logged and never reaches the other jobs.
if not os.environ.get('DISABLE_SCHEDULER'):
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    import watcher

    def _watch_job():
        try:
            watcher.run_due()
        except Exception as exc:  # only the error's kind: a watcher failure must not carry data into the logs
            app.logger.error('Watcher run failed: %s', type(exc).__name__)

    _watch_scheduler = BackgroundScheduler(daemon=True)
    _watch_scheduler.add_job(_watch_job, 'interval', minutes=10, id='watcher', max_instances=1, coalesce=True)
    _watch_scheduler.start()
    atexit.register(lambda: _watch_scheduler.shutdown(wait=False))

# ─── POP MART 价格 POP MART prices ───────────────────────────────────────────
# Every minute, never two at once: a manager's Read now, else POP MART CA and US every Monday from 6:00 AM Toronto
# time, about two minutes in all (popmart_prices.py, docs/popmart-prices.md). It changes no price; a failure is logged
# and kept on its read, and never reaches the other jobs.
if not os.environ.get('DISABLE_SCHEDULER'):
    import atexit
    from apscheduler.schedulers.background import BackgroundScheduler
    import popmart_prices

    def _popmart_job():
        try:
            popmart_prices.run_due()
        except Exception:
            app.logger.exception('POP MART price read failed')

    _popmart_scheduler = BackgroundScheduler(daemon=True)
    _popmart_scheduler.add_job(_popmart_job, 'interval', minutes=1, id='popmart_prices', max_instances=1, coalesce=True)
    _popmart_scheduler.start()
    atexit.register(lambda: _popmart_scheduler.shutdown(wait=False))

# ─── Page files ───────────────────────────────────────────────────────────────
# /assets/ names carry a content hash (Vite), so a phone may keep them for a year without asking again. nginx sets
# the same header in front (popcore_app/nginx.conf); this covers a server whose nginx does not. index.html, sw.js and
# manifest.json keep Flask's no-cache, so a release is picked up on the next open.
@app.after_request
def cache_page_files(response):
    if request.path.startswith('/assets/') and response.status_code in (200, 206, 304):
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response


# ─── SPA fallback (React Router) ─────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/') or request.path.startswith('/hidden_imgs/'):
        return jsonify({'error': 'Not found'}), 404
    if request.path.startswith('/assets/'):
        # A page file from an older build: answer 404, never the app shell, which browsers reject as a script.
        return 'Not found', 404, {'Content-Type': 'text/plain; charset=utf-8'}
    return send_from_directory(STATIC_DIR, 'index.html')


if __name__ == '__main__':
    import socket
    hostname = socket.gethostname()
    try:
        local_ip = socket.gethostbyname(hostname)
    except Exception:
        local_ip = '查询失败'
    print('Starting POPCORE Inventory System')
    print(f'  本机访问:  http://localhost:5000')
    print(f'  手机访问:  http://{local_ip}:5000')
    print(f'  (手机需连接同一WiFi)')
    app.run(debug=False, host='0.0.0.0', port=5000)
